# Plan 4 (final): Auth, Quotas, Live Runs, and Public-Site Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Signed-in visitors (GitHub or Google) run live Quick Fix on any circuit, within a per-user and a global daily cap, on `https://circuit-sketcher.duckdns.org` with `LIVE_RUNS=1`. Anonymous visitors keep the live check and the replays. The site gains real public pages (About, Contact, Privacy, Terms, Cookies), real `404`/`500`/`503` pages, SEO and share metadata, and the bench gains its missing states (boot, empty, notices, confirmations, validation, crash recovery).

**Why now:** Live runs are built (Plan 3) and the bench is designed (Plan 3b), but they are off in production because there is no sign-in and no abuse control. This is the last plan: it supersedes spec 2026-12-01 Section 13 weeks 4 to 9 and `v2.0`.

**Architecture:**
- `src/circuit_sketcher/api/store.py`: the auth store protocol, an `InMemoryAuthStore` (DB-free tests, local dev) and a `PostgresAuthStore` on the same `psycopg_pool.ConnectionPool` as `PostgresSaver`. Five tables, created by `python -m circuit_sketcher.api.store setup`.
- `src/circuit_sketcher/api/auth.py`: GitHub and Google OAuth 2.0 (Authorization Code + PKCE `S256`) over `httpx`, plus `/api/config`, `/api/auth/me`, `/api/auth/login/{provider}`, `/api/auth/callback/{provider}`, `/api/auth/logout`.
- `src/circuit_sketcher/api/session.py`: cookies, the current session, the CSRF + `Origin` dependency, quota limits and the UTC day.
- `src/circuit_sketcher/api/runs.py`: ownership (`404`), the Postgres active-run lease (replaces `_LOCKS`), the atomic quota reservation on `/runs` only, the kill switch.
- `web/`: auth state and UX in the bench, the polished states, and a Vite multi-page build of static Blueprint pages. Caddy serves clean URLs, the maintenance switch and `handle_errors`.
- `deploy/deploy.sh`: a fail-closed `has_auth_store` guard, an auth-aware smoke check, and a two-step rollout.

**Tech Stack:** as Plan 3b. Zero new Python runtime deps (`httpx`, `psycopg[binary]`, `psycopg_pool`, `fastapi` already present). Zero new JS runtime deps. Playwright (already a dev dep) renders the brand images once; the outputs are committed.

**Spec:** [2026-12-08-auth-quotas-live-runs-design.md](../specs/2026-12-08-auth-quotas-live-runs-design.md), all sections. Every task names the sections it implements. [docs/rulings.md](../../rulings.md) applies.

---

## Global Constraints

- **No anonymous LLM call, no cross-user access** (spec 2, anti-goals). Every `/api/threads*` route runs the checks in spec 5.3 in that order; a wrong owner and a missing thread both answer `404 "No such thread."`.
- **No auth bypass.** No env flag, header or route signs anyone in without a provider round trip. The e2e tests sign in through a real browser OAuth flow against a local mock provider, reached only through the origin overrides of spec 5.2, which startup rejects unless `https` or host `127.0.0.1`/`localhost`. Scripted models for e2e live in `tests/e2e/`, never in `src/`.
- **Quota is atomic and never refunded** once a run starts; `/resume` never charges. Refusals (`409`, `422`, `500` before the stream) release the lease and charge nothing.
- **No DB connection is held during a stream.** Lease, quota and session calls each take a pooled connection and return it. Pool: `min_size=2, max_size=6`.
- **The CSP string in `deploy/Caddyfile` does not change** (spec 2 anti-goal). Pages carry no inline `<script>` and no `style=` attribute.
- **Real status codes.** Unknown page URLs answer `404` with the Blueprint 404 page; `/api/*` never answers HTML.
- **Default suite stays DB-free.** `uv run pytest -q` uses `InMemoryAuthStore`; anything needing Postgres is `@pytest.mark.postgres`.
- **Existing anonymous e2e keep passing** with `LIVE_RUNS=1`, locally and against the public URL: `tests/e2e/test_live_check.py`, `tests/e2e/test_replay.py`. Their selectors (`ul[aria-live] li`, `button "Fix it"`, region `Proposed fix`, `select`) stay valid; notices never use `<ul aria-live>`.
- **Accessible names that tests use stay:** region `Agent run`, region `Proposed fix`, region `Check`, buttons `Fix it`, `Approve`, `Approve with my values`, `Reject`, the select `Start from an example`.
- **Blueprint whiteprint only:** every colour, font, space and rule comes from `web/src/styles/tokens.css`; 0px radius, hairlines, no shadows. A new token needs a dated ruling. `sloplint` ends with 0 FAIL and 0 warnings (waivers only on the record, as Plan 3b did).
- **House rules:** no em dashes in code comments, UI copy, messages or docs; no CircuitJS source or upstream circuits committed; every judgment call in `docs/rulings.md` dated; nothing pushed to GitHub. On Windows: `uv run ...`, and `127.0.0.1`, never `localhost`.

## Review Focus

1. **Check order and leaks on `/api/threads*`** (spec 5.3). Kill switch, then `401`, then CSRF/`Origin` `403`, then rate limit, then ownership `404`, then `413`/`422`, then lease `409`, then refusal, then quota `429`. A `401` or `404` must not reveal whether a thread exists. Pinned in Task 3.
2. **Lease and quota bookkeeping.** Every path that takes a lease releases it exactly once (worker `finally`, refusal, `500`, quota refusal); no path charges quota unless the stream starts; `/resume` never charges. Pinned in Tasks 3 and 1 (Postgres race).
3. **OAuth state handling.** `state` single use (`DELETE ... RETURNING`), bound to provider, to the `cs_oauth` nonce cookie (`hmac.compare_digest`), and to a 10 minute expiry; PKCE `S256`; provider tokens never stored or logged; `redirect_uri` only from `PUBLIC_ORIGIN`. Pinned in Task 2.
4. **Fail-closed deploy.** With `LIVE_RUNS=1` neither a forward deploy nor a smoke rollback may activate a release without `store.py`; a failed rollback stops the API instead. Pinned in Task 8 by a local bash test.
5. **The drawing survives sign-in.** `cs_pending_circuit` restores the exact XML and keeps it marked edited; it is read once and removed. Gallery switches over edits ask first; unedited switches stay instant. Pinned in Tasks 5, 6 and 9.
6. **Caddy routing.** Clean URLs, real `404`, `503` maintenance, JSON on `/api/*`, unchanged CSP on error responses too. Pinned in Task 8 (local Caddy in Docker) and the deploy smoke.

---

### Task 0: Branch, ledger, scope ruling

**Spec:** 1, 6.

**Files:**
- Create: this plan (already written), `.superpowers/sdd/2026-12-09-plan-4-auth-quotas-live-runs/progress.md`
- Modify: `docs/rulings.md`

- [ ] **Step 1:** `git checkout -b plan-4-auth-quotas-live-runs main`
- [ ] **Step 2:** Create the ledger with one line per task (`Task N: pending`), updated to `Task N: complete (<sha>)` as each lands.
- [ ] **Step 3: Rulings** (new `## Plan 4` section, dated 2026-12-09): the final scope (this plan supersedes spec 2026-12-01 Section 13 weeks 4 to 9 and `v2.0`; the non-goals of spec 2 are cut, not deferred); the 2026-12-03 "About opens in the side panel, no router" ruling is superseded by static multi-page HTML, still with no client-side router; the 2026-12-07 `_LOCKS` ruling is superseded by the Postgres lease (Task 3).
- [ ] **Step 4: Commit** `git add -A && git commit -m "docs: plan 4, auth, quotas, live runs and public-site polish"`. Expected: one commit, plan + ledger + rulings.

---

### Task 1: Auth store (schema, in-memory double, Postgres, setup CLI) and the shared pool

**Spec:** 5.1, 5.3 (lease and quota SQL).

**Files:**
- Create: `src/circuit_sketcher/api/store.py`
- Modify: `src/circuit_sketcher/graph/checkpoint.py` (pool factory)
- Test: `tests/test_auth_store.py` (contract, both stores), `tests/test_store_postgres.py` (Postgres only), `tests/test_checkpoint.py`

**Interfaces:**
- `checkpoint.open_pool(database_url) -> ContextManager[ConnectionPool]`: `ConnectionPool(url, min_size=2, max_size=6, kwargs={"autocommit": True, "row_factory": dict_row}, open=True)`. `open_checkpointer` uses it (behaviour unchanged).
- `store.py` dataclasses (frozen): `User(id: UUID, provider: str, provider_user_id: str, display_name: str)`, `OAuthState(provider, code_verifier, nonce_hash: bytes, expires_at)`, `Session(token_hash: bytes, user: User, csrf_token: str, expires_at)`, `Usage(used: int, global_used: int)`.
- `class AuthStore(Protocol)`:
  - `put_oauth_state(state_hash: bytes, provider, code_verifier, nonce_hash: bytes, ttl_s=600) -> None`
  - `take_oauth_state(state_hash) -> OAuthState | None` (deletes the row; returns it only if not expired)
  - `prune_expired() -> None` (expired `oauth_states` and `sessions`)
  - `upsert_user(provider, provider_user_id, display_name) -> User` (name trimmed, max 64 chars; an existing user gets the new name)
  - `create_session(token_hash, user_id, csrf_token, ttl_s=1_209_600) -> None`
  - `get_session(token_hash) -> Session | None` (only if `expires_at > now`)
  - `delete_session(token_hash) -> None`
  - `create_thread(thread_id, owner_id) -> None`
  - `owns_thread(thread_id, owner_id) -> bool`
  - `acquire_lease(thread_id, owner_id, run_id, ttl_s=300) -> bool`
  - `release_lease(thread_id, run_id) -> None` (only if `active_run_id = run_id`)
  - `reserve_run(user_id, day: date, user_limit, global_limit) -> Literal["ok", "user", "global"]`
  - `usage(user_id, day) -> Usage`
- `InMemoryAuthStore(clock=lambda: datetime.now(UTC))`: dicts behind one `threading.Lock`; the clock is injectable so tests move time.
- `PostgresAuthStore(pool)`: SQL per spec 5.1 and 5.3. Lease: `UPDATE threads SET active_run_id = %s, lease_expires_at = now() + make_interval(secs => %s) WHERE thread_id = %s AND owner_id = %s AND (active_run_id IS NULL OR lease_expires_at < now())`, `rowcount == 1`. Quota: inside `with conn.transaction():` take `pg_advisory_xact_lock(hashtext('daily_runs:' || %s))` on the ISO day, read the user's `run_count` and the day's `SUM(run_count)`, refuse, else upsert `run_count + 1`.
- `SCHEMA_SQL`: the five tables of spec 5.1 with `CREATE TABLE IF NOT EXISTS` and `CREATE INDEX IF NOT EXISTS` (`sessions_user_id_idx`, `sessions_expires_at_idx`, `threads_owner_id_idx`, `oauth_states_expires_at_idx`).
- `setup_store(database_url)`, `main(argv)`: `python -m circuit_sketcher.api.store setup`; same usage and `DATABASE_URL` errors as `graph.checkpoint`.

- [ ] **Step 1: Write the failing tests.**
  - `tests/test_auth_store.py`, fixture `store` parametrized over `memory` and `pytest.param("postgres", marks=pytest.mark.postgres)` (Postgres: `setup_store`, then a fresh pool; tables truncated per test). Cases: state round trip and single use; expired state gives None; upsert keeps one row per `(provider, provider_user_id)` and trims a 100-char name to 64; session expiry; `delete_session` revokes; `owns_thread` false for another user and for a missing thread; lease taken once (second `acquire` False), released only by its own run id, retaken after expiry (memory: advance the clock; Postgres: `ttl_s=1` and sleep 1.2 s); `reserve_run` with `user_limit=2` gives ok, ok, user; with `global_limit=2` across two users gives ok, ok, global; a new UTC day resets both; `usage` reports both counts.
  - `tests/test_store_postgres.py` (`postgres`): `setup_store` twice succeeds; data survives closing and reopening the pool (restart durability); **race:** 20 threads `reserve_run(same_user, today, user_limit=5, global_limit=100)` give exactly 5 `ok` and 15 `user`; 20 threads on 20 users with `global_limit=5` give exactly 5 `ok` and 15 `global`; 10 threads racing `acquire_lease` on one thread give exactly one True.
  - `test_checkpoint.py`: `open_pool` passes `min_size=2, max_size=6` (monkeypatched `ConnectionPool` records kwargs); `store.main(["bogus"])` and missing `DATABASE_URL` behave like the checkpoint CLI.
- [ ] **Step 2: Run** `uv run pytest tests/test_auth_store.py tests/test_checkpoint.py -v`. Expected: FAIL (no `store` module).
- [ ] **Step 3: Implement** `store.py` and `open_pool`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass. Then Postgres: `docker run -d --rm --name cs-pg -e POSTGRES_PASSWORD=pg -p 127.0.0.1:55432:5432 postgres:16`, `$env:DATABASE_URL="postgresql://postgres:pg@127.0.0.1:55432/postgres"; uv run pytest -m postgres -v`. Expected: all pass, including the existing checkpoint tests.
- [ ] **Step 5: Commit** `git commit -am "feat: auth store with in-memory and postgres backends, shared pool"`

---

### Task 2: OAuth config, auth routes, sessions, CSRF, lifespan wiring

**Spec:** 5.1 (lifespan), 5.2.

**Files:**
- Create: `src/circuit_sketcher/api/auth.py`, `src/circuit_sketcher/api/session.py`, `src/circuit_sketcher/api/limits.py`
- Modify: `src/circuit_sketcher/api/app.py`, `src/circuit_sketcher/api/runs.py` (remove `config_router`)
- Test: `tests/test_auth_config.py`, `tests/test_auth_routes.py`, `tests/auth_helpers.py` (test helper)

**Interfaces:**
- `limits.py`: `RateLimiter` moves here unchanged; `app.py` re-exports it. `app.state.auth_limiter = RateLimiter(rate=0.5, burst=10)` for login and callback.
- `auth.OAuthConfig` (frozen): `public_origin: str | None`, `providers: dict[str, ProviderConfig]` (`client_id`, `client_secret`), origins `github_oauth`, `github_api`, `google_auth`, `google_token`, `google_userinfo` (defaults `https://github.com`, `https://api.github.com`, `https://accounts.google.com`, `https://oauth2.googleapis.com`, `https://openidconnect.googleapis.com`), `secure_cookies: bool`.
- `auth.load_oauth_config(env: Mapping[str, str]) -> OAuthConfig`, raises `ConfigError` when: a provider has only one of ID and secret; a provider is enabled and `PUBLIC_ORIGIN` is unset or not `http(s)://`; an origin override is neither `https` nor host `127.0.0.1`/`localhost`; `LIVE_RUNS=1` with an `https` `PUBLIC_ORIGIN` and no `DATABASE_URL` (in-memory auth is local only; see ruling in Step 5). Read per request (like `LIVE_RUNS`) and once in `_lifespan`, so a bad env stops startup.
- PKCE helpers: `new_secret() -> str` (`secrets.token_urlsafe(32)`), `sha256(s) -> bytes`, `code_challenge(verifier) -> str` (base64url of SHA-256, no padding).
- `app.state.oauth_http = httpx.Client(timeout=10.0, follow_redirects=False)`; tests swap in `httpx.Client(transport=httpx.MockTransport(...))`. Callback is a plain `def` route, so the sync client runs in the threadpool.
- `session.py`: `SESSION_COOKIE = "cs_session"`, `OAUTH_COOKIE = "cs_oauth"`; `current_session(request) -> Session | None` (returns None unless `LIVE_RUNS=1`); `require_session` (`401 "Sign in with GitHub or Google to run live fixes."`); `require_csrf` (`X-CSRF-Token` vs `session.csrf_token` by `hmac.compare_digest`, then `Origin` vs `PUBLIC_ORIGIN` or the request's own origin; `403 "Your session check failed. Reload the page and try again."`); `limits() -> tuple[int, int]` from `USER_DAILY_RUNS` (10) and `GLOBAL_DAILY_RUNS` (100), invalid values fall back to the defaults with a logged warning; `utc_today()`, `next_reset_iso()`.
- Routes (all JSON routes `Cache-Control: no-store`):
  - `GET /api/config` -> `{"live_runs": bool, "providers": [...]}` (`[]` when off; order `github`, `google`).
  - `GET /api/auth/me` -> spec 5.2 shape; quota `{used, limit, remaining, resets_at, global_exhausted}` from `usage()`.
  - `GET /api/auth/login/{provider}`, `GET /api/auth/callback/{provider}`, `POST /api/auth/logout` exactly as spec 5.2 (status codes, cookie attributes, redirect targets `/`, `/?auth_error=cancelled`, `/?auth_error=failed`). Login prunes expired rows opportunistically. Identity: GitHub `str(id)` and `login or name or "GitHub user"`; Google `str(sub)` and `name or given_name or "Google user"`. Upstream failures log the provider and status only.
- `_lifespan`: with `LIVE_RUNS=1` and `DATABASE_URL`: `open_pool` once, `PostgresSaver(pool, serde=lab_serde())` and `PostgresAuthStore(pool)`; with `LIVE_RUNS=1` and no URL: `InMemorySaver` and `InMemoryAuthStore`. `app.state.auth_store = InMemoryAuthStore()` at import and again on shutdown.
- `tests/auth_helpers.py`: `sign_in(client, store, name="alice", provider="github") -> (User, csrf)`: creates a user and a session straight in the in-memory store and sets `cs_session` on the TestClient. Test-only; production has no equivalent.

- [ ] **Step 1: Write the failing tests.**
  - `test_auth_config.py`: each `ConfigError` case above; GitHub-only env enables `["github"]`; `http://127.0.0.1:5173` gives `secure_cookies` False, `https://...` True; override `http://evil.example` rejected, `http://127.0.0.1:9` accepted; `TestClient(app)` with lifespan and a half-configured provider fails to start.
  - `test_auth_routes.py` (MockTransport for GitHub and Google): `/api/config` off and on; `/api/auth/me` signed out, signed in (quota numbers, `resets_at` next UTC midnight), expired session gives `user: null`; login `403` off, `404` unknown or unconfigured provider, `429` after the burst; login `302` URL has `client_id`, `redirect_uri={PUBLIC_ORIGIN}/api/auth/callback/github`, `code_challenge_method=S256`, `scope=read:user` (Google: `response_type=code`, `scope=openid profile`), and sets `cs_oauth` with `HttpOnly`, `SameSite=lax`, `Path=/api/auth`, `Max-Age=600`, `Secure` only for https; callback happy path: token request carries `code_verifier` whose S256 equals the authorize `code_challenge`, user upserted, `cs_session` set (`Path=/`, `Max-Age=1209600`), `302 /`, `cs_oauth` cleared; replayed `state` -> `/?auth_error=failed`; wrong provider for the state, missing or wrong `cs_oauth` cookie, expired state -> `failed`; `?error=access_denied&state=...` deletes the state and goes to `cancelled`; token endpoint `500` or userinfo without `id` -> `failed`, and the access token string appears in no log record (`caplog`); logout `401` without session, `403` without or with wrong CSRF, `403` with `Origin: https://evil.example`, `200` deletes the session (a second `/me` is signed out) and clears the cookie.
- [ ] **Step 2: Run** `uv run pytest tests/test_auth_config.py tests/test_auth_routes.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Keep `test_api_runs.py`'s `/api/config` assertions passing by updating them to the new shape in this task.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Rulings:** the `https` + no `DATABASE_URL` refusal; `auth_limiter` numbers; per-request config reads; invalid quota env falls back to defaults.
- [ ] **Step 6: Commit** `git commit -am "feat: github and google oauth with pkce, revocable sessions, csrf and origin checks"`

---

### Task 3: Thread ownership, active-run lease, daily quotas, kill switch

**Spec:** 5.3.

**Files:**
- Modify: `src/circuit_sketcher/api/runs.py`, `tests/test_api_runs.py`
- Test: `tests/test_api_runs.py`, `tests/test_api_quota.py`

**Interfaces:**
- `FORBIDDEN = "Live runs are paused right now. Watch a replay of a real run instead."`
- `USER_LIMIT = "You have used all {limit} live fixes for today. Quota resets at 00:00 UTC."`, `GLOBAL_LIMIT = "Daily live-fix capacity has been reached for today. Try again after 00:00 UTC, or watch a replay."`
- Router dependencies: `_require_live`, then `require_session`; `POST` routes add `require_csrf`. `POST /api/threads` takes a token from `app.state.limiter` (`429`, `TOO_MANY`), creates the thread row, returns `{"thread_id"}`.
- `_owned_thread(thread_id, session)`: regex then `store.owns_thread`; both failures `404 NOT_FOUND`.
- `_admit(lab, store, thread_id, owner_id, *, want_paused, decision=None, charge: bool) -> tuple[str | None, JSONResponse | None]`: generates `run_id`, `acquire_lease` (`409 BUSY`), `_refusal` (`409`/`422`; exceptions -> `500 OOPS`), then when `charge` `reserve_run(owner, utc_today(), *limits())` (`429` with `USER_LIMIT`/`GLOBAL_LIMIT`); any refusal releases the lease. Returns the `run_id` holding the lease.
- `_drain(..., release: Callable[[], None], ...)`: `finally` calls `release()` inside `try/except` (logged), then puts `_DONE`.
- `_run_config(thread_id, user_id)`: `metadata["user_id"] = sha256(str(user_id)).hexdigest()[:16]`.
- `_LOCKS` is deleted.

- [ ] **Step 1: Write the failing tests.** The `client` fixture signs in alice through `tests/auth_helpers.py` and sends `X-CSRF-Token` on every POST; existing cases keep their assertions.
  - Anonymous: every thread route `401`; with `LIVE_RUNS` unset every route `403` with the new `FORBIDDEN` text, even signed in.
  - CSRF: `POST /api/threads`, `/runs`, `/resume` without the header `403`; wrong header `403`; `Origin: https://evil.example` `403`; matching `Origin` and no `Origin` accepted.
  - Ownership: bob gets `404 "No such thread."` on alice's thread for GET, `/runs`, `/resume`, the same body as a missing thread.
  - Lease: a thread whose lease is held (`store.acquire_lease` called directly) gives `409 BUSY` on `/runs` and `/resume`; after `release_lease` the run starts; a lease expired by the store clock is taken over; after a finished stream the lease is free; `test_state_read_failure_*` still pass (lease released after a `500`).
  - Payload: `413` and `422` happen before any lease or charge (`usage().used` stays 0).
  - Quota (`tests/test_api_quota.py`): `USER_DAILY_RUNS=2`: two runs start, the third is `429` with `USER_LIMIT` text and the lease is free; `GLOBAL_DAILY_RUNS=2` across alice and bob: third run `429` `GLOBAL_LIMIT`; `/resume` after the cap still works and does not change `used`; a refused run (`409` paused) charges nothing; a run whose graph raises after starting stays charged (no refund); `/api/auth/me` reports `used`, `remaining` and `global_exhausted` to match.
  - Metadata: `_run_config(tid, uid)["metadata"]["user_id"]` is 16 hex chars and not the raw UUID.
- [ ] **Step 2: Run** `uv run pytest tests/test_api_runs.py tests/test_api_quota.py -v`. Expected: new cases FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `uv run pytest -q`, then `uv run pytest -m postgres` with the Task 1 container (adds one API-level case to `test_store_postgres.py`: the full `/runs` path on `PostgresAuthStore` with `USER_DAILY_RUNS=1` gives `200` then `429`). Expected: all pass.
- [ ] **Step 5: Rulings:** user cap checked before the global cap (the more specific message wins when both are hit); lease TTL 300 s means a run longer than 5 minutes can be overtaken, accepted because model calls time out well before that.
- [ ] **Step 6: Commit** `git commit -am "feat: per-user threads, postgres run lease and atomic daily quotas"`

---

### Task 4: Web auth plumbing and the friendly error audit

**Spec:** 5.4 (auth behaviour, friendly errors).

**Files:**
- Create: `web/src/auth.ts`, `web/src/useAuth.ts`, `web/src/errors.ts`
- Modify: `web/src/runStream.ts`, `web/src/useRun.ts`, `web/src/checkLoop.ts`, `web/src/preview.ts`
- Test: `web/src/auth.test.ts`, `web/src/errors.test.ts`, `web/src/runStream.test.ts`, `web/src/checkLoop.test.ts`, `web/src/preview.test.ts`, `web/src/useRun.test.ts` (new, happy-dom, fake sim)

**Interfaces:**
- `errors.ts`: `NETWORK = 'Could not reach the server. Check your connection and try again.'`; `messageFor(err: unknown): string` (`TypeError` or `navigator.onLine === false` -> `NETWORK`; `Error` -> its message); `httpMessage(status, detail, fallback)`: the server's `detail` when a string, else a plain sentence per class (`5xx`: `'Something went wrong on our side. Try again.'`, `429`: `'Too many requests. Wait a moment and try again.'`, other: the given fallback with no status number).
- `auth.ts`: types `Provider = 'github' | 'google'`, `Quota`, `AuthUser`, `Auth = { liveRuns, providers, user, csrf, quota }`; `SIGNED_OUT`; `fetchAuth(): Promise<Auth>` (parallel `/api/config` and `/api/auth/me`; any failure gives `liveRuns: false`); `PENDING_KEY = 'cs_pending_circuit'`; `savePending(p: { example: number; xml: string; edited: boolean })`; `takePending(): Pending | null` (reads, removes, validates shape; bad JSON gives null); `signIn(provider, pending)` saves then `window.location.assign('/api/auth/login/' + provider)`; `signOut(csrf): Promise<void>` (`POST /api/auth/logout` with `X-CSRF-Token`).
- `useAuth()`: `{ auth, refresh, clear, signOutNow }`.
- `openStream(url, body?, signal?, headers?)`: extra headers merged on POST; non-2xx throws `HttpError` with `httpMessage`; a network `TypeError` becomes `Error(NETWORK)`.
- `useRun(sim, { csrf, onHttpError })`: `createThread` and both stream POSTs send `X-CSRF-Token`; on `HttpError` 401 or 429 calls `onHttpError(status, message)` before the run is marked failed; `onRunStarted()` callback fires once the `/runs` stream opens (App refreshes `/api/auth/me`). `SIGN_IN_NOTICE` is removed; the replay 404 calls a new `onNoReplay()` option.

- [ ] **Step 1: Write the failing tests:** `messageFor(new TypeError('Failed to fetch'))` is `NETWORK`; `httpMessage(502, null, ...)` has no digits; `takePending` returns the saved object once and then null, and null for garbage; `fetchAuth` maps both payloads and degrades to signed out when `/api/config` fails; `openStream` sends `X-CSRF-Token`; `checkLoop` and `preview` show `NETWORK` on a rejected fetch and no `HTTP 5xx` text on a 502; `useRun` live start sends the header on all three requests and calls `onHttpError(429, ...)` and `onHttpError(401, ...)`.
- [ ] **Step 2: Run** `npm --prefix web test`. Expected: new cases FAIL.
- [ ] **Step 3: Implement.** Python side of the audit: grep `api/app.py` and `api/runs.py` for any `detail` built from an exception or status code alone; there should be none beyond `CircuitJSImportError`/`EditError` reasons (already plain). Record what was found in the ledger.
- [ ] **Step 4: Run** `npm --prefix web test && npm --prefix web run lint`. Expected: pass.
- [ ] **Step 5: Commit** `git commit -am "feat(web): auth client, csrf on live runs, friendly network and http errors"`

---

### Task 5: Bench auth UX (TopBar, sign-in prompt, pending circuit, notices, sign-out, quota)

**Spec:** 5.4 (TopBar states, auth and quota behaviour, notifications).

**Files:**
- Create: `web/src/Notices.tsx`, `web/src/SignInPrompt.tsx`
- Modify: `web/src/App.tsx`, `web/src/TopBar.tsx`, `web/src/Inspector.tsx`, `web/src/app.css`
- Test: `web/src/TopBar.test.tsx`, `web/src/Notices.test.tsx`, `web/src/SignInPrompt.test.tsx`, `web/src/App.test.tsx` (new; fake iframe sim as in `circuitjs.test.ts`, mocked `fetch`)

**Interfaces and copy:**
- `TopBar` props: `auth: Auth`, `onSignIn(provider)`, `onSignOut()`, example props as now (no `showAbout`). States exactly as spec 5.4: off `Replays of real runs`; signed out `Replays` + `Sign in:` + one button per provider (`GitHub`, `Google`, accessible names `Sign in with GitHub`/`Sign in with Google`); signed in `Live · {remaining} of {limit} left`, the display name, `Sign out`. `About` is `<a href="/about">`.
- `Notices`: `Notice = { id: number; kind: 'success' | 'error'; text: string }`; renders `<div role="status" aria-live="polite">` for success and `<div role="alert">` for errors, each with a `Dismiss` button (`aria-label="Dismiss notice"`). Never a list element.
- `SignInPrompt`: under `Fix it` in the `Fix` section. Live on, signed out: `Live fixes send your circuit to Gemini or Groq.` + provider buttons. Live off: `Live runs are paused right now. Load an example to watch a replay.` Quota: user `You have used all {limit} live fixes for today. Quota resets at 00:00 UTC.`; global `Daily live-fix capacity has been reached for today. Try again after 00:00 UTC, or watch a replay.`; plus a secondary `Watch replay` button when the example is unedited.
- `fixIt()`: off -> replay if unedited else paused prompt; on and signed out -> replay if unedited else sign-in prompt; signed in -> live unless quota is spent (then `Fix it` is disabled and the quota prompt shows). Replay 404 shows the sign-in prompt (live on) or the paused prompt (live off).
- Sign in: `savePending({ example, xml: sim.exportCircuit(), edited })` then `signIn`. On mount `pendingRef.current = takePending()`; initial `example` is the pending one; the gallery effect imports `pending.xml` instead of the gallery XML once, and when `edited` sets `baseline = stripSimState(GALLERY[example].xml)` so the drawing stays edited; then clears the ref.
- Return: `?auth_error=cancelled` -> error `Sign-in was cancelled.`; `failed` -> error `Sign-in failed. Try again.`; both then `history.replaceState(null, '', '/')`. Pending present and `/me` signed in -> success `Signed in as {display_name}.`
- `401` from any POST: clear auth, error `Your session ended. Sign in again to run live fixes.` `429`: refresh `/api/auth/me` and show the server's message. Run start: refresh `/api/auth/me`.
- Sign out: `run.reset()`, `signOut(csrf)`, clear auth, success `Signed out.` (failure still clears local state and shows `NETWORK`).

- [ ] **Step 1: Write the failing tests** for each TopBar state (by role and text), the notice roles and dismiss, the prompt variants, and in `App.test.tsx`: signed-out Fix on an unedited example requests `/api/replays/led_no_resistor`; on an edited one shows the prompt and makes no request; clicking `Sign in with GitHub` writes `cs_pending_circuit` with the export and `edited: true` and calls `location.assign('/api/auth/login/github')`; a mount with a pending entry imports exactly that XML, removes the key, and the next Fix is treated as edited; `?auth_error=failed` shows the alert and clears the query; spent quota disables `Fix it` and shows `Watch replay`; a 401 on run start clears the user and shows the session notice; Sign out posts with the CSRF header and resets the run.
- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.** Styles in `app.css` with tokens only; the TopBar stays 48 px and wraps on mobile as Plan 3b's `.band` does.
- [ ] **Step 4: Run** `npm --prefix web test && npm --prefix web run lint && npm --prefix web run build`. Expected: pass.
- [ ] **Step 5: Rulings:** a pending entry marks an OAuth attempt (the success notice needs it); `baseline` from the raw gallery XML keeps a restored drawing edited even if the user had undone every change (accepted edge).
- [ ] **Step 6: Commit** `git commit -am "feat(web): sign-in states, preserved drawing across oauth, quota and session notices"`

---

### Task 6: Polished bench states

**Spec:** 5.4 (polished UI states 1 to 6).

**Files:**
- Create: `web/src/BootSheet.tsx`, `web/src/ConfirmDialog.tsx`, `web/src/ErrorBoundary.tsx`, `web/src/CookieNotice.tsx`, `web/src/InspectorFooter.tsx`
- Modify: `web/src/App.tsx`, `web/src/main.tsx`, `web/src/IssueList.tsx`, `web/src/ApprovalCard.tsx`, `web/src/Inspector.tsx`, `web/src/app.css`
- Delete: `web/src/About.tsx` (its notices move to `about.html` in Task 7)
- Test: `web/src/BootSheet.test.tsx`, `web/src/ConfirmDialog.test.tsx`, `web/src/ErrorBoundary.test.tsx`, `web/src/CookieNotice.test.tsx`, `web/src/ApprovalCard.test.tsx`, `web/src/App.test.tsx`

**Interfaces and copy:**
- `BootSheet({ failed, onReload })`: over the iframe while `sim === null`: `role="status"`, `Loading circuit bench...`, a hairline progress rule (animation off under `prefers-reduced-motion`). On `waitForSim` rejection: `role="alert"` panel `The circuit bench did not load.` + `Reload bench` (`location.reload()`). The iframe keeps loading underneath.
- Empty states: canvas `Draw a part or load an example. Checks run as you edit.` (adds the full stop), clean `No problems found.` (unchanged).
- `ConfirmDialog({ open, title, body, confirmLabel, onConfirm, onCancel })`: `<dialog>` opened with `showModal()`, focus on the cancel button, Escape (`cancel` event) cancels, focus returns to the opener, 0px radius, hairline border. Uses: (a) choosing another example while `edited`: title `Discard your edits?`, body `Switching examples replaces your drawing.`, confirm `Discard and switch`; the select snaps back on cancel; unedited switches never open it. (b) `Sign out` while `view.status === 'awaiting'`: title `Sign out now?`, body `The proposed fix waiting for your approval will be dropped.`, confirm `Sign out`.
- `ApprovalCard`: per changed field, `Enter a valid number.` (empty or not finite) or `Enter a positive number.` (`<= 0` on positive fields) in pencil beside the input, `aria-invalid="true"`, `aria-describedby` to the message id; `Approve with my values` stays disabled while any message shows and no field changed (Plan 3 ruling kept).
- `ErrorBoundary`: class component around `<App />` in `main.tsx`; fallback `Something went wrong` heading, `The bench hit an error it could not recover from.`, `Reload bench` button, link `Contact support` to `/contact`; logs with `console.error`.
- `CookieNotice`: a row at the bottom of `.app` (in the grid, not overlaying the canvas or the inspector): `Circuit Sketcher uses essential cookies only for sign-in. No analytics or tracking.`, link `Cookie policy` to `/cookies`, button `Got it` storing `localStorage['cs_cookie_notice_dismissed'] = '1'`. Hidden when set, and when `localStorage` throws.
- `InspectorFooter`: hairline footer at the end of the inspector with links `About`, `Contact`, `Privacy`, `Terms`, `Cookies`.

- [ ] **Step 1: Write the failing tests** for each component above (happy-dom; if `HTMLDialogElement.showModal` is missing there, the test polyfills it in the test file, not in `src/`), the App switch flow (edited -> dialog -> cancel keeps the drawing and the select value; confirm loads the new example; unedited -> no dialog), sign-out over a pending approval asks first, and `ApprovalCard` messages with their ARIA links.
- [ ] **Step 2: Run** `npm --prefix web test`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `npm --prefix web test && npm --prefix web run lint && npm --prefix web run build`. Expected: pass.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat(web): boot sheet, confirmations, inline validation, error boundary, cookie notice"`

---

### Task 7: Public pages, error pages, multi-page build, SEO and brand assets

**Spec:** 5.5 (Vite multi-page, SEO assets, dev/preview middleware), 3 (contact and legal facts).

**Files:**
- Create: `web/about.html`, `web/contact.html`, `web/privacy.html`, `web/terms.html`, `web/cookies.html`, `web/404.html`, `web/500.html`, `web/maintenance.html`, `web/src/pages.ts`, `web/src/pages.css`, `web/vite-pages.ts`, `web/vite-pages.test.ts`, `web/src/pages.test.ts`, `web/public/favicon.svg`, `web/public/favicon.ico`, `web/public/apple-touch-icon.png`, `web/public/og-image.png`, `web/public/robots.txt`, `web/public/sitemap.xml`, `scripts/render_brand_assets.py`, `scripts/brand/og.html`
- Modify: `web/index.html`, `web/vite.config.ts`, `web/tsconfig.node.json` (include `vite-pages.ts`), `web/src/env.d.ts` (`VITE_GITHUB_ISSUES_URL`)

**Interfaces:**
- `vite-pages.ts` (node side):
  - `PAGES = ['index', 'about', 'contact', 'privacy', 'terms', 'cookies', '404', '500', 'maintenance']` -> `build.rollupOptions.input`.
  - `resolveCleanUrl(pathname, exists: (file) => boolean): string | null`: `/` -> `/index.html`; `/about` -> `/about.html` when it exists; anything with an extension unchanged; `/api/*` -> null (left to the proxy).
  - `injectPageVars(html, { cjsRepo, cjsCommit, issuesUrl })`: replaces `%CJS_REPO%`, `%CJS_COMMIT%`, `%CJS_COMMIT_SHORT%`; removes the block between `<!-- issues -->` and `<!-- /issues -->` when `issuesUrl` is empty, else fills `%GITHUB_ISSUES_URL%`.
  - `pagesPlugin()`: `transformIndexHtml` with `injectPageVars`; `configureServer` and `configurePreviewServer` add a pre-middleware that rewrites clean URLs, and a post-middleware that answers any other non-`/api` GET with the built (preview) or transformed (dev) `404.html` and status `404`. `appType: 'mpa'`.
- `pages.ts`: imports the fonts, `styles/tokens.css`, `styles/base.css`, `pages.css`; binds `button[data-reload]` to `location.reload()`. Every page: one `<script type="module" src="/src/pages.ts">`, the shared header (`CIRCUIT SKETCHER` wordmark to `/`, nav `Bench`, `About`, `Contact`) and footer (`About`, `Contact`, `Privacy`, `Terms`, `Cookies`).
- `<head>` per public page: unique `<title>` (`Circuit Sketcher - Interactive Circuit Lab` for `/`; `About - Circuit Sketcher` and so on), `meta description`, `link rel="canonical"` (`https://circuit-sketcher.duckdns.org/<path>`), `og:title`, `og:description`, `og:type`, `og:url`, `og:image` (`https://circuit-sketcher.duckdns.org/og-image.png`), `og:site_name`, `twitter:card=summary_large_image`, `twitter:title`, `twitter:description`, `twitter:image`, icons (`favicon.svg`, `favicon.ico`, `apple-touch-icon.png`). Error pages: `meta robots noindex`, no canonical.
- Content (facts only, Blueprint voice, no em dashes): About (what it is; checks, ngspice and Quick Fix; Privacy and AI summary incl. Gemini free-tier data use; GPL CircuitJS notice with repo and commit; COPYING link; the one patch; SIL OFL font notices, moved from `About.tsx`); Contact (`mailto:ahmedashraaff113@gmail.com`, what help covers, issues link block); Privacy (stored: provider, provider user ID, display name, sessions, thread ownership, run checkpoints with circuit XML and agent messages, daily run counts; not collected: email, analytics, tracking; Gemini or Groq processing; 14-day on-VM backups; deletion by email); Terms (educational and experimental, no warranty for physical hardware, acceptable use, daily quotas and kill switch, MIT and GPL); Cookies (`cs_oauth`: `/api/auth`, 10 min; `cs_session`: 14 days; `cs_pending_circuit` in `sessionStorage`; `cs_cookie_notice_dismissed` in `localStorage`; no analytics or advertising cookies); 404 (`Page not found`, link to the bench); 500 (`Something went wrong`, `Try again` button, link to Contact); maintenance (`Temporarily unavailable`, maintenance or restart, `Try again`, link to Contact).
- `robots.txt`: allow all, `Disallow: /api/`, `Sitemap: https://circuit-sketcher.duckdns.org/sitemap.xml`. `sitemap.xml`: the six public URLs.
- `scripts/render_brand_assets.py`: Playwright renders `scripts/brand/og.html` (tokens read from `web/src/styles/tokens.css`, Chakra Petch from `web/node_modules/@fontsource`, drafting grid, an LED-resistor schematic and a proof strip motif) to `og-image.png` at 1200x630, and `favicon.svg` to `apple-touch-icon.png` (180x180) and a 32x32 PNG wrapped as `favicon.ico` (PNG-in-ICO, written with `struct`, no new dependency).

- [ ] **Step 1: Write the failing tests.**
  - `vite-pages.test.ts`: clean URL cases incl. `/about/` -> null-or-404 decision (recorded), `/api/x` -> null, `/nope` -> null; `injectPageVars` fills vars and drops or fills the issues block.
  - `pages.test.ts` (node, reads the HTML files): titles unique across the six public pages; each has description, canonical, every OG and Twitter tag above and the icons; error pages carry `noindex`; no file has an inline `<script>` without `src`, a `style=` attribute, `—` or `–`; the contact page has the `mailto:` link; the cookies page names all four keys; `sitemap.xml` lists exactly the six URLs.
  - A Python test `tests/test_brand_assets.py`: `og-image.png` is 1200x630, `apple-touch-icon.png` 180x180 (PNG header read with `struct`), `favicon.ico` has a valid ICO header.
- [ ] **Step 2: Run** `npm --prefix web test` and `uv run pytest tests/test_brand_assets.py`. Expected: FAIL.
- [ ] **Step 3: Implement**, then `uv run python scripts/render_brand_assets.py` and look at the PNGs.
- [ ] **Step 4: Run** `npm --prefix web test && npm --prefix web run lint && npm --prefix web run build`; `dir web/dist/*.html` lists all nine pages; `uv run pytest -q`. Expected: pass. Then `npm --prefix web run preview` and `curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:4173/about` -> `200`, `/nope` -> `404`.
- [ ] **Step 5: Rulings:** cookie notice on the bench only (static pages set no cookies); trailing-slash handling; PNG-in-ICO; page title pattern.
- [ ] **Step 6: Commit** `git add -A && git commit -m "feat(web): public, legal and error pages, multi-page build, seo and brand assets"`

---

### Task 8: Caddy routing, fail-closed deploy, smoke, restore, env and rollout docs

**Spec:** 5.5 (Caddy), 5.6.

**Files:**
- Modify: `deploy/Caddyfile`, `deploy/deploy.sh`, `deploy/restore.sh`, `deploy/README.md`, `deploy/CONTEXT.md`, `.env.example`
- Test: `tests/test_deploy_guard.py`

**Design:**
- Caddyfile: a `(security_headers)` snippet holding the existing `header` block byte for byte, imported in the site and in `handle_errors`. Order: `@maintenance` (file `/srv/circuit-sketcher/maintenance.on` exists, and path is not `/api/health`, `/assets/*`, `/circuitjs/*`, the icons, `og-image.png`, `robots.txt`, `maintenance.html`): `/api/*` -> `respond` JSON `{"detail": "Circuit Sketcher is temporarily down for maintenance. Try again shortly."}` `503` with `Content-Type: application/json`; else rewrite to `/maintenance.html`, `file_server { status 503 }`. Then `handle /api/*` (unchanged proxy). Then static: `try_files {path} {path}.html {path}/index.html`, `file_server`. `handle_errors`: `/api/*` -> JSON `detail` per code (`502`/`503`/`504`: `Circuit Sketcher is restarting. Try again shortly.`; others: `Something went wrong on our side. Try again.`) with the error status; pages `404` -> `/404.html` status 404; `502`/`503`/`504` -> `/maintenance.html` status 503; other -> `/500.html` status 500.
- `deploy.sh` remote part, inside `# >>> guard` / `# <<< guard` markers so the test can run it alone:
  - `ENV_FILE=${ENV_FILE:-/etc/circuit-sketcher/env}`, `env_value NAME` (last assignment, quotes stripped, via `sudo sed`; `SUDO` overridable), `live_on` (`[ "$(env_value LIVE_RUNS)" = 1 ]`), `has_auth_store DIR` (`[ -f "$DIR/src/circuit_sketcher/api/store.py" ]`), `may_activate DIR` (`! live_on || has_auth_store "$DIR"`).
  - Before `build_api`: `may_activate "$rel" || { echo "refusing: LIVE_RUNS=1 and $sha has no auth store" >&2; exit 1; }`.
  - Smoke-failure rollback: `if may_activate "$prev"; then activate "$prev"; else sudo systemctl stop circuit-sketcher-api; echo "API stopped: will not roll back to a pre-auth release with LIVE_RUNS=1" >&2; fi`.
  - `setup_db`: checkpoint setup, then `api.store setup` when `has_auth_store "$rel"`.
  - `smoke`: health; `/api/config` parsed with `python3 -c` (`live_runs` must equal `live_on`; when on, `providers` non-empty); when `has_auth_store "$rel"`: `/api/auth/me` contains `"user":null`, anonymous `POST /api/threads` is `401` (on) or `403` (off); `/api/check` static and sim as now; `/privacy` `200`; `/does-not-exist` `404` and contains `Page not found`. Every check ends in `|| return 1`.
- `restore.sh`: reports all eight tables; the three checkpoint tables are required; if any of `users`, `oauth_states`, `sessions`, `threads`, `daily_runs` is present all five are required (a pre-Plan 4 dump has none and still restores).
- `.env.example`: adds `PUBLIC_ORIGIN`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `USER_DAILY_RUNS=10`, `GLOBAL_DAILY_RUNS=100`, and a commented test-only block for the five origin overrides.
- `deploy/README.md`: owner steps for the GitHub OAuth App and Google Web Client (callback URLs `https://circuit-sketcher.duckdns.org/api/auth/callback/github|google`, Google consent screen links `/privacy` and `/terms`), the two-step rollout (Step A deploy with `LIVE_RUNS` off; Step B add the vars and `LIVE_RUNS=1`, re-run `deploy/deploy.sh HEAD`), the kill switch (`LIVE_RUNS=0`, `sudo systemctl restart circuit-sketcher-api`), maintenance (`touch /srv/circuit-sketcher/maintenance.on`, `rm` to end it), and the restore drill with eight tables.

- [ ] **Step 1: Write the failing test** `tests/test_deploy_guard.py` (skips when no `bash` on PATH; on Windows Git Bash): extracts the guard block from `deploy.sh`, runs it with `SUDO=` and a temp `ENV_FILE`: `LIVE_RUNS=1` + dir without `store.py` -> `may_activate` fails; with it -> passes; `LIVE_RUNS=0`, unset, or `LIVE_RUNS="0"` -> passes either way; a later `LIVE_RUNS=1` line wins over an earlier `0`; `LIVE_RUNS="1"` (quoted) counts as on. Also `bash -n deploy/*.sh` exits 0.
- [ ] **Step 2: Run** `uv run pytest tests/test_deploy_guard.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Local Caddy check** (Docker, not a committed test): `npm --prefix web run build`, then `docker run --rm -d --name cs-caddy -p 127.0.0.1:8088:8088 -e SITE_HOST=:8088 -v ${PWD}/deploy/Caddyfile:/etc/caddy/Caddyfile -v ${PWD}/web/dist:/srv/circuit-sketcher/web caddy:2`. Expected with `curl.exe -s -o NUL -w "%{http_code}"`: `/` 200, `/about` 200, `/nope` 404 (body has `Page not found`, CSP header present), `/api/health` 502 as JSON (no API running) and `/` still 200; after `docker exec cs-caddy touch /srv/circuit-sketcher/maintenance.on`: `/` 503 maintenance HTML, `/api/check` 503 JSON, `/assets/<a file>` 200. `caddy validate` in the same image passes. Record results in the ledger; stop the container.
- [ ] **Step 5: Run** `uv run pytest -q`. Expected: pass.
- [ ] **Step 6: Rulings:** the guard block markers and its local test; JSON error text per status; the restore rule for pre-Plan 4 dumps; the maintenance allow list.
- [ ] **Step 7: Commit** `git commit -am "feat(deploy): clean urls, error and maintenance pages, fail-closed live-run guard, auth smoke"`

---

### Task 9: End-to-end: mock OAuth, signed-in live fix, public pages, anonymous suites with live runs on

**Spec:** 5.6 (verification plan, E2E).

**Files:**
- Create: `tests/e2e/mock_oauth.py`, `tests/e2e/scripted_api.py`, `tests/e2e/test_auth_flow.py`, `tests/e2e/test_public_pages.py`
- Modify: `tests/e2e/appserver.py`, `tests/e2e/test_live_check.py`, `tests/e2e/test_replay.py`, `tests/e2e/test_live_run.py`

**Design:**
- `mock_oauth.py`: a stdlib `ThreadingHTTPServer` on `127.0.0.1:<free>` with GitHub's paths: `/login/oauth/authorize` (records `code_challenge`, redirects to `redirect_uri?code=<random>&state=<state>`), `/login/oauth/access_token` (checks `client_id`, `client_secret`, `code`, and S256 of `code_verifier` against the recorded challenge; else `400`), `/user` (`{"id": 4242, "login": "e2e-alice"}` for the bearer it issued; else `401`). Context manager `mock_github() -> origin`.
- `scripted_api.py`: `python -m tests.e2e.scripted_api --port N` patches `circuit_sketcher.api.app.primary_model`/`fallback_model` with `ScriptedChatModel` answering `proposal_message()` (repeated) and runs uvicorn on `127.0.0.1`. Lives under `tests/`, never imported by `src/`.
- `serve_app(logs, env, *, sim_unavailable=False, scripted=False)`: picks both ports first and substitutes `{web}` in env values with the web base URL (for `PUBLIC_ORIGIN`); `scripted` starts `tests.e2e.scripted_api` instead of `uvicorn`.
- `test_live_check.py` and `test_replay.py` local runs start the API scripted with `LIVE_RUNS=1` (no keys, no DB), and against `BASE_URL` unchanged.
- `test_auth_flow.py` (`e2e`, not `network`): API scripted, `LIVE_RUNS=1`, `USER_DAILY_RUNS=3`, `PUBLIC_ORIGIN={web}`, `GITHUB_CLIENT_ID/SECRET` test values, `GITHUB_OAUTH_ORIGIN` and `GITHUB_API_ORIGIN` = the mock. Steps: load `/`, wait for the LED issue; edit the drawing (import the gallery XML with R value text changed via the frame, then wait for the check); click `Fix it` -> the sign-in prompt shows, no run starts; click `Sign in with GitHub` -> back on `/` with `Signed in as e2e-alice.`, the TopBar shows `Live · 3 of 3 left`, and `CircuitJS1.exportCircuit()` still has the edit; click `Fix it` -> region `Proposed fix` -> `Approve` -> the proof panel (`Checked by ngspice` when a worker answers, else `Not verified: the simulator is unavailable.`, as Plan 3b's replay test); TopBar shows `Live · 2 of 3 left`; `Sign out` -> `Signed out.` and the `Sign in with GitHub` button is back. Second case: `?auth_error=cancelled` shows the alert and the URL becomes `/`. Every case asserts no page errors and no console errors except the known CircuitJS `service-worker.js` one (Plan 2 ruling).
- `test_public_pages.py` (`e2e`, local or `BASE_URL`): `/about`, `/contact`, `/privacy`, `/terms`, `/cookies` answer 200 with unique titles; `/does-not-exist` answers 404 with `Page not found`; `/robots.txt`, `/sitemap.xml`, `/favicon.svg`, `/og-image.png` answer 200; on the bench, an edited drawing plus a different example opens the `Discard your edits?` dialog, Escape keeps the drawing, confirm switches; the cookie notice hides after `Got it` and stays hidden on reload.
- `test_live_run.py` (`e2e`, `network`): same sign-in through the mock provider, then the real models as before.

- [ ] **Step 1: Write the tests** above (they are the failing tests for this task's harness).
- [ ] **Step 2: Run** `uv run pytest -m "e2e and not network" -v`. Expected first: failures in the new modules until the harness exists.
- [ ] **Step 3: Implement** the harness and fix any app bug the tests find (each with a unit test first, in `web/src` or `tests/`).
- [ ] **Step 4: Run** `uv run pytest -m "e2e and not network" -v`. Expected: all pass (the `led_overcurrent` replay case keeps its Plan 3b skip).
- [ ] **Step 5: Commit** `git add -A && git commit -m "test(e2e): mock oauth sign-in and live fix, public and error pages, anonymous suites with live runs on"`

---

### Task 10: Sweep (sloplint, Unslop, finish review, browser check)

**Spec:** 3 (theme consistency), 5.4, 5.5.

- [ ] **Step 1: Lint.** With `npm --prefix web run dev` up: `node ~/.claude/skills/hallmark/scripts/sloplint.mjs web/src --scope app --render --url http://127.0.0.1:5173/`, and for the pages `node ~/.claude/skills/hallmark/scripts/sloplint.mjs web/about.html web/contact.html web/privacy.html web/terms.html web/cookies.html web/404.html web/500.html web/maintenance.html web/src/pages.css --scope page`. Fix every FAIL and warning; waivers only in a stamp block with a reason. Then `npm --prefix web run lint`. Expected: 0 FAIL, 0 warnings.
- [ ] **Step 2: Unslop checklist** on the bench in its new states and on every page.
- [ ] **Step 3: Finish review** in fresh context (subagent, Hallmark `gates.md` section 6). Fix what it lists.
- [ ] **Step 4: Browser check** at 1280x800 and 390x844: boot sheet, signed-out prompt, dialogs by keyboard alone (Tab, Escape, Enter) with visible focus, notices, cookie notice, every page and the 404; no console errors beyond the known one.
- [ ] **Step 5: Screenshots** into `docs/design-notes/img/`: `bench-signed-in.png`, `bench-sign-in-prompt.png`, `page-about.png`, `page-404.png`.
- [ ] **Step 6: Commit** `git add -A && git commit -m "style: plan 4 sweep fixes and screenshots"`

---

### Task 11: Docs and maps

**Files:** `docs/rulings.md`, `src/circuit_sketcher/CONTEXT.md`, `web/CONTEXT.md`, `tests/CONTEXT.md`, `scripts/CONTEXT.md`, `deploy/CONTEXT.md`, `README.md`

- [ ] **Step 1:** Maps name the new modules (`store.py`, `auth.py`, `session.py`, `limits.py`; the web components; the pages and `vite-pages.ts`; `render_brand_assets.py`; the e2e harness) and drop `About.tsx`. README states live fixes need sign-in and the daily caps.
- [ ] **Step 2:** Any judgment call made during Tasks 1 to 10 and not yet recorded goes into `docs/rulings.md`.
- [ ] **Step 3: Commit** `git commit -am "docs: plan 4 maps and rulings"`

---

## Step 4 (review), run after Task 11

A fresh-context review of the whole branch against this plan and the spec, Review Focus first. Findings go to the ledger; one fix pass, each fix a failing test first, one commit `fix: plan 4 review findings (...)`. Then every exit-criteria suite below.

## Step 5 (merge and deploy), run after the review passes

- [ ] **Merge:** `git checkout main && git merge --no-ff plan-4-auth-quotas-live-runs -m "merge: plan 4 auth quotas live runs"`.
- [ ] **Step A:** with `LIVE_RUNS` unset on the VM, `deploy/deploy.sh main`. Expected: smoke passes (`live_runs:false`, `/api/auth/me` `user:null`, anonymous `POST /api/threads` 403, `/privacy` 200, `/does-not-exist` 404). `ssh cs-vm "sudo -u postgres psql -d circuit -c '\dt'"` lists the eight tables.
- [ ] **Owner step:** create the GitHub OAuth App (and the Google client if Google allows `duckdns.org`), then append `PUBLIC_ORIGIN`, the client IDs and secrets and `LIVE_RUNS=1` to `/etc/circuit-sketcher/env` (the owner pastes secrets; they never pass through this chat).
- [ ] **Step B:** `deploy/deploy.sh main`. Expected: smoke passes with `live_runs:true`, `providers` non-empty, anonymous `POST /api/threads` 401.
- [ ] **Guard on the VM:** `deploy/deploy.sh fd7ba06` with `LIVE_RUNS=1`. Expected: `refusing: ...`, exit 1, `readlink /srv/circuit-sketcher/current` unchanged.
- [ ] **Live e2e:** `BASE_URL=https://circuit-sketcher.duckdns.org uv run pytest -m e2e tests/e2e/test_live_check.py tests/e2e/test_replay.py tests/e2e/test_public_pages.py -v`. Expected: pass, 0 CSP violations and 0 page errors in the console.
- [ ] **Owner checks:** GitHub sign-in (and Google if enabled) and one live fix on an edited circuit, quota drops by one; kill switch (`LIVE_RUNS=0`, restart, the bench falls back to replays and the prompt says live runs are paused; restore `LIVE_RUNS=1`); maintenance (`touch .../maintenance.on`: page and `/api/check` answer 503; `rm`: back to normal).
- [ ] **Outcomes:** `docs/design-notes/plan-4-outcomes.md` (exit criteria with evidence, sloplint result line, open issues) and an updated `docs/design-notes/deploy-baseline.md` (RAM idle and during a run, pool connections). Commit `docs: plan 4 outcomes`. Nothing pushed.

---

## Exit criteria for Plan 4

- `uv run pytest -q` passes (DB-free).
- `uv run pytest -m postgres` passes against Postgres 16, including the 20-thread quota races (exactly 5 succeed) and lease contention.
- `npm --prefix web test`, `npm --prefix web run lint` and `npm --prefix web run build` pass; the build holds all nine HTML pages.
- `sloplint` on `web/src` (`--scope app`) and on the pages (`--scope page`) ends with 0 FAIL and 0 warnings.
- `uv run pytest -m "e2e and not network"` passes, including `test_auth_flow.py` (mock OAuth sign-in, preserved drawing, live fix, quota decrement, sign-out), `test_public_pages.py`, and `test_live_check.py` / `test_replay.py` with `LIVE_RUNS=1`.
- `uv run pytest tests/test_deploy_guard.py` passes and the local Caddy check results are in the ledger.
- Live: two-step deploy done, smoke passes with `LIVE_RUNS=1`, the VM guard refuses `fd7ba06`, the live e2e passes against the public URL with no CSP or page errors, the owner's sign-in and live fix, kill switch and maintenance checks pass, `deploy-baseline.md` and `plan-4-outcomes.md` are committed.
- Every judgment call is in `docs/rulings.md`. No em dashes added. Nothing pushed to GitHub.

## Deferred (beyond the final plan)

- Account deletion in the UI (by email for now), account linking across providers.
- An off-VM backup copy (2026-12-08 ruling).
- Rate limiting in Caddy (2026-12-07 ruling stands while one uvicorn worker runs).
