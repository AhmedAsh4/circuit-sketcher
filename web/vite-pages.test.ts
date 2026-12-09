/// <reference types="node" />
import { describe, expect, it } from 'vitest'
import { PAGES, injectPageVars, prepareDev404Html, resolveCleanUrl } from './vite-pages'

describe('PAGES', () => {
  it('registers all nine html entry points', () => {
    expect(Object.keys(PAGES).sort()).toEqual([
      '404',
      '500',
      'about',
      'contact',
      'cookies',
      'index',
      'maintenance',
      'privacy',
      'terms',
    ])
    for (const [slug, file] of Object.entries(PAGES)) {
      expect(file).toMatch(new RegExp(`${slug}\\.html$`))
    }
  })
})

describe('resolveCleanUrl', () => {
  it('maps clean routes to their html files', () => {
    expect(resolveCleanUrl('/')).toBe('/index.html')
    expect(resolveCleanUrl('/about')).toBe('/about.html')
    expect(resolveCleanUrl('/contact')).toBe('/contact.html')
    expect(resolveCleanUrl('/privacy')).toBe('/privacy.html')
    expect(resolveCleanUrl('/terms')).toBe('/terms.html')
    expect(resolveCleanUrl('/cookies')).toBe('/cookies.html')
    expect(resolveCleanUrl('/404')).toBe('/404.html')
    expect(resolveCleanUrl('/500')).toBe('/500.html')
    expect(resolveCleanUrl('/maintenance')).toBe('/maintenance.html')
  })

  it('preserves query strings and rejects trailing slashes, api paths, extensions and unknown paths', () => {
    expect(resolveCleanUrl('/about?from=bench')).toBe('/about.html?from=bench')
    expect(resolveCleanUrl('/about/')).toBeNull()
    expect(resolveCleanUrl('/api/x')).toBeNull()
    expect(resolveCleanUrl('/x.css')).toBeNull()
    expect(resolveCleanUrl('/nope')).toBeNull()
  })
})

describe('injectPageVars', () => {
  const vars = {
    cjsRepo: 'https://github.com/pfalstad/circuitjs1',
    cjsCommit: '602b43ac2c3b17ca7afcd6a2649ead84bec6054f',
  }

  it('substitutes CircuitJS placeholders and removes the issues block when URL is unset', () => {
    const html = '<a href="%CJS_REPO%/tree/%CJS_COMMIT%">%CJS_COMMIT_SHORT%</a><!-- issues --><a href="%GITHUB_ISSUES_URL%">Issues</a><!-- /issues -->'
    const out = injectPageVars(html, { ...vars, issuesUrl: '' })
    expect(out).toBe(
      '<a href="https://github.com/pfalstad/circuitjs1/tree/602b43ac2c3b17ca7afcd6a2649ead84bec6054f">602b43a</a>',
    )
  })

  it('fills the issues block and strips comment markers when URL is set', () => {
    const html = '<p>Email</p><!-- issues --><a href="%GITHUB_ISSUES_URL%">GitHub issues</a><!-- /issues -->'
    const out = injectPageVars(html, { ...vars, issuesUrl: 'https://github.com/org/repo/issues' })
    expect(out).toBe('<p>Email</p><a href="https://github.com/org/repo/issues">GitHub issues</a>')
  })
})

describe('prepareDev404Html', () => {
  it('rewrites relative stylesheet href="src/pages.css" to root-relative for nested dev 404 paths', () => {
    const raw = '<link rel="stylesheet" href="src/pages.css" />'
    expect(prepareDev404Html(raw)).toBe('<link rel="stylesheet" href="/src/pages.css" />')
  })
})
