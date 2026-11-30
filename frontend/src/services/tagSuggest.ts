import { ApiClient, apiClient } from "./apiClient";
import { ApiError } from "./errors";

export type TagSuggestionRequest = (
  query: string,
  signal: AbortSignal,
) => Promise<string[]>;

export interface TagSuggestOptions {
  debounceMs?: number;
  minimumLength?: number;
  cacheTtlMs?: number;
  cacheMaxEntries?: number;
}

export class TagSuggestService {
  private timer: ReturnType<typeof setTimeout> | undefined;
  private controller: AbortController | undefined;
  private pendingResolve: ((suggestions: string[]) => void) | undefined;
  private activeQuery: string | undefined;
  private activePromise: Promise<string[]> | undefined;
  private generation = 0;
  private readonly cache = new Map<
    string,
    { suggestions: string[]; expiresAt: number }
  >();
  private rateLimitUntil = 0;
  private rateLimitError: unknown;

  constructor(
    private readonly requester: TagSuggestionRequest,
    private readonly debounceMs = 500,
    private readonly minimumLength = 2,
    private readonly cacheTtlMs = 30_000,
    private readonly cacheMaxEntries = 20,
  ) {
    if (!Number.isFinite(debounceMs) || debounceMs < 0) {
      throw new RangeError("The autocomplete debounce must be nonnegative.");
    }
    if (!Number.isInteger(minimumLength) || minimumLength < 1) {
      throw new RangeError("The autocomplete minimum length must be positive.");
    }
    if (!Number.isFinite(cacheTtlMs) || cacheTtlMs < 0) {
      throw new RangeError("The suggestion cache lifetime must be nonnegative.");
    }
    if (!Number.isInteger(cacheMaxEntries) || cacheMaxEntries < 1) {
      throw new RangeError("The suggestion cache size must be positive.");
    }
  }

  suggest(query: string): Promise<string[]> {
    const normalized = query.trim();
    if (normalized.length < this.minimumLength) {
      this.cancelCurrent();
      return Promise.resolve([]);
    }

    const key = normalized.toLowerCase();
    if (this.activeQuery === key && this.activePromise !== undefined) {
      return this.activePromise;
    }
    this.cancelCurrent();

    const cached = this.cache.get(key);
    if (cached !== undefined && cached.expiresAt > Date.now()) {
      this.cache.delete(key);
      this.cache.set(key, cached);
      return Promise.resolve([...cached.suggestions]);
    }
    this.cache.delete(key);
    if (this.rateLimitUntil > Date.now()) {
      return Promise.reject(this.rateLimitError);
    }

    const requestGeneration = ++this.generation;
    const promise = new Promise<string[]>((resolve, reject) => {
      this.pendingResolve = resolve;
      this.timer = setTimeout(() => {
        this.timer = undefined;
        const controller = new AbortController();
        this.controller = controller;
        void Promise.resolve()
          .then(() => this.requester(normalized, controller.signal))
          .then(
          (suggestions) => {
            const result =
              requestGeneration !== this.generation ||
              controller.signal.aborted
                ? []
                : suggestions;
            if (this.generation === requestGeneration) {
              this.cache.set(key, {
                suggestions: [...suggestions],
                expiresAt: Date.now() + this.cacheTtlMs,
              });
              while (this.cache.size > this.cacheMaxEntries) {
                const oldestKey = this.cache.keys().next().value;
                if (oldestKey === undefined) break;
                this.cache.delete(oldestKey);
              }
              this.pendingResolve = undefined;
              this.controller = undefined;
              this.activeQuery = undefined;
              this.activePromise = undefined;
            }
            resolve(result);
          },
          (error: unknown) => {
            if (
              requestGeneration !== this.generation ||
              controller.signal.aborted
            ) {
              resolve([]);
              return;
            }
            this.pendingResolve = undefined;
            this.controller = undefined;
            this.activeQuery = undefined;
            this.activePromise = undefined;
            if (isRateLimitError(error)) {
              const retryAfter =
                error instanceof ApiError ? error.retryAfter : undefined;
              this.rateLimitUntil =
                Date.now() + Math.max(1, retryAfter ?? 30) * 1000;
              this.rateLimitError = error;
            }
            reject(error);
          },
          );
      }, this.debounceMs);
    });
    this.activeQuery = key;
    this.activePromise = promise;
    return promise;
  }

  cancel(): void {
    this.cancelCurrent();
    this.generation += 1;
    this.activeQuery = undefined;
    this.activePromise = undefined;
  }

  private cancelCurrent(): void {
    if (this.timer !== undefined) {
      clearTimeout(this.timer);
      this.timer = undefined;
    }
    this.pendingResolve?.([]);
    this.pendingResolve = undefined;
    this.controller?.abort();
    this.controller = undefined;
    this.activeQuery = undefined;
    this.activePromise = undefined;
  }
}

function isRateLimitError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 429 ||
      error.category === "rate_limited" ||
      error.category === "local_rate_limited")
  );
}

function createTagSuggestionRequest(
  client: ApiClient,
): TagSuggestionRequest {
  return async (query, signal) => {
    const params = new URLSearchParams({ q: query });
    const suggestions = await client.get<unknown>(
      `/api/tags/suggest?${params.toString()}`,
      { signal },
    );
    if (
      !Array.isArray(suggestions) ||
      !suggestions.every((suggestion) => typeof suggestion === "string")
    ) {
      throw new TypeError("Tag suggestions must be an array of strings.");
    }
    return suggestions;
  };
}

export function createTagSuggestService(
  client: ApiClient = apiClient,
  options: TagSuggestOptions = {},
): TagSuggestService {
  return new TagSuggestService(
    createTagSuggestionRequest(client),
    options.debounceMs ?? 500,
    options.minimumLength ?? 2,
    options.cacheTtlMs ?? 30_000,
    options.cacheMaxEntries ?? 20,
  );
}

export const tagSuggestService = createTagSuggestService();
