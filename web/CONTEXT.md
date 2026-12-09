# web/ - browser app and public HTML pages

Interactive React bench wrapping the CircuitJS iframe plus Vite multi-page static public, legal, and error pages. No client-side router.

| Path | What it holds |
|---|---|
| `index.html` | Interactive Circuit Bench entry (`/`), SEO/OG meta tags and icons |
| `about.html`, `contact.html`, `privacy.html`, `terms.html`, `cookies.html` | Static public and legal pages served at extensionless clean URLs |
| `404.html`, `500.html`, `maintenance.html` | Custom `noindex` Blueprint error and 503 maintenance pages |
| `vite.config.ts`, `vite-pages.ts` | MPA build inputs (`PAGES`), clean URL middleware, `%CJS_*%` / `%GITHUB_ISSUES_URL%` substitution, dev/preview 404 handling |
| `public/` | Built `circuitjs/` (gitignored), `circuitjs-skin.css`, `OFL.txt`, `robots.txt`, `sitemap.xml`, `favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, `og-image.png` |
| `src/App.tsx`, `src/main.tsx` | Root bench state, `ErrorBoundary`, CircuitJS sync, check loop, OAuth pending-circuit restoration |
| `src/auth.ts`, `src/useAuth.ts`, `src/errors.ts` | `/api/config` & `/api/auth/*` client, `cs_pending_circuit` sessionStorage helper, friendly error mapping |
| `src/TopBar.tsx`, `src/Notices.tsx`, `src/SignInPrompt.tsx` | Top bar mode/quota/OAuth controls, status/alert strip, inline sign-in / paused / quota prompt |
| `src/BootSheet.tsx`, `src/ConfirmDialog.tsx`, `src/CookieNotice.tsx`, `src/InspectorFooter.tsx`, `src/ErrorBoundary.tsx` | Loading/boot-failure sheet, keyboard `<dialog>` confirmations, dismissible cookie bar, footer links, error fallback |
| `src/Inspector.tsx`, `src/IssueList.tsx`, `src/Snapshot.tsx`, `src/RunPanel.tsx`, `src/RunTimeline.tsx`, `src/ApprovalCard.tsx`, `src/ProofPanel.tsx` | Issue register, SVG marker preview, agent step timeline, editable approval card, before/after ngspice proof strip |
| `src/checkLoop.ts`, `src/preview.ts`, `src/runStream.ts`, `src/runState.ts`, `src/useRun.ts`, `src/circuitjs.ts`, `src/markers.ts`, `src/opText.ts`, `src/strip.ts`, `src/units.ts` | Debounced checks, SVG edit preview, SSE stream reducer, CircuitJS postMessage bridge |
| `src/styles/tokens.css`, `src/styles/base.css`, `src/tokens.ts`, `src/app.css`, `src/pages.css`, `src/pages.ts` | Blueprint design tokens, shared typography/grid styles, static-page bundle entry |
| `src/gallery/` | Built-in starter and harder example schematics |
