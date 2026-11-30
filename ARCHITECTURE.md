# Stream-First Media Browser: System Architecture & Implementation Roadmap

**Legend:** **[REQ]** = stated in the spec. **[INF]** = Architectural Inference (recommendation where the spec is silent or ambiguous). **[OPEN]** = Open Decision needing a product or engineering call.

**Version: v1.4 — quality-preserving relay, frontend RAM-only session state, and opt-in VOD HLS relay.**

---

## 1. Architecture Summary

A **stream-first web app** with four deliberately separated concerns **[REQ §§5, 28]**:

| Concern | Owner | Key rule |
|---|---|---|
| **Presentation** | Svelte/TS frontend | Never calls RedGIFs; browser engine owns playback state |
| **Discovery** | Search/Creator/Tag services | Normalize upstream into canonical `MediaItem` |
| **Media resolution** | Media Resolver | The single reliability boundary; returns a source *descriptor*, never bytes |
| **Delivery** | Direct URL or bounded Range relay | ID-only endpoint; HLS resources use opaque short-lived handles; no full-file buffering or persistence |

Upstream volatility is confined to one adapter behind an internal provider interface **[REQ §6]**. User state is frontend RAM-only and is lost on page reload; backend session endpoints are not required in v1 **[REQ §§10, 14, 19; D7, D8, D16]**. There is no application-created media or thumbnail cache **[REQ §§3, 10]**.

**[INF] Core architectural stance:** treat the backend as a *stateless request translator* with two small in-RAM structures (upstream auth token and short-lived resolved-source cache) and nothing else. Everything else is pass-through.

---

## 2. Requirements → Architecture Implications

| # | Requirement | Architectural implication | Type |
|---|---|---|---|
| 1 | No app-created media/thumbnail/DB/settings files (§§3, 10, 23) | No filesystem dependency in the media path; logs to stdout; filesystem-write monitoring is a first-class test harness | REQ |
| 2 | Browser decodes media (§§4, 15, 22) | No decoder in the stack; player state is *derived from* `<video>` events, never authoritative | REQ |
| 3 | Direct playback where safe; otherwise relay (§8) | Resolver classifies source usability; relay is a peer path, not an afterthought | REQ |
| 4 | Relay: bounded, Range-capable, ID-only (§§8, 9, 11) | Streaming I/O with backpressure; disconnect propagation; no arbitrary URL parameter | REQ |
| 5 | Credentials server-side only (§§5, 7, 21) | Auth lives wholly inside the adapter; token never crosses the API boundary or logs | REQ |
| 6 | Frontend independent of RedGIFs shapes (§6) | Canonical models are the only contract; adapter does all mapping | REQ |
| 7 | Ephemeral favorites/history/settings (§§10, 14, 19) | Frontend store behind a `Store` interface; no backend session endpoints are required in v1 | REQ |
| 8 | Temporary anonymous session state (§19) | Frontend RAM only, lost on page reload; backend sessions are optional future functionality | REQ |
| 9 | Source URLs are ephemeral (§§8, 12) | Resolve on demand; retry once on expiry; rewrite HLS references to expiring in-memory handles | REQ |
| 10 | Prefetch metadata only (§16) | Navigation prefetch = metadata + optional resolution; no media bytes | REQ |
| 11 | Stable application errors (§18) | One error envelope across all endpoints; frontend branches on category, not HTTP details | REQ |
| 12 | One failure must not break the grid (§§2, 18) | Per-item error isolation in both normalization and UI | REQ |
| 13 | Scale by streams/bandwidth (§§8, 11, 24) | Concurrency limits are the primary capacity control; proxy buffering disabled | REQ |
| 14 | POC-first sequence (M3 gate in IMPLEMENTATION_PLAN.md; REQ §26) | UI work follows the streaming proof | PLAN |
| 15 | Relay is hit on every Range request | Re-resolving each time would multiply upstream calls | INF |
| 16 | Per-IP limits only work with correct client-IP derivation | Trusted-proxy config required in deployment | INF |

---

## 3. High-Level System Architecture Map

```mermaid
flowchart LR
  subgraph Browser["Browser (user device)"]
    UI["Svelte UI: shell, grid, player overlay"]
    VID["Native HTML5 video element"]
    MEM["In-memory state: favorites, seen, settings, loaded pages"]
  end

  subgraph Backend["Backend: FastAPI (stateless re: media)"]
    API["API layer: routers, validation, error envelope"]
    SVC["Domain services: search, creator, tags"]
    RES["Media Resolver: select, classify, refresh"]
    REL["Stream Relay: bounded Range forwarding"]
    SES["Session store: RAM, TTL, capped"]
    SRC["Resolved-source cache: RAM, short TTL"]
    XC["Cross-cutting: limits, headers, redaction, metrics"]
    PROV["UpstreamMediaProvider interface"]
    ADP["RedGIFs adapter: auth, transport, mapping"]
  end

  subgraph External["External"]
    RG["RedGIFs API"]
    CDN["Media CDN and image hosts"]
  end

  UI -->|"JSON over HTTPS"| API
  VID -->|"relay path"| API
  API --> SVC
  API --> RES
  API --> REL
  API --> SES
  SVC --> PROV
  RES --> PROV
  RES --> SRC
  REL --> RES
  PROV --> ADP
  ADP -->|"authenticated"| RG
  REL -->|"Range GET"| CDN
  VID -.->|"direct path, only when classified safe"| CDN
  UI -.->|"img tags: thumbnails and posters"| CDN
  XC -.-> API
  XC -.-> REL
  UI --- MEM
```

**[INF]** Dotted lines are the paths that bypass the backend. They are the main privacy trade-off (see Open Decision O3).

---

## 4. Runtime Data Flow

### 4a. Search and browse

```mermaid
sequenceDiagram
  participant U as User
  participant FE as Frontend
  participant API as Backend API
  participant S as Search Service
  participant P as Provider/Adapter
  participant RG as RedGIFs

  U->>FE: Type query, submit
  FE->>FE: Parse chips, cancel prior request
  FE->>API: GET search (mode, tags, order, page, limit)
  API->>S: Validated, normalized query
  S->>P: search(query, order, page, count)
  P->>RG: Authenticated request (refresh token once on 401)
  RG-->>P: Upstream payload
  P-->>S: Canonical MediaItems (invalid records dropped with warning)
  S-->>API: SearchResult with explicit pagination
  API-->>FE: JSON
  FE->>FE: Dedupe by id, append to in-RAM page list
  FE-->>U: Grid renders, lazy images load directly from CDN
```

### 4b. Open and play an item

```mermaid
sequenceDiagram
  participant FE as Frontend Player
  participant API as Backend API
  participant R as Media Resolver
  participant C as Source Cache
  participant V as Video Element
  participant REL as Relay
  participant CDN as Media CDN

  FE->>API: GET media/{id}/source
  API->>R: resolve(id, quality)
  R->>C: lookup (id, quality)
  alt cache miss or stale
    R->>R: fetch fresh metadata, select HLS/HD/SD, classify usability
    R->>C: store with short TTL
  end
  R-->>API: Source descriptor (direct OR relay)
  API-->>FE: playbackUrl, kind, requiresRelay
  FE->>V: set source, load, play
  alt direct classified safe
    V->>CDN: Range requests
  else relay
    V->>REL: GET stream/{id} with Range
    REL->>R: resolve (cache hit expected)
    REL->>CDN: Range GET with required headers
    CDN-->>REL: 206 body
    REL-->>V: chunks forwarded immediately (206, Content-Range)
  end
  V-->>FE: playing, waiting, error events drive state machine
```

### 4c. Failure path **[REQ §§8, 18; D10]**

```mermaid
flowchart TD
  E["Playback or upstream error"] --> K{"Category"}
  K -->|"Expired or auth"| A["Invalidate cached source, refresh auth/metadata, re-resolve once"]
  K -->|"Unsupported media"| Q["Try alternate quality or source kind"]
  K -->|"Timeout or 5xx"| B["Bounded retry: backoff with jitter"]
  K -->|"429"| RA["Honor Retry-After, surface timing"]
  K -->|"404 or 403"| N["No retry, no bypass: Unavailable"]
  A --> OK{"Success?"}
  Q --> OK
  B --> OK
  RA --> OK
  OK -->|"Yes"| P["Resume playback"]
  OK -->|"No"| ERR["Player ERROR state: Retry, Skip, Open on RedGIFs"]
  N --> ERR
```

---

## 5. Frontend Component Tree

```mermaid
flowchart TD
  APP["App Shell"]
  APP --> HDR["Header"]
  APP --> MAIN["Main"]
  APP --> PNL["Panels"]
  APP --> TOAST["Toast / ErrorBanner"]

  HDR --> SB["SearchBar (chips, autocomplete, cancel)"]
  HDR --> NAV["Navigation"]
  HDR --> SET["SettingsPanel (incl. Privacy Mode indicator)"]

  MAIN --> DISC["Discovery view"]
  MAIN --> PO["PlayerOverlay"]
  DISC --> SF["SearchFilters"]
  DISC --> GRID["ResultGrid (lazy, sentinel-driven)"]
  GRID --> CARD["ResultCard"]
  CARD --> FAV1["FavoriteButton"]
  PO --> MP["MediaPlayer"]
  PO --> TR["ThumbnailRail"]
  PO --> FAV2["FavoriteButton"]

  PNL --> INFO["InfoPanel"]
  PNL --> CRP["CreatorPanel"]
  PNL --> FVP["Favorites panel"]
  PNL --> KH["Keyboard help"]

  subgraph NonVisual["Non-visual modules (no UI)"]
    ST1["Search-context store"]
    ST2["Player store: state machine"]
    ST3["Session store (behind Store interface)"]
    ST4["Settings store"]
    API1["API client: typed, cancellable, error mapper"]
    KB["Keyboard controller (focus-aware)"]
    PAR["Query parser"]
  end

  SB --> PAR
  GRID --> ST1
  MP --> ST2
  CARD --> ST3
  ST1 --> API1
  ST2 --> API1
  ST3 -.->|"no backend session sync in v1"| API1
```

**[INF] Boundary rules:**

- Components never import the API client directly; they go through stores. Stores are the unit-test seam.
- The **player store owns the state machine**; `MediaPlayer` only translates `<video>` events into state transitions and back.
- The **query parser** is a pure module, so it is trivially testable and mirrored by a backend normalizer for authoritative behavior.
- `Store` is an interface with one implementation (RAM) in v1 **[REQ §28]**.

---

## 6. Backend Component Tree

```mermaid
flowchart TD
  MAIN["App entry: wiring, lifespan, graceful shutdown"]
  MAIN --> CFG["Config (env-only)"]
  MAIN --> DEP["Dependency wiring"]
  MAIN --> MW["Middleware: request ID, security headers, CORS, limits"]

  MW --> ROUT["API routers: search, media, stream, creators, tags, health"]

  ROUT --> VAL["Request validation (ids, params, ranges)"]
  ROUT --> SSVC["Search service"]
  ROUT --> CSVC["Creator service"]
  ROUT --> TSVC["Tag service"]
  ROUT --> SESV["Session service"]
  ROUT --> RESV["Media Resolver"]
  ROUT --> STRM["Stream service (relay)"]

  STRM --> RESV
  SSVC --> PIF["UpstreamMediaProvider (interface)"]
  CSVC --> PIF
  TSVC --> PIF
  RESV --> PIF
  RESV --> SCACHE["Resolved-source cache (RAM, TTL)"]
  SESV --> SSTORE["Session store (RAM, TTL, cap, sweeper)"]

  PIF --> RGC["RedGIFs adapter"]
  RGC --> AUTH["Auth manager: token lifecycle, single-flight refresh"]
  RGC --> TRN["Transport: pooled HTTP, timeouts, bounded retry"]
  RGC --> MAPR["Mapper: upstream shape to canonical models"]

  STRM --> TRN2["Streaming transport (separate timeouts, no read-all)"]

  subgraph Cross["Cross-cutting"]
    ERR["Error taxonomy and mapping"]
    LIM["Rate and concurrency limiter"]
    LOG["Redacting logger"]
    MET["Metrics"]
  end
```

**[INF] Boundary rules:**

- Only the RedGIFs adapter and its children know upstream shapes, header quirks, or URL formats **[REQ §6]**.
- The **Resolver depends on the interface, not the adapter**, so a second provider is a new adapter, not a rewrite **[REQ §6; D3]**.
- Streaming transport is **separate** from request/response transport, because it needs different timeouts and must never share a code path that can buffer a full body.
- The resolved-source cache exists because the relay is invoked per Range request. It holds descriptors only (RAM, short TTL, never logged, never persisted), which is consistent with the no-persistence rule.

---

## 7. Frontend/Backend API Boundary

**Contract principles [INF]:** JSON only except the stream endpoint; one error envelope (category, human message, correlation ID, optional retry-after); OpenAPI generated from the backend and frontend types checked against that schema **[REQ §§12, 22]**; no upstream field leaks.

| Endpoint | Purpose | Boundary notes |
|---|---|---|
| `GET /api/search` | Search/trending/creator results | Backend owns query normalization; explicit pagination; limit capped (≤100). One frontend search context owns displayed results, pagination, playback queue, and autoplay page loading. |
| `GET /api/media/{id}` | Fresh metadata | Canonical `MediaItem`; source descriptors are omitted and must be resolved through `/source` |
| `GET /api/media/{id}/source?quality=...&supportsHls=...` | Short-lived source descriptor | Returns a browser-safe playback URL; HLS is selected only when enabled, supported by the browser, and available from the provider |
| `GET /api/stream/{id}?quality=...&hls=...` | Media relay or rewritten HLS playlist | Media ID and validated selectors only; no arbitrary URL or body buffering |
| `GET /api/stream/{id}/hls/{resource_token}` | HLS VOD playlist, segment, or initialization map | Opaque short-lived handle issued by a rewritten playlist; per-resource target remains server-side |
| `GET /api/creator/{username}` | Creator profile | Canonical `Creator` |
| `GET /api/tags/suggest?q=` | Autocomplete | Frontend requests explicit tag prefixes only, debounces by 500 ms, caches recent suggestions, and honors rate limits **[REQ §§2, 13; M5-C02]** |
| `GET /api/session`, `GET /api/session/state`, `POST/DELETE /api/session/favorites/{id}`, `POST /api/session/seen/{id}` | Optional future server-side state; not part of v1 | Not implemented; requires explicit future approval |
| `GET /health/live`, `/health/ready` | Ops | Readiness excludes live upstream calls **[M1-C01 contract]** |

**Resolved contract decisions (O5 / D10):**

- The current requirements describe safe source resolution and streaming but do not define the exact field alias. **[INF, D10]** Use `playbackUrl`; a relay-bound descriptor carries only the internal relay path.
- Keep `/source` as the place where the direct-vs-relay decision is communicated and `/api/stream/{id}` relay-only **[REQ §§8, 12; D10]**.
- **[INF]** The `quality` preference (`auto|hd|sd`) is selected on `/source` and echoed as a constrained enum in the relay playback path, so subsequent Range requests resolve to the same variant. This is not a URL target parameter; arbitrary URLs remain prohibited.

---

## 8. State Ownership Map

| State | Owner | Lifetime | Persistence | Type |
|---|---|---|---|---|
| Playback position, buffering, volume actual | Browser media engine (`<video>`) | Element lifetime | None | REQ |
| Player state machine | Frontend player store (derived from video events) | Open item | None | REQ |
| Loaded result pages, search context, scroll position | Frontend search-context store | Until context discarded | RAM | REQ |
| Favorites, seen, search history, saved searches | Frontend session store (v1 authoritative) | Page lifetime; state is lost on reload | RAM only | REQ |
| Playback/UI settings | Frontend settings store | Tab lifetime | RAM only | REQ |
| Anonymous server session | Not used in v1 | Not applicable | Not implemented | Deferred |
| Upstream auth token | Backend auth manager | Until expiry/401 | RAM only | REQ |
| Resolved source descriptors | Backend resolver cache | Seconds to minutes | RAM only | INF |
| Source URLs / signatures | Resolver only | Ephemeral | Never persisted, never logged | REQ |
| Persistent favorites/settings | Future account service | n/a in v1 | Opt-in only | REQ (future) |

**Single-owner rule [REQ]:** each datum has exactly one authoritative owner. Favorites, seen IDs, history, and saved searches belong to the frontend RAM store in v1; they are not synchronized to a backend session.

---

## 9. Security & Privacy Boundaries

```mermaid
flowchart LR
  subgraph Z1["Zone 1: User device (untrusted client)"]
    B["Browser: RAM state only, no storage APIs, no SW cache"]
  end
  subgraph Z2["Zone 2: Edge"]
    PX["TLS reverse proxy: no body buffering, header caps, trusted client-IP"]
  end
  subgraph Z3["Zone 3: Application (trusted, holds secrets)"]
    A["API: validation, limits, CORS allowlist, CSP and security headers"]
    R["Resolver and Relay: ID-only, host allowlist, timeouts"]
    T["Auth token and signed URLs: never leave this zone"]
  end
  subgraph Z4["Zone 4: Upstream (external, untrusted input)"]
    U["RedGIFs API and CDN"]
  end
  B -->|"HTTPS"| PX --> A --> R
  R --- T
  R -->|"allowlisted hosts only"| U
  B -.->|"direct CDN, only if classified safe"| U
```

| Boundary | Control | Type |
|---|---|---|
| SSRF / open relay | ID-only endpoint; upstream URL resolved server-side; allowlist and public-IP check; connect only to the exact validated DNS addresses; reject private/loopback/link-local targets, embedded credentials, redirects, and non-HTTPS schemes | REQ |
| Token leakage | Token confined to Zone 3; redacted logging (no bearer, cookies, signed URLs, session contents, full query history) | REQ |
| Bandwidth/memory abuse | Per-IP and per-session stream caps; bounded chunk reads; connect/header/idle/total timeouts; abort upstream on disconnect | REQ |
| Session exhaustion | No backend session store or session endpoint in v1; optional future backend sessions require TTL, size limits, and cleanup | REQ / FUTURE |
| Malformed upstream | Strict parsing, size/header limits, per-item drop with warning | REQ |
| XSS / clickjacking / CORS | No unsafe HTML for metadata; CSP + frame-ancestors none; same-origin preferred, explicit allowlist otherwise | REQ |
| Client-side persistence | No localStorage, IndexedDB, Cache Storage, or service worker; cookies avoided in anonymous mode | REQ |
| Privacy claim wording | "Does not *intentionally* persist media or application data locally" and no stronger | REQ |
| Client-IP trust | Only honor forwarded-IP headers from the configured proxy | INF |
| Relay re-resolution per Range | Cache descriptor in RAM to bound upstream amplification | INF |
| CSP tuning | Narrow `media-src`/`img-src` to what the chosen direct/HLS strategy needs rather than blanket `https:` | INF (spec says tune) |
| Privacy exposure of direct paths | Thumbnails and any direct media expose the user's IP and referrer to third-party hosts; no-referrer mitigates only part | OPEN (O3) |

---

## 10. External Integration Architecture

```mermaid
flowchart TD
  subgraph Internal["Internal contract (stable)"]
    IF["UpstreamMediaProvider: authenticate, search, get_media, get_creator, suggest_tags, resolve_source"]
    MODELS["Canonical models: MediaItem, MediaSource, Creator, SearchResult"]
    ERRS["Internal error taxonomy"]
  end
  subgraph Adapter["RedGIFs adapter (volatile, isolated)"]
    AU["Temporary-token auth, single-flight refresh on 401"]
    TP["Pooled transport with bounded retries and Retry-After"]
    MP["Response mapping and tolerant parsing"]
    CFG["Config: API base, headers, feature flags"]
  end
  subgraph Tests["Isolation tests"]
    CT["Contract tests against recorded/live upstream, run separately"]
    FK["Fake provider for all other test suites"]
  end
  IF --- MODELS
  IF --- ERRS
  AU --> TP --> MP
  MP --> MODELS
  TP --> ERRS
  CT -.-> Adapter
  FK -.-> IF
```

- **Replaceability [REQ §6, D3]:** whether the adapter wraps a third-party library or a thin first-party HTTP client is an adapter-internal choice. **[INF]** Keep that implementation detail behind the mapper.
- **Failure isolation [REQ §18; M1-C01 contract]:** upstream health is reported separately from process readiness.
- **Media switches [M2-C05]:** `ENABLE_DIRECT_MEDIA=false` forces MP4 relay. `ENABLE_HLS` defaults to false; when enabled, native-HLS-capable clients may receive supported VOD playlists through the same-origin HLS resource relay. MP4 remains the fallback.
- **Upstream change playbook [M6-C06]:** URL or format changes should be fixed only in the adapter/resolver plus contract tests.
- **Compliance gate [REQ §§6, 7, 21; O6]:** verify upstream terms, rate limits, and permitted use before live operation. Fail safely on 403s and do not bypass access controls **[REQ §11]**.
- **Image hosts [INF]:** thumbnails are requested by the frontend from metadata URLs; no backend image proxy or local thumbnail cache is implemented **[REQ §10]**.

---

## 11. Development Milestones (7)

Consolidated from the spec's M0–M8. **[INF]** Security basics are pulled forward into the relay milestone because a "POC" relay without ID-only access, an allowlist, and timeouts would be unsafe to even demo.

| # | Milestone | Scope | Exit gate | Spec map |
|---|---|---|---|---|
| **M1** | **Foundations & test harness** | Repo, CI, backend/frontend shells, config, error envelope, canonical models, provider interface with fake provider, OpenAPI generation, **filesystem-write monitoring harness** | Builds and tests green; harness runs on an empty app and reports zero writes | M0 |
| **M2** | **Upstream adapter & resolver** | Auth lifecycle, search/media/creator/tags, normalization, source selection and classification, source cache, error mapping | Contract tests pass; stable errors for 401/404/429/timeouts | M1 |
| **M3** | **Streaming POC (gating)** | Direct-vs-relay decision, relay with Range/206/416, disconnect cleanup, ID-only/allowlist/timeouts/concurrency caps, bare test page with native `<video>` | Play, pause, seek, retry, next work; zero media files; relay memory flat across a large object | M2 + early M6 |
| **M4** | **Player** | Player store/state machine, controls, keyboard map, retry/skip/open, quality fallback | Playback E2E passes incl. failure recovery | M3 |
| **M5** | **Discovery UI & session features** | Search UX/chips/autocomplete, grid, infinite scroll, cancellation, overlay navigation, favorites/seen/random/history in RAM, settings, Privacy Mode indicator, a11y | Browsing + keyboard + responsive E2E pass; no-persistent-storage test passes | M4 + M5 |
| **M6** | **Hardening** | Rate limits, CORS/CSP/headers finalization, log redaction audit, threat-model review, load tests, tuned stream limits | Security suite passes; targets met or documented | M6 + M7 |
| **M7** | **Release** | Container/proxy config, health/metrics, runbook, docs with accurate privacy wording, full no-download compliance run | Production checklist and release-blocking privacy tests pass | M8 |

---

## 12. Milestone Dependency Graph

```mermaid
flowchart LR
  M1["M1 Foundations and harness"] --> M2["M2 Adapter and resolver"]
  M2 --> M3["M3 Streaming POC (gate)"]
  M3 --> M4["M4 Player"]
  M4 --> M5["M5 Discovery UI and session"]
  M5 --> M6["M6 Hardening"]
  M6 --> M7["M7 Release"]

  M1 -.->|"frontend shell and mocks can proceed in parallel"| M4
  M2 -.->|"search contract enables grid work early"| M5
  M3 -.->|"security basics reused, not redone"| M6
  M1 -.->|"harness runs in every CI build"| M7
```

Solid arrows are hard dependencies. Dotted arrows are permitted parallelism or reuse. The M3 POC gate is an approved implementation-plan constraint, not an additional product requirement.

---

## 13. Architecture Decision Summary

| # | Decision | Rationale | Type |
|---|---|---|---|
| D1 | Browser-native playback; no custom decoder | Hardware decoding, seeking, audio, buffering for free | REQ |
| D2 | Backend adapter owns all upstream concerns | Isolates volatility; keeps tokens off the client | REQ |
| D3 | Provider interface between services and adapter | Replaceability and testability | REQ |
| D4 | Resolver is the reliability boundary; relay is a first-class fallback | Upstream URLs are not reliably browser-playable | REQ |
| D5 | ID-only, Range-capable, bounded relay; no generic proxy | Eliminates SSRF/open-relay class | REQ |
| D6 | RAM-only state; no DB in v1 | Privacy model; simpler infrastructure | REQ |
| D7 | `Store` interface on the frontend | Account mode later without rewrite | REQ |
| D8 | Frontend is authoritative for favorites/seen/history in v1; no backend session API is required | One owner; fewer moving parts; avoids server session affinity | REQ |
| D9 | Short-TTL RAM source cache in the resolver | Avoids re-resolving on each Range request | INF |
| D10 | `/source` is the only place direct-vs-relay is communicated; stream endpoint is relay-only and carries only an optional validated quality enum | Clean contract; removes redirect ambiguity while preserving the source variant on Range requests | INF |
| D11 | HLS is opt-in; relay VOD playlists, segments, and initialization maps; use MP4 as fallback | Rewritten opaque handles preserve the no-arbitrary-URL boundary; never forward unsupported live, encrypted, or low-latency playlists; return `unsupported_media` only when MP4 fallback is unavailable | REQ |
| D12 | Same-origin deployment by default | Simplifies CORS, CSP, cookie-free model | REQ (preferred) |
| D13 | Concurrency caps as primary capacity control | Streams and bandwidth, not request rate, are the scarce resource | REQ |
| D14 | Pull basic relay security into the POC milestone | Avoid shipping an unsafe prototype | INF |
| D15 | Single process or session-sticky routing if backend sessions are kept | In-RAM session store is per-process | INF |
| D16 | Backend session endpoints are optional future functionality, not part of v1 | Keeps required temporary state in frontend RAM and matches the approved v1 privacy model | REQ |

---

## 14. Open Architectural Questions

| # | Question | Recommended default |
|---|---|---|
| **O1 (resolved)** | Does v1 need backend sessions? | No. Frontend RAM-only state is required for v1; backend session endpoints are optional future functionality (D16). |
| **O2** | If backend sessions are used with multiple workers, how is the in-RAM store kept consistent? | Single worker or sticky routing, or defer per O1. |
| **O3** | Direct playback and direct thumbnails expose user IP and referrer to third-party hosts, and signed CDN URLs reach the browser. Is that acceptable for the privacy positioning? Does the CDN enforce hotlink or header checks that make direct playback unreliable in practice? | **[INF]** Implement a conservative classifier; expect relay to be the common path until `direct_vs_relay_ratio` data says otherwise. Decide image proxying only if privacy requirements tighten (it would add a bandwidth path the spec currently excludes). |
| **O4 (resolved)** | Should HLS be supported in v1? | Yes, opt-in for VOD playlists, segments, and initialization maps; unsupported live, encrypted, and low-latency playlists fall back to MP4 or fail explicitly when no fallback exists (D11). |
| **O5 (resolved)** | Resolve spec inconsistencies: `url` vs `playbackUrl`; stream endpoint redirect vs relay-only; quality carrier; "approved direct URL" definition. | Resolved by D10 and the API contract in §7 above. |
| **O6** | Upstream terms, rate limits, and permitted use for the intended deployment (hosted especially). | Gate any hosted or public release on this review. |
| **O7** | Who is allowed to use a hosted relay? The spec has per-IP limits but no access control, so an internet-facing relay is an open bandwidth resource. | Private/trusted-network mode first; define access control before any public hosting. |
| **O8** | Audience gating (age or legal) for hosted mode is unspecified. | Out of scope for the architecture; needs a product/legal call before hosted release. |
| **O9** | Deep-linkable URLs for search or player state vs. privacy (browser history is the browser's, not the app's). | Keep URL state minimal; document the distinction. |
| **O10 (resolved)** | What does Privacy Mode OFF mean in v1, given there is no opt-in persistence? | Privacy Mode remains locked ON; state is not persisted (D16). |
| **O11** | Source-cache TTL and eviction policy values. | Set from M6 load testing, not guessed; no backend session cap is needed in v1. |
| **O12** | Browser support matrix (native HLS, Fullscreen API, mobile autoplay policies). | Define before M4 E2E tests. |
| **O13** | Where do metrics/logs go in local mode if zero persistence is desired? | stdout only; metrics endpoint optional. |

---

## 15. Recommended Implementation Order

1. **Repo, CI, shells, config, error envelope, canonical models, OpenAPI** (M1).
2. **Filesystem-write monitoring harness**, wired into CI from day one, so the no-download guarantee is tested continuously rather than at the end (M1) **[INF]**.
3. **Provider interface + fake provider**, so every downstream suite can run without upstream (M1).
4. **Adapter: auth lifecycle, media lookup, source classification** with contract tests (M2).
5. **Search, creator, tags** through the adapter, with normalization and per-item error tolerance (M2).
6. **Resolver with source cache** and the internal error taxonomy (M2).
7. **Relay: Range forwarding, bounded reads, disconnect cleanup, ID-only/allowlist/timeouts/concurrency caps** (M3).
8. **Bare test page with native `<video>`**: prove play, pause, seek, retry, next, zero media files, flat memory. **Do not proceed until this passes** (M3 implementation-plan gate).
9. **Player store/state machine, controls, keyboard map, failure UX** (M4).
10. **Search UX, chips, autocomplete, grid, infinite scroll, cancellation** (M5).
11. **Overlay navigation, thumbnail rail, info/creator panels** (M5).
12. **Session features in RAM: favorites, seen, random, history, settings, Privacy Mode indicator; accessibility pass** (M5).
13. **Rate limits, CORS/CSP finalization, redaction audit, load testing, tuned stream limits, threat-model review** (M6).
14. **Deployment config, health/metrics, runbook, docs with precise privacy wording; full no-download compliance run** (M7).

**Before step 7:** settle O3. O1, O4, O5, and O10 are resolved.
**Before any hosted release:** settle O6, O7, and O8.