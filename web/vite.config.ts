import react from '@vitejs/plugin-react'
import { readFileSync } from 'node:fs'
import { defineConfig } from 'vite'

// Line 3 of VERSION is the CircuitJS entry HTML; the build is served from public/circuitjs/.
const [repo, commit, entry] = readFileSync(new URL('../third_party/circuitjs/VERSION', import.meta.url), 'utf-8').split(/\s+/)

export default defineConfig({
  plugins: [react()],
  define: {
    __CJS_ENTRY__: JSON.stringify(entry),
    __CJS_REPO__: JSON.stringify(repo),
    __CJS_COMMIT__: JSON.stringify(commit),
  },
  // 127.0.0.1, not localhost: on Windows localhost resolves to IPv6 first (see docs/rulings.md).
  server: { host: '127.0.0.1', proxy: { '/api': 'http://127.0.0.1:8000' } },
})
