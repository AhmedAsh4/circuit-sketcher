import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { defineConfig, loadEnv } from 'vite'
import { PAGES, pagesPlugin } from './vite-pages.ts'

// Line 3 of VERSION is the CircuitJS entry HTML; the build is served from public/circuitjs/.
const [repo, commit, entry] = readFileSync(new URL('../third_party/circuitjs/VERSION', import.meta.url), 'utf-8').split(/\s+/)

// 127.0.0.1, not localhost: on Windows localhost resolves to IPv6 first (see docs/rulings.md).
// API_TARGET lets the e2e test point the proxy at an API on a free port.
const proxy = { '/api': process.env.API_TARGET ?? 'http://127.0.0.1:8000' }

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'VITE_')
  return {
    appType: 'mpa',
    plugins: [
      react(),
      pagesPlugin({
        cjsRepo: repo,
        cjsCommit: commit,
        issuesUrl: env.VITE_GITHUB_ISSUES_URL || process.env.VITE_GITHUB_ISSUES_URL,
      }),
    ],
    define: {
      __CJS_ENTRY__: JSON.stringify(entry),
      __CJS_REPO__: JSON.stringify(repo),
      __CJS_COMMIT__: JSON.stringify(commit),
    },
    build: {
      rollupOptions: {
        input: PAGES,
      },
    },
    server: { host: '127.0.0.1', proxy },
    preview: { host: '127.0.0.1', proxy },
  }
})
