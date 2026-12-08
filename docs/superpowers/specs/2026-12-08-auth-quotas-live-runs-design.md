# Auth, Quotas, Live Runs, and Public-Site Polish (Final Plan)

## 1. Intent and scope

Circuit Sketcher is live at `https://circuit-sketcher.duckdns.org` (`main` at `fd7ba06`) with the CircuitJS bench, live rule checks, the `ngspice` proof strip, Quick Fix (Arm 1), Postgres checkpoints, and seven recorded replays. Live agent routes (`/api/threads*`) are already implemented behind `LIVE_RUNS=1`, which is off in production because there is no sign-in or abuse control.

This document specifies the **final plan** for Circuit Sketcher:

1. **Auth, quotas, and live runs:** GitHub and Google OAuth sign-in, revocable Postgres sessions with CSRF protection, per-user thread ownership and active-run leases, atomic per-user and global daily run caps with a kill switch, and turning live runs on in production.
2. **Public-site polish (thematically aligned to Blueprint whiteprint):** Custom error and maintenance pages served with real HTTP status codes (`404`, `500`, `503`), Privacy Policy, Terms of Service, Cookie Policy with a quiet essential-cookie notice, About and Contact pages, full SEO and social sharing metadata (`favicon`, `og-image.png`, `sitemap.xml`, `robots.txt`), and polished bench UI states (boot loading screen, tightened empty states, status notifications, confirmation dialogs for destructive actions, inline form validation, and friendly error copy).

This document supersedes the remaining Weeks 4 through 9 and `v2.0` roadmap in Section 13 of [2026-12-01-circuit-sketcher-design.md](2026-12-01-circuit-sketcher-design.md).

## 2. Goals, non-goals, and anti-goals

### Goals
- Sign-in with **GitHub OAuth** and **Google OAuth** (open sign-up; each provider appears in the UI whenever its env vars are set, so GitHub can launch live immediately even if Google Cloud restricts `duckdns.org`).
- Minimal account data (`provider`, `provider_user_id`, `display_name`), revocable server-side sessions in Postgres (`HttpOnly`, `SameSite=Lax`, `Secure` on HTTPS), and CSRF + `Origin` protection on all state-changing authenticated routes.
- Thread ownership (`threads.owner_id`) enforced on every `/api/threads/*` route, plus a Postgres active-run lease replacing `_LOCKS` in `src/circuit_sketcher/api/runs.py`.
- Atomic **per-user daily run cap** (default `10` per UTC day) and **global daily run cap** (default `100` per UTC day) in Postgres, plus `LIVE_RUNS=0` as an instant kill switch.
- Production rollout on `https://circuit-sketcher.duckdns.org` with `LIVE_RUNS=1`: signed-in users fix any circuit live (starter or edited) and see remaining daily quota; anonymous visitors keep `/check` and gallery replays; editing a circuit while signed out prompts sign-in and preserves the drawing across the OAuth redirect.
- Standalone Blueprint-styled static pages (`/about`, `/contact`, `/privacy`, `/terms`, `/cookies`, `/404.html`, `/500.html`, `/maintenance.html`), real HTTP error status codes via Caddy, full SEO/OG/favicon/sitemap/robots assets, and polished bench UI states (loading screen, empty states, notifications, destructive-action confirmations, friendly validation and error messages).

### Non-goals (cut from the original roadmap)
- Undo/fork time-travel tree UI, LangGraph Store, MCP server, signed read-only share links, admin role or eval dashboards.
- Token-spend middleware and BYOK (bring your own API key).
- Arms 2 and 3 (`deepagents`, skills, supervisor, `Send` fan-out, Verifier, Monte Carlo), `spec-tasks`, E2/E3, online judge/alerts/annotation queue, photo-cut writeup, `langgraph dev` video, and `v2.0` Docker Compose.
- Collecting email addresses, auto-linking GitHub and Google accounts, or building a backend contact form / SMTP mailer (contact is direct email + optional GitHub Issues link).
- Analytics or third-party tracking scripts.

### Anti-goals
- Allowing anonymous callers to invoke LLMs, or allowing one user to read, run, or resume another user's thread.
- Allowing a failed deploy or rollback to reactivate a pre-auth release (`fd7ba06`) while `LIVE_RUNS=1`.
- Quota race conditions letting concurrent requests exceed per-user or global daily limits.
- Wiping an edited circuit when the user signs in, or silently wiping an edited circuit when switching gallery examples.
- Loosening `deploy/Caddyfile`'s enforcing CSP (`script-src 'self'`, `connect-src 'self'`, `form-action 'self'`) or exposing secrets to Caddy, the web bundle, or `sim-worker`.
- Serving HTTP `200` on unknown URLs or returning HTML error pages on `/api/*` endpoints.
- Pinning Postgres connections across long-running LLM streams or exceeding `max_connections = 20` / 1 GB RAM on `cs-vm`.
- Shipping a production auth-bypass flag or dev backdoor.

## 3. Constraints

- **Host:** OCI `VM.Standard.E2.1.Micro` (1/8 OCPU, 1 GB RAM, 2 GB swap, Ubuntu 24.04), single `uvicorn` worker behind Caddy (`--proxy-headers --forwarded-allow-ips 127.0.0.1`), native Postgres 16 on loopback (`max_connections = 20`, `shared_buffers = 64MB`), currently 451 / 952 MB idle RAM.
- **Hardening:** `circuit-sketcher-api.service` runs with `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateTmp=yes`, `NoNewPrivileges=yes`; the API writes nothing to disk.
- **Dependencies:** Zero new Python runtime dependencies (`httpx`, `psycopg[binary]`, `psycopg_pool`, `fastapi` are already installed) and zero new JS runtime dependencies (no client-side router, no auth library, no CSS framework).
- **Theme consistency:** Every new page, error screen, dialog, banner, favicon, and OG image uses the exact Blueprint whiteprint tokens in `web/src/styles/tokens.css` (Prussian ink on pale whiteprint paper, brownline red pencil for errors only, Chakra Petch / IBM Plex Sans / IBM Plex Mono self-hosted fonts, 0px radius, hairline rules, no drop shadows) and passes `sloplint`.
- **Contact and legal details:** Support email is `ahmedashraaff113@gmail.com` (`mailto:ahmedashraaff113@gmail.com`). GitHub Issues link is controlled by optional build-time env var `VITE_GITHUB_ISSUES_URL` (omitted cleanly until the repo is published on GitHub, avoiding dead links).
- **Free tier and data terms:** Gemini free tier (`QUICKFIX_MODEL`) and Groq free tier (`FALLBACK_MODEL`), $0 budget. Gemini free tier uses prompt data to improve Google products (`docs/verify/day1.md`); `/privacy`, `/about`, and the sign-in notice state this plainly.
- **Test suites:** Default `uv run pytest -q` stays DB-free; `uv run pytest -m postgres` verifies real Postgres SQL and concurrency. Existing anonymous tests (`tests/e2e/test_live_check.py`, `tests/e2e/test_replay.py`) must keep passing against `BASE_URL=https://circuit-sketcher.duckdns.org` with `LIVE_RUNS=1`.
- **House rules:** No em dashes in code comments, UI copy, issue messages, or docs (`AGENTS.md`). Nothing pushed to GitHub unless the owner asks.

## 4. Approaches considered

### Auth and session architecture
1. **Direct OAuth over `httpx` + Postgres auth/quota tables (picked):** Small `auth.py` module running GitHub and Google OAuth 2.0 (Authorization Code + PKCE `S256`) with `httpx` and stdlib `secrets`/`hashlib`, fetching identity from each provider's userinfo endpoint after server-side token exchange (no JWT or crypto libraries). Five small tables in Postgres 16 sharing one `psycopg_pool.ConnectionPool` with `PostgresSaver`, plus an in-memory store for DB-free unit tests. Zero new packages on the 1 GB VM, immediate logout revocation, and strict CSP stays intact.
2. **`authlib` + Starlette signed cookie sessions + Postgres for threads/quotas (rejected):** Adds `authlib` and compiled `cryptography` dependencies on the 1 GB VM and drops server-side logout revocation.
3. **Hosted auth (Clerk / Auth0) + JWT validation (rejected):** Requires loosening `Caddyfile`'s `'self'` CSP, adds another vendor free tier, and breaks the Blueprint visual language.

### Database choice
1. **Keep Postgres 16 for everything (picked):** Postgres 16 is already installed, backed up nightly, and using 41 MB RAM on `cs-vm`. Sharing the existing DB and pool avoids checkpoint/backup/systemd rework and keeps `ProtectSystem=strict` untouched.
2. **Replace Postgres completely with SQLite (`SqliteSaver` + auth/quota tables) (rejected):** Saves ~41 MB RAM, but adds rework across `checkpoint.py`, `bootstrap.sh`, `backup.sh`, `restore.sh`, and `circuit-sketcher-api.service`.

### Public pages, SEO, and error pages
1. **Vite multi-page static HTML + Caddy `handle_errors` (picked, Designer's call):** Vite builds `index.html` alongside standalone Blueprint HTML pages (`about.html`, `contact.html`, `privacy.html`, `terms.html`, `cookies.html`, `404.html`, `500.html`, `maintenance.html`) sharing `tokens.css`, `base.css`, and self-hosted fonts. Social crawlers and Google OAuth see unique `<title>`, `<meta description>`, and Open Graph tags without JS, Caddy returns real `404`/`500`/`503` HTTP status codes even when FastAPI is down, and no React Router dependency is added.
2. **Client-side React Router SPA (rejected):** Adds a runtime router dependency, returns identical `index.html` meta tags to social crawlers, cannot serve error/maintenance pages when JS fails or Caddy cannot reach the API, and returns `200` on unknown paths unless duplicated in Caddy.

## 5. Architecture and contracts

### 5.1 Database schema and store protocol (Postgres 16 + in-memory test double)

One `psycopg_pool.ConnectionPool` (`min_size=2, max_size=6`, `autocommit=True`, `row_factory=dict_row`) is opened in `app.py`'s lifespan when `LIVE_RUNS=1` and `DATABASE_URL` is set, and shared by `PostgresSaver(pool, serde=lab_serde())` and `PostgresAuthStore(pool)`. (`psycopg` 3 supports explicit atomic transactions via `with conn.transaction():` on `autocommit=True` connections.)

When `DATABASE_URL` is unset (unit tests and local no-DB dev), `app.state.auth_store` defaults to an `InMemoryAuthStore` guarded by a `threading.Lock` implementing the exact same store protocol. `app.state.auth_store` is initialized to `InMemoryAuthStore()` at module import time so `TestClient(app)` without lifespan continues to work, and `_lifespan` swaps it to `PostgresAuthStore(pool)` when `LIVE_RUNS=1` and `DATABASE_URL` is set (restoring `InMemoryAuthStore()` on shutdown).

New CLI setup entry point: `python -m circuit_sketcher.api.store setup` (idempotent `CREATE TABLE IF NOT EXISTS` and indexes).

Tables in the `circuit` database:

1. `users`:
   - `id UUID PRIMARY KEY`
   - `provider TEXT NOT NULL CHECK (provider IN ('github', 'google'))`
   - `provider_user_id TEXT NOT NULL`
   - `display_name TEXT NOT NULL` (trimmed to max 64 chars)
   - `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
   - `UNIQUE (provider, provider_user_id)`
2. `oauth_states`:
   - `state_hash BYTEA PRIMARY KEY` (SHA-256 of 256-bit random `state`)
   - `provider TEXT NOT NULL CHECK (provider IN ('github', 'google'))`
   - `code_verifier TEXT NOT NULL` (PKCE S256 verifier)
   - `nonce_hash BYTEA NOT NULL` (SHA-256 of `cs_oauth` cookie value)
   - `expires_at TIMESTAMPTZ NOT NULL` (10 min TTL; consumed via `DELETE ... RETURNING`, expired rows pruned opportunistically on login)
3. `sessions`:
   - `token_hash BYTEA PRIMARY KEY` (SHA-256 of 256-bit random `cs_session` cookie value)
   - `user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE`
   - `csrf_token TEXT NOT NULL` (256-bit URL-safe random string)
   - `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
   - `expires_at TIMESTAMPTZ NOT NULL` (Designer's call: fixed 14-day TTL; expired rows pruned opportunistically on login)
   - Indexes on `user_id` and `expires_at`.
4. `threads`:
   - `thread_id TEXT PRIMARY KEY` (32 lowercase hex chars, matching `_THREAD_ID`)
   - `owner_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE`
   - `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
   - `active_run_id TEXT NULL`
   - `lease_expires_at TIMESTAMPTZ NULL`
   - Index on `owner_id`.
5. `daily_runs`:
   - `day_utc DATE NOT NULL`
   - `user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE`
   - `run_count INTEGER NOT NULL CHECK (run_count >= 0)`
   - `PRIMARY KEY (day_utc, user_id)`

### 5.2 OAuth 2.0 flows, cookies, and CSRF

#### Provider configuration
- `PUBLIC_ORIGIN`: required whenever any OAuth provider is configured (e.g. `https://circuit-sketcher.duckdns.org` in prod; `http://127.0.0.1:<port>` in local dev/e2e). Used to construct `redirect_uri` (`{PUBLIC_ORIGIN}/api/auth/callback/{provider}`) so untrusted `Host` headers are never used.
- `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` (optional pair: both set enables `"github"`).
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (optional pair: both set enables `"google"`).
- Startup fails fast if a provider has only one of ID/secret set, or if any provider is enabled while `PUBLIC_ORIGIN` is unset or lacks an `http://` or `https://` scheme.
- Cookie `Secure` attribute is `True` whenever `PUBLIC_ORIGIN` starts with `https://` (`False` on local `http://127.0.0.1`).
- Optional test-only origin overrides (`GITHUB_OAUTH_ORIGIN`, `GITHUB_API_ORIGIN`, `GOOGLE_AUTH_ORIGIN`, `GOOGLE_TOKEN_ORIGIN`, `GOOGLE_USERINFO_ORIGIN`), defaulting to the real HTTPS GitHub/Google origins. Startup rejects any override unless its scheme is `https` OR its host is `127.0.0.1`/`localhost`, letting Playwright e2e run the real browser OAuth flow against a local mock server with zero auth-bypass code.

#### Auth HTTP routes
- `GET /api/config`: Always `200`, `Cache-Control: no-store`. Returns `{"live_runs": bool, "providers": list[str]}` (`providers` is `[]` when `live_runs` is `false`, else the configured subset of `["github", "google"]`).
- `GET /api/auth/me`: Always `200`, `Cache-Control: no-store`. When `LIVE_RUNS != "1"` or no valid non-expired `cs_session` cookie: `{"user": null, "csrf_token": null, "quota": null}`. When signed in:
  ```json
  {
    "user": {"id": "<uuid>", "provider": "github", "display_name": "alice"},
    "csrf_token": "<token>",
    "quota": {
      "used": 2,
      "limit": 10,
      "remaining": 8,
      "resets_at": "2026-12-09T00:00:00Z",
      "global_exhausted": false
    }
  }
  ```
- `GET /api/auth/login/{provider}`: Requires `LIVE_RUNS == "1"` (`403`), configured provider (`404`), and IP rate limit (`429`). Generates `state`, PKCE `code_verifier` + `S256` `code_challenge`, and `nonce`; writes `oauth_states`; sets `cs_oauth` cookie (`HttpOnly`, `SameSite=Lax`, `Secure` per `PUBLIC_ORIGIN`, `Path=/api/auth`, `Max-Age=600`); redirects `302` to:
  - GitHub: `{GITHUB_OAUTH_ORIGIN}/login/oauth/authorize` (`client_id`, `redirect_uri`, `state`, `code_challenge`, `code_challenge_method=S256`, `scope=read:user`).
  - Google: `{GOOGLE_AUTH_ORIGIN}/o/oauth2/v2/auth` (`client_id`, `redirect_uri`, `response_type=code`, `scope=openid profile`, `state`, `code_challenge`, `code_challenge_method=S256`).
- `GET /api/auth/callback/{provider}`: Requires `LIVE_RUNS == "1"` (`403`), configured provider (`404`), and IP rate limit (`429`). Always clears `cs_oauth` cookie (`Max-Age=0`, `Path=/api/auth`).
  - If query contains `error`: deletes matching `oauth_states` row if `state` is present and redirects `302` to `/?auth_error=cancelled`.
  - Validates `code`, `state`, and `cs_oauth` cookie by atomically consuming `oauth_states` via `sha256(state)`, verifying `provider`, `hmac.compare_digest(row.nonce_hash, sha256(cookie))`, and `expires_at > now()`. Mismatch/expiry redirects `302` to `/?auth_error=failed`.
  - Exchanges `code` + `code_verifier` via `httpx` (10 s timeout, `follow_redirects=False`):
    - GitHub: `POST {GITHUB_OAUTH_ORIGIN}/login/oauth/access_token` (`Accept: application/json`), then `GET {GITHUB_API_ORIGIN}/user` (`Authorization: Bearer <token>`, `Accept: application/vnd.github+json`). Identity: `str(id)`; display name: `login` or `name` or `"GitHub user"`.
    - Google: `POST {GOOGLE_TOKEN_ORIGIN}/token`, then `GET {GOOGLE_USERINFO_ORIGIN}/v1/userinfo` (`Authorization: Bearer <token>`). Identity: `str(sub)`; display name: `name` or `given_name` or `"Google user"`.
    - Provider access tokens are never persisted or logged. Upstream errors log without tokens and redirect `302` to `/?auth_error=failed`.
  - Upserts `users`, inserts `sessions` (14-day TTL), sets `cs_session` cookie (`HttpOnly`, `SameSite=Lax`, `Secure` per `PUBLIC_ORIGIN`, `Path=/`, `Max-Age=1209600`), redirects `302` to `/`.
- `POST /api/auth/logout`: Requires `LIVE_RUNS == "1"` (`403`), valid session (`401`), valid `X-CSRF-Token` (`403`), and same-origin `Origin` when present (`403`). Deletes session row, clears `cs_session` cookie, returns `200 {"ok": true}`.

#### CSRF rule
Every state-changing authenticated route (`POST /api/auth/logout`, `POST /api/threads`, `POST /api/threads/{id}/runs`, `POST /api/threads/{id}/resume`) verifies:
1. Valid non-expired `cs_session` cookie (`401`).
2. `X-CSRF-Token` header matches `session.csrf_token` via `hmac.compare_digest` (`403`).
3. If `Origin` header is present, it matches `PUBLIC_ORIGIN` (when set) or the request URL's own origin (`403`).

`POST /api/check` and `POST /api/preview` remain anonymous and stateless (protected by existing IP rate limiter and `MAX_BYTES` cap).

### 5.3 Thread ownership, active-run lease, and quota enforcement

Order of checks on `/api/threads*`:

1. **Kill switch:** `LIVE_RUNS == "1"` (`403`: `"Live runs are paused right now. Watch a replay of a real run instead."`).
2. **Auth:** valid session (`401`: `"Sign in with GitHub or Google to run live fixes."`).
3. **CSRF + Origin:** on `POST` routes (`403`: `"Your session check failed. Reload the page and try again."`).
4. **Rate limit:** `POST /api/threads` checks IP rate limiter (`429`).
5. **Thread ownership (`/{thread_id}*`):** validates `_THREAD_ID` regex and `threads.owner_id == user.id`. Missing thread OR wrong owner both return `404` (`"No such thread."`).
6. **Payload validation:** body size (`413`) and JSON/schema (`422`) on `/runs` and `/resume` happen before acquiring a lease or charging quota.
7. **Active-run lease (replaces `_LOCKS`):** `acquire_lease(thread_id, owner_id, run_id, ttl_seconds=300)` runs atomic `UPDATE threads SET active_run_id = %s, lease_expires_at = now() + interval '5 minutes' WHERE thread_id = %s AND owner_id = %s AND (active_run_id IS NULL OR lease_expires_at < now())`. 0 rows -> `409` (`BUSY`). Released in worker thread `finally` (and on pre-stream refusal/error) via `WHERE thread_id = %s AND active_run_id = %s`. No DB connection is held open during the stream.
8. **Graph pause/edit check:** `_refusal(lab, thread_id, want_paused, decision)` -> `409` or `422`. On refusal or `500`, lease is released and no quota is consumed.
9. **Atomic daily quota reservation (`POST /api/threads/{id}/runs` ONLY; `/resume` NEVER consumes quota):**
   - Configurable env vars: `USER_DAILY_RUNS` (default `10`), `GLOBAL_DAILY_RUNS` (default `100`).
   - Inside `with conn.transaction():`: `SELECT pg_advisory_xact_lock(hashtext('daily_runs:' || %s))` on the UTC date string (held ~1 ms), check `SUM(run_count) < global_limit` and user `run_count < user_limit`, upsert `run_count + 1`, commit.
   - User limit hit -> release lease, `429` (`"You have used all {limit} live fixes for today. Quota resets at 00:00 UTC."`).
   - Global limit hit -> release lease, `429` (`"Daily live-fix capacity has been reached for today. Try again after 00:00 UTC, or watch a replay."`).
   - Designer's call on refunds: once a valid run starts, its quota unit is not refunded on user rejection or upstream `ModelBusy`, keeping reservation strictly atomic and preventing retry storms.
10. **Run metadata:** `_run_config(thread_id, user_id)` adds `"user_id": sha256(str(user_id)).hexdigest()[:16]` to LangSmith `metadata`.

### 5.4 Bench UI, auth UX, and polished UI states

#### TopBar layout states (Blueprint whiteprint, 48px bar)
```
Kill switch off (LIVE_RUNS=0):
[ CIRCUIT SKETCHER ]  [ LED with no resistor v ]  Replays of real runs                            About

Live runs on, signed out:
[ CIRCUIT SKETCHER ]  [ LED with no resistor v ]  Replays  |  Sign in: [GitHub] [Google]          About

Live runs on, signed in:
[ CIRCUIT SKETCHER ]  [ LED with no resistor v ]  Live · 8 of 10 left       alice  Sign out       About
```
(`About` in the TopBar links to `/about`. A quiet hairline footer at the bottom of the right-hand Inspector column links to `/about`, `/contact`, `/privacy`, `/terms`, and `/cookies`.)

#### Auth and quota bench behavior
- On mount, `App.tsx` fetches `/api/config` and `/api/auth/me` in parallel.
- **Signed out:** Unedited gallery circuits play replays on `Fix it` (preserving anonymous `test_replay.py`). Edited circuits (or starters without replays) show an inline notice in `Fix` with direct **Sign in with GitHub** / **Sign in with Google** buttons and the data notice (`"Live fixes send your circuit to Gemini or Groq."`), or `"Live runs are paused right now. Load an example to watch a replay."` when `live_runs` is false.
- **Circuit preservation across OAuth redirect (Designer's call):** Clicking Sign in stores `{ example, xml: sim.exportCircuit(), edited }` in `sessionStorage` (`cs_pending_circuit`) before `window.location.assign('/api/auth/login/' + provider)`. On load, `App.tsx` consumes `cs_pending_circuit` via a ref so the gallery-loader effect restores the exact drawing and preserves `baseline = stripSimState(GALLERY[example].xml)` when `edited` was true.
- **OAuth return and errors:** `?auth_error=cancelled` or `?auth_error=failed` displays a friendly failure notification and clears the query string with `window.history.replaceState`. Returning signed in after clicking Sign in displays a quiet success notification (`"Signed in as {display_name}."`).
- **Signed in (`live_runs && user`):** `Fix it` runs live on any circuit with `X-CSRF-Token` on all `POST` requests and refreshes `/api/auth/me` after run start or `429`. When `quota.remaining === 0` or `quota.global_exhausted`, live `Fix it` is disabled with a clear UTC-reset message, and unedited gallery examples offer a secondary `"Watch replay"` button. A `401` response clears auth state and notifies `"Your session ended. Sign in again to run live fixes."`. Sign out calls `POST /api/auth/logout`, resets run state, clears auth state, and shows `"Signed out."`.

#### Polished UI states (Blueprint whiteprint)
1. **Custom loading screen:** While CircuitJS initializes (`sim === null`), the canvas stage shows a themed Blueprint whiteprint loading sheet (`"Loading circuit bench..."` with drafting hairline progress indicator, `role="status"`), rather than a blank iframe. If CircuitJS fails to load, the stage shows a friendly Blueprint error panel with a `"Reload bench"` button.
2. **Empty states:** Clean Blueprint copy across all empty states: empty canvas (`"Draw a part or load an example. Checks run as you edit."`), clean circuit (`"No problems found."`), signed-out Fix panel, and quota-exhausted Fix panel.
3. **Success and failure notifications:** A quiet Blueprint status strip (`<div role="status" aria-live="polite">` for success in Prussian ink hairline; `<div role="alert">` for failures in brownline red pencil, never `<ul aria-live>` so `test_live_check.py`'s issue observer is untouched) with a dismiss button for sign-in, sign-out, verified fix, session expiry, quota limit, and network errors.
4. **Confirmation dialogs for destructive actions (Designer's call):** A keyboard-accessible Blueprint `<dialog>` modal (Escape to cancel, focus managed, 0px radius, hairline border) confirms before:
   - Switching to another gallery example when the current circuit has unsaved user edits (`edited === true`). Unedited switches proceed immediately with no dialog (keeping `test_live_check.py` and `test_replay.py` instant).
   - Signing out while an agent proposal is awaiting approval.
5. **Friendly form validation and friendly errors:**
   - `ApprovalCard.tsx`: displays inline brownline pencil validation messages beside any invalid edited component value (e.g., `"Enter a positive number."` for `<= 0`, `"Enter a valid number."` for empty/NaN) with `aria-invalid="true"` and `aria-describedby` instead of silently disabling `"Approve with my values"`.
   - Friendly error audit across `checkLoop.ts`, `runStream.ts`, `preview.ts`, `useRun.ts`, and `api/app.py` / `api/runs.py`: network failures (`TypeError` / offline) map to `"Could not reach the server. Check your connection and try again."` and HTTP errors never expose raw stack traces or status-only messages.
   - React `ErrorBoundary` wrapping `<App />` renders a Blueprint `"Something went wrong"` recovery screen with a `"Reload bench"` button and link to `/contact`.
6. **Essential-cookie notice (Designer's call):** Quiet, dismissible Blueprint bottom bar on first visit (`"Circuit Sketcher uses essential cookies only for sign-in. No analytics or tracking."`, link to `/cookies`, `"Got it"` button stored in `localStorage` under `cs_cookie_notice_dismissed`).

### 5.5 Public pages, custom error pages, and SEO/social sharing

#### Vite multi-page build (`web/vite.config.ts`)
Entries built by Vite (all sharing `web/src/styles/tokens.css`, `base.css`, self-hosted `@fontsource` fonts, and a shared `web/src/pages.css` via `web/src/pages.ts`, zero inline scripts/styles):

- `/` (`web/index.html`): Interactive Circuit Bench (`Circuit Sketcher - Interactive Circuit Lab`)
- `/about` (`web/about.html`): What Circuit Sketcher is, how checks/ngspice/Quick Fix work, Privacy/AI summary, plus the full GPL CircuitJS notice (exact repo + commit injected at build time) and SIL OFL font notices (replaces the old `About.tsx` toggle; supersedes the 2026-12-03 no-router ruling while still adding zero client-side router).
- `/contact` (`web/contact.html`): Support email (`mailto:ahmedashraaff113@gmail.com`), response/help scope, and GitHub Issues link (rendered when build-time `VITE_GITHUB_ISSUES_URL` is set).
- `/privacy` (`web/privacy.html`): Privacy Policy (what data is stored: OAuth provider user ID, display name, circuit run history; what is NOT collected: email, tracking/analytics; third-party AI processing: live fixes send circuit XML to Gemini or Groq, noting Gemini free-tier terms; data deletion requests via `ahmedashraaff113@gmail.com`). Reachable directly on `https://circuit-sketcher.duckdns.org/privacy` for Google OAuth consent screen.
- `/terms` (`web/terms.html`): Terms of Service (educational/experimental simulator tool, no warranty for physical hardware safety, acceptable use, daily run quotas and kill switch, MIT/GPL notices).
- `/cookies` (`web/cookies.html`): Cookie Policy documenting the exact two strictly necessary cookies (`cs_oauth`, `cs_session`) and `sessionStorage`/`localStorage` usage (`cs_pending_circuit`, `cs_cookie_notice_dismissed`), confirming zero analytics/advertising cookies.
- `/404.html` (`web/404.html`): Blueprint `404` "Page not found" page (`noindex`) with navigation back to `/`.
- `/500.html` (`web/500.html`): Blueprint `500` "Something went wrong" page (`noindex`) with retry button and link to `/contact`.
- `/maintenance.html` (`web/maintenance.html`): Blueprint `503` "Temporarily unavailable" maintenance page (`noindex`) explaining the bench is undergoing maintenance or restarting, with a retry button and link to `/contact`.

Every standalone page uses the same Blueprint whiteprint header (`CIRCUIT SKETCHER` wordmark linking to `/` + top nav: `Bench`, `About`, `Contact`) and hairline footer (`About`, `Contact`, `Privacy`, `Terms`, `Cookies`).

#### SEO and social sharing assets (`web/public/` + `<head>` metadata)
- Every public page (`/`, `/about`, `/contact`, `/privacy`, `/terms`, `/cookies`) has unique `<title>`, `<meta name="description">`, `<link rel="canonical">`, Open Graph (`og:title`, `og:description`, `og:type`, `og:url`, `og:image`, `og:site_name`), and Twitter Card (`twitter:card=summary_large_image`, `twitter:title`, `twitter:description`, `twitter:image`). Error/maintenance pages include `<meta name="robots" content="noindex">`.
- `web/public/favicon.svg` (Blueprint Prussian ink schematic icon), `web/public/favicon.ico` (32x32), `web/public/apple-touch-icon.png` (180x180).
- `web/public/og-image.png` (`1200x630` PNG rendered in the Blueprint whiteprint palette with Chakra Petch title, drafting grid, and schematic/proof strip visual).
- `web/public/robots.txt` (allows crawling public pages, disallows `/api/`, references `https://circuit-sketcher.duckdns.org/sitemap.xml`).
- `web/public/sitemap.xml` (lists `/`, `/about`, `/contact`, `/privacy`, `/terms`, `/cookies` on `https://circuit-sketcher.duckdns.org`).
- Vite dev/preview middleware plugin in `web/vite.config.ts` mirrors Caddy's clean URLs (`/about` -> `about.html`, etc.) and serves `404.html` with HTTP `404` on unknown non-API paths so local dev and Playwright e2e match production behavior.

#### Caddy routing, maintenance mode, and error handling (`deploy/Caddyfile`)
- Keeps the exact enforcing CSP header unchanged (`script-src 'self'`, `connect-src 'self'`, `form-action 'self'`, etc.).
- Maintenance switch (Designer's call): if `/srv/circuit-sketcher/maintenance.on` exists on disk, non-asset, non-`/api/health` requests rewrite to `/maintenance.html` with HTTP `503` (for `/api/*`, returns `503` JSON `{"detail": "Circuit Sketcher is temporarily down for maintenance. Try again shortly."}`).
- Static page routing: replaces `try_files {path} /index.html` with `try_files {path} {path}.html {path}/index.html` so clean URLs serve their HTML pages and unknown URLs produce a real HTTP `404`.
- `handle_errors`:
  - For `/api/*` paths: returns JSON `{"detail": "..."}` with the upstream/error status code (never HTML).
  - For all other paths: `404` serves `/404.html` (status `404`), `502`/`503`/`504` serves `/maintenance.html` (status `503`), and `500`/other `5xx` serves `/500.html` (status `500`).

### 5.6 Environment, fail-closed deploy rollout, and verification

#### Environment variables (`.env.example` and `/etc/circuit-sketcher/env`)
| Variable | Required when `LIVE_RUNS=1` | Default / Example |
|---|---|---|
| `LIVE_RUNS` | Yes (`1` = on, `0`/unset = kill switch) | `1` |
| `PUBLIC_ORIGIN` | Yes when OAuth configured | `https://circuit-sketcher.duckdns.org` |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | For GitHub login | GitHub OAuth App |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | For Google login | Google Cloud OAuth 2.0 Web Client |
| `USER_DAILY_RUNS` | No | `10` |
| `GLOBAL_DAILY_RUNS` | No | `100` |
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `QUICKFIX_MODEL`, `FALLBACK_MODEL` | Yes | existing Plan 3 vars |
| `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `LANGSMITH_PROJECT` | Optional | existing Plan 3 vars |

Secrets stay solely in `/etc/circuit-sketcher/env` (`0640`, `root:circuit`); `/etc/circuit-sketcher/caddy.env` remains `SITE_HOST` only. Optional build-time `VITE_GITHUB_ISSUES_URL` is read only during `npm run build` on the owner's PC.

#### Fail-closed deploy and two-step production rollout (Designer's call)
1. **Two-step rollout sequence (documented in `deploy/README.md`):**
   - Step A: Deploy the Plan 4 commit to `cs-vm` while `LIVE_RUNS` is still unset/`0`. This creates the 5 new Postgres tables, ships the auth code, static pages, Caddy error handling, and makes the live release auth-capable.
   - Step B: Add `PUBLIC_ORIGIN`, GitHub/Google OAuth credentials, model keys, and `LIVE_RUNS=1` to `/etc/circuit-sketcher/env`, then re-run `deploy/deploy.sh HEAD` (or restart `circuit-sketcher-api` and run the smoke check).
2. **Fail-closed guard in `deploy/deploy.sh`:**
   - `has_auth_store "$dir"` checks `[ -f "$dir/src/circuit_sketcher/api/store.py" ]`.
   - Before activating any release (forward deploy OR automatic rollback on smoke failure), if `LIVE_RUNS=1` in `/etc/circuit-sketcher/env` and `! has_auth_store "$target"`, `deploy.sh` refuses to activate the pre-auth release (and during a failed-smoke rollback stops `circuit-sketcher-api` rather than rolling back to pre-auth `fd7ba06` with `LIVE_RUNS=1`, so anonymous unlimited LLM runs can never be exposed).
   - Manual rollback (`deploy/deploy.sh fd7ba06`) remains supported when `LIVE_RUNS` is off: `setup_db` only runs `api.store setup` when `has_auth_store "$rel"`, and `smoke` only runs `/api/auth/me` and `401` checks when `has_auth_store "$rel"`.
3. **Updated `smoke` check in `deploy/deploy.sh`:**
   - Reads `LIVE_RUNS` from `/etc/circuit-sketcher/env` alongside `SITE_HOST`.
   - Checks `/api/health`, `/api/config` (`live_runs: true` or `false` matching env), `/api/auth/me` (`"user":null` when `has_auth_store`), anonymous `POST /api/threads` (`401` when `LIVE_RUNS=1`, `403` when off), `/api/check` static + sim, `/privacy` (`200`), and `/does-not-exist` (`404` with Blueprint 404 page).
4. **`deploy/restore.sh`:** Reports counts and requires all 3 checkpoint tables plus all 5 auth/quota tables when restoring a Plan 4+ backup.

#### Verification plan
- **Backend unit (`uv run pytest -q`):** OAuth login/callback/PKCE/state/nonce/cancel/error with mocked `httpx`, session expiry + logout revocation, CSRF + `Origin` checks, cross-user thread `404`, active-run lease contention (`409`) and stale-lease recovery, per-user and global daily quotas (`429`), resume free of quota, `LIVE_RUNS=0` kill switch, and updated `test_api_runs.py`.
- **Postgres integration (`uv run pytest -m postgres`):** idempotent table setup, restart durability, concurrent quota race test (20 parallel threads racing cap 5 -> 5 succeed, 15 get `429`), cross-user isolation, active-run lease contention & expiry.
- **Frontend (`npm --prefix web test`, `lint`, `build`, `sloplint`):** TopBar states, inline sign-in prompt, `sessionStorage` drawing preservation, `X-CSRF-Token`, `429`/`401` handling, sign-out reset, boot loading overlay, notification strip, unsaved-edit confirmation `<dialog>`, `ApprovalCard` inline validation, cookie notice dismissal, `ErrorBoundary`, and zero `sloplint` errors/warnings across `web/src`.
- **E2E (`uv run pytest -m "e2e and not network"` + `test_live_run.py`):**
  - Anonymous replay (`test_replay.py`) and live check (`test_live_check.py`) pass with `LIVE_RUNS=1`.
  - Browser OAuth + live-fix e2e test with a local mock OAuth HTTP server on `127.0.0.1`: edit circuit -> click Sign in -> redirect & restore edited drawing -> live Fix it -> Approve -> proof strip -> quota decrements -> Sign out.
  - Public pages and error pages e2e test: `/about`, `/contact`, `/privacy`, `/terms`, `/cookies` render with unique `<title>` and `200`, unknown URL returns `404` with Blueprint 404 page, `robots.txt`/`sitemap.xml`/`favicon.svg`/`og-image.png` return `200`, and switching examples over unsaved edits opens the confirmation dialog.
- **Live VM verification on `https://circuit-sketcher.duckdns.org`:** two-step deploy to `LIVE_RUNS=1`, anonymous live e2e (`test_live_check.py`, `test_replay.py`, plus live page/404/SEO checks) with 0 CSP/page errors, owner verifies GitHub login (+ Google login if enabled on `duckdns.org`) and live fix on an edited circuit, kill switch verification (`LIVE_RUNS=0` -> restart -> replay fallback -> restore `LIVE_RUNS=1`), maintenance page smoke test (`maintenance.on`), and updated `docs/design-notes/deploy-baseline.md`.

## 6. Left to the builder

- Exact module split inside `src/circuit_sketcher/api/` (e.g., `store.py`, `auth.py`, `csrf.py`) and helper naming.
- Exact copywriting polish for `/about`, `/contact`, `/privacy`, `/terms`, `/cookies`, `/404.html`, `/500.html`, and `/maintenance.html` (within the facts and Blueprint voice specified above, and zero em dashes).
- Exact script/recipe to render `web/public/og-image.png`, `favicon.ico`, and `apple-touch-icon.png` from the Blueprint palette and self-hosted fonts.
- Exact CSS layout and responsive rules in `web/src/app.css` and `web/src/pages.css` within `tokens.css` and `sloplint`.
- Exact SQL index names, opportunistic cleanup cadence for expired `oauth_states`/`sessions`, and test helper factoring.
- Updating `docs/rulings.md` with the final scope decision (superseding Weeks 4-9, superseding the 2026-12-03 no-router ruling with static multi-page HTML) and any implementation calls.
