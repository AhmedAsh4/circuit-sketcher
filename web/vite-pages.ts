import { existsSync, readFileSync } from 'node:fs'
import type { IncomingMessage, ServerResponse } from 'node:http'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'vite'

const HERE = dirname(fileURLToPath(import.meta.url))

export const PAGES = {
  index: resolve(HERE, 'index.html'),
  about: resolve(HERE, 'about.html'),
  contact: resolve(HERE, 'contact.html'),
  privacy: resolve(HERE, 'privacy.html'),
  terms: resolve(HERE, 'terms.html'),
  cookies: resolve(HERE, 'cookies.html'),
  '404': resolve(HERE, '404.html'),
  '500': resolve(HERE, '500.html'),
  maintenance: resolve(HERE, 'maintenance.html'),
} as const

export type PageVars = {
  cjsRepo: string
  cjsCommit: string
  issuesUrl?: string
}

// Map extensionless clean routes like /about to /about.html; trailing slashes and unknown paths stay null (404).
export function resolveCleanUrl(url: string): string | null {
  const qIdx = url.indexOf('?')
  const pathname = qIdx >= 0 ? url.slice(0, qIdx) : url
  const search = qIdx >= 0 ? url.slice(qIdx) : ''
  if (pathname === '/') return `/index.html${search}`
  if (pathname === '/api' || pathname.startsWith('/api/')) return null
  if (pathname.endsWith('/')) return null
  const slug = pathname.slice(1)
  if (!slug || slug.includes('/') || slug.includes('.')) return null
  if (!Object.hasOwn(PAGES, slug)) return null
  return `/${slug}.html${search}`
}

function escapeHtmlAttr(value: string): string {
  return value
    .replaceAll('&', '&amp;')
    .replaceAll('"', '&quot;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
}

export function prepareDev404Html(html: string): string {
  return html.replace('href="src/pages.css"', 'href="/src/pages.css"')
}

export function injectPageVars(html: string, vars: PageVars): string {
  const issuesUrl = vars.issuesUrl?.trim() ?? ''
  const withIssues = html.replace(/<!--\s*issues\s*-->([\s\S]*?)<!--\s*\/issues\s*-->/g, (_m, inner: string) =>
    issuesUrl ? inner.replaceAll('%GITHUB_ISSUES_URL%', escapeHtmlAttr(issuesUrl)) : '',
  )
  return withIssues
    .replaceAll('%CJS_REPO%', escapeHtmlAttr(vars.cjsRepo))
    .replaceAll('%CJS_COMMIT%', escapeHtmlAttr(vars.cjsCommit))
    .replaceAll('%CJS_COMMIT_SHORT%', escapeHtmlAttr(vars.cjsCommit.slice(0, 7)))
}

function isNonApiGet(req: IncomingMessage): boolean {
  if (req.method !== 'GET' && req.method !== 'HEAD') return false
  const pathname = (req.url ?? '/').split('?', 1)[0]
  return pathname !== '/api' && !pathname.startsWith('/api/')
}

function isKnownPageHtml(req: IncomingMessage): boolean {
  const pathname = (req.url ?? '/').split('?', 1)[0]
  const m = /^\/([^/]+)\.html$/.exec(pathname)
  return Boolean(m && Object.hasOwn(PAGES, m[1]))
}

function send404Html(req: IncomingMessage, res: ServerResponse, html: string): void {
  res.statusCode = 404
  res.setHeader('Content-Type', 'text/html; charset=utf-8')
  res.end(req.method === 'HEAD' ? undefined : html)
}

export function pagesPlugin(vars: PageVars): Plugin {
  const rewriteMiddleware = (req: IncomingMessage, _res: ServerResponse, next: () => void) => {
    if (req.url) {
      const target = resolveCleanUrl(req.url)
      if (target) req.url = target
    }
    next()
  }

  return {
    name: 'circuit-sketcher-pages',
    transformIndexHtml(html) {
      return injectPageVars(html, vars)
    },
    configureServer(server) {
      server.middlewares.use(rewriteMiddleware)
      return () => {
        server.middlewares.use((req, res, next) => {
          if (!isNonApiGet(req) || isKnownPageHtml(req) || res.writableEnded) return next()
          const raw = prepareDev404Html(readFileSync(PAGES['404'], 'utf-8'))
          server.transformIndexHtml('/404.html', raw).then(
            (html) => send404Html(req, res, html),
            (err) => next(err),
          )
        })
      }
    },
    configurePreviewServer(server) {
      server.middlewares.use(rewriteMiddleware)
      const built404 = resolve(server.config.root, server.config.build.outDir, '404.html')
      return () => {
        server.middlewares.use((req, res, next) => {
          if (!isNonApiGet(req) || res.writableEnded || !existsSync(built404)) return next()
          send404Html(req, res, readFileSync(built404, 'utf-8'))
        })
      }
    },
  }
}
