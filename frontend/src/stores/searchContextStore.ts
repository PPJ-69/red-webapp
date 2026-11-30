import { writable, type Readable } from "svelte/store";

import type { MediaItem, SearchResult } from "../types/api";
import { ApiClient, apiClient } from "../services/apiClient";
import {
  parseSearchQuery,
  queryTextForApi,
  type ParsedSearchQuery,
  type QueryParserOptions,
} from "../utils/queryParser";

export interface SearchRequest {
  query: ParsedSearchQuery;
  order: string | null;
  page: number;
  limit: number;
}

export type SearchRequestHandler = (
  request: SearchRequest,
  signal: AbortSignal,
) => Promise<SearchResult>;

export interface SearchContextSnapshot {
  contextVersion: number;
  query: ParsedSearchQuery | null;
  order: string | null;
  loadedPages: readonly number[];
  itemsById: ReadonlyMap<string, MediaItem>;
  hasMore: boolean;
  loadingInitial: boolean;
  loadingMore: boolean;
  error: unknown | null;
}

export interface SearchContextStore extends Readable<SearchContextSnapshot> {
  getSnapshot(): SearchContextSnapshot;
  search(
    rawQuery: string | null | undefined,
    options?: QueryParserOptions & { order?: string | null },
  ): Promise<boolean>;
  loadNextPage(): Promise<boolean>;
  discard(): void;
}

const INITIAL_SNAPSHOT: SearchContextSnapshot = {
  contextVersion: 0,
  query: null,
  order: null,
  loadedPages: [],
  itemsById: new Map(),
  hasMore: false,
  loadingInitial: false,
  loadingMore: false,
  error: null,
};

function logSearchDiagnostic(
  event: string,
  details: Record<string, unknown>,
): void {
  if (import.meta.env.DEV) {
    console.debug(`[search-context] ${event}`, details);
  }
}

function mergeItems(
  currentItems: ReadonlyMap<string, MediaItem>,
  newItems: readonly MediaItem[],
): ReadonlyMap<string, MediaItem> {
  const merged = new Map(currentItems);
  for (const item of newItems) {
    if (!merged.has(item.id)) merged.set(item.id, item);
  }
  return merged;
}

export function createSearchRequestHandler(
  client: ApiClient = apiClient,
): SearchRequestHandler {
  return async (request, signal) => {
    const params = new URLSearchParams();
    const query = queryTextForApi(request.query);
    if (query !== undefined) params.set("q", query);
    for (const tag of request.query.tags) params.append("tags", tag);
    if (request.query.explicitCreator !== null) {
      params.set("creator", request.query.explicitCreator);
    }
    params.set("mode", request.query.mode);
    if (request.order !== null) params.set("order", request.order);
    params.set("page", String(request.page));
    params.set("limit", String(request.limit));
    return client.get<SearchResult>(`/api/search?${params.toString()}`, {
      signal,
    });
  };
}

export function createSearchContextStore(
  searcher: SearchRequestHandler = createSearchRequestHandler(apiClient),
): SearchContextStore {
  const store = writable<SearchContextSnapshot>(INITIAL_SNAPSHOT);
  let snapshot = INITIAL_SNAPSHOT;
  let activeController: AbortController | undefined;
  let generation = 0;

  function update(next: SearchContextSnapshot): void {
    snapshot = next;
    store.set(next);
  }

  function mergeResult(
    result: SearchResult,
    replace: boolean,
  ): ReadonlyMap<string, MediaItem> {
    return mergeItems(replace ? new Map() : snapshot.itemsById, result.items);
  }

  async function search(
    rawQuery: string | null | undefined,
    options: QueryParserOptions & { order?: string | null } = {},
  ): Promise<boolean> {
    activeController?.abort();
    const controller = new AbortController();
    activeController = controller;
    const requestGeneration = ++generation;
    const query = parseSearchQuery(rawQuery, options);
    const order = options.order ?? null;
    update({
      ...snapshot,
      contextVersion: requestGeneration,
      query,
      order,
      loadedPages: [],
      itemsById: new Map(),
      hasMore: false,
      loadingInitial: true,
      loadingMore: false,
      error: null,
    });

    logSearchDiagnostic("request", {
      mode: query.mode,
      query: query.query,
      tags: query.tags,
      creators: query.creators,
      page: 1,
      limit: query.limit,
    });
    try {
      const result = await searcher(
        { query, order, page: 1, limit: query.limit },
        controller.signal,
      );
      if (requestGeneration !== generation || controller.signal.aborted) {
        logSearchDiagnostic("response_rejected", {
          page: result.page,
          resultCount: result.items.length,
          reason: "stale-search-context",
        });
        return false;
      }
      const itemsById = mergeResult(result, true);
      update({
        contextVersion: requestGeneration,
        query,
        order,
        loadedPages: [result.page],
        itemsById,
        hasMore: result.hasMore,
        loadingInitial: false,
        loadingMore: false,
        error: null,
      });
      logSearchDiagnostic("response_accepted", {
        page: result.page,
        resultCount: result.items.length,
        firstMediaIds: result.items.slice(0, 5).map((item) => item.id),
        collectionSize: itemsById.size,
        hasMore: result.hasMore,
        accepted: true,
      });
      return true;
    } catch (error) {
      if (requestGeneration !== generation || controller.signal.aborted) {
        return false;
      }
      update({
        ...snapshot,
        loadingInitial: false,
        loadingMore: false,
        error,
      });
      logSearchDiagnostic("request_failed", {
        page: 1,
        errorType: error instanceof Error ? error.name : typeof error,
      });
      return false;
    }
  }

  async function loadNextPage(): Promise<boolean> {
    if (
      snapshot.query === null ||
      !snapshot.hasMore ||
      snapshot.loadingInitial ||
      snapshot.loadingMore
    ) {
      return false;
    }
    const controller = activeController;
    if (!controller || controller.signal.aborted) return false;

    const requestGeneration = generation;
    const query = snapshot.query;
    const order = snapshot.order;
    const page = (snapshot.loadedPages.at(-1) ?? 0) + 1;
    update({ ...snapshot, loadingMore: true, error: null });
    logSearchDiagnostic("request", {
      mode: query.mode,
      query: query.query,
      tags: query.tags,
      creators: query.creators,
      page,
      limit: query.limit,
    });

    try {
      const result = await searcher(
        { query, order, page, limit: query.limit },
        controller.signal,
      );
      if (requestGeneration !== generation || controller.signal.aborted) {
        logSearchDiagnostic("response_rejected", {
          page: result.page,
          resultCount: result.items.length,
          reason: "stale-search-context",
        });
        return false;
      }
      const itemsById = mergeResult(result, false);
      update({
        ...snapshot,
        loadedPages: [...snapshot.loadedPages, result.page],
        itemsById,
        hasMore: result.hasMore,
        loadingMore: false,
        error: null,
      });
      logSearchDiagnostic("response_accepted", {
        page: result.page,
        resultCount: result.items.length,
        firstMediaIds: result.items.slice(0, 5).map((item) => item.id),
        collectionSize: itemsById.size,
        hasMore: result.hasMore,
        accepted: true,
      });
      return true;
    } catch (error) {
      if (requestGeneration !== generation || controller.signal.aborted) {
        return false;
      }
      update({ ...snapshot, loadingMore: false, error });
      logSearchDiagnostic("request_failed", {
        page,
        errorType: error instanceof Error ? error.name : typeof error,
      });
      return false;
    }
  }

  function discard(): void {
    activeController?.abort();
    activeController = undefined;
    generation += 1;
    update({ ...INITIAL_SNAPSHOT, contextVersion: generation });
  }

  return {
    subscribe: store.subscribe,
    getSnapshot: () => snapshot,
    search,
    loadNextPage,
    discard,
  };
}

export const searchContextStore = createSearchContextStore();
