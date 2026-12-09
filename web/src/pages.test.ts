/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

const SITE_ORIGIN = 'https://circuit-sketcher.duckdns.org'
const PUBLIC_PAGES = [
  ['index.html', `${SITE_ORIGIN}/`],
  ['about.html', `${SITE_ORIGIN}/about`],
  ['contact.html', `${SITE_ORIGIN}/contact`],
  ['privacy.html', `${SITE_ORIGIN}/privacy`],
  ['terms.html', `${SITE_ORIGIN}/terms`],
  ['cookies.html', `${SITE_ORIGIN}/cookies`],
] as const
const ERROR_PAGES = ['404.html', '500.html', 'maintenance.html'] as const

function readWebFile(relPath: string): string {
  return readFileSync(new URL(`../${relPath}`, import.meta.url), 'utf-8')
}

function extractTitle(html: string): string {
  return /<title>([^<]+)<\/title>/.exec(html)?.[1].trim() ?? ''
}

function extractMeta(html: string, attr: 'name' | 'property', key: string): string {
  const re = new RegExp(`<meta\\b[^>]*\\b${attr}="${key}"[^>]*>`, 'i')
  const tag = re.exec(html)?.[0] ?? ''
  return /\bcontent="([^"]*)"/i.exec(tag)?.[1] ?? ''
}

function extractLink(html: string, rel: string): string {
  const re = new RegExp(`<link\\b[^>]*\\brel="${rel}"[^>]*>`, 'i')
  const tag = re.exec(html)?.[0] ?? ''
  return /\bhref="([^"]*)"/i.exec(tag)?.[1] ?? ''
}

describe('static and entry html pages', () => {
  it('enforces CSP safety and house typography rules across all 9 html files', () => {
    const allFiles = [...PUBLIC_PAGES.map(([f]) => f), ...ERROR_PAGES]
    for (const file of allFiles) {
      const html = readWebFile(file)
      expect(html).not.toMatch(/[\u2014\u2013]/)
      expect(html).not.toMatch(/\sstyle\s*=/i)
      const scripts = [...html.matchAll(/<script\b([^>]*)>/gi)]
      for (const [, attrs] of scripts) {
        expect(attrs).toMatch(/\bsrc=/i)
      }
    }
  })

  it('gives all 6 public pages unique titles, descriptions, canonicals, og/twitter tags and icons', () => {
    const titles = new Set<string>()
    const descriptions = new Set<string>()
    for (const [file, canonical] of PUBLIC_PAGES) {
      const html = readWebFile(file)
      const title = extractTitle(html)
      const description = extractMeta(html, 'name', 'description')
      expect(title.length).toBeGreaterThan(0)
      expect(description.length).toBeGreaterThan(0)
      titles.add(title)
      descriptions.add(description)

      expect(extractLink(html, 'canonical')).toBe(canonical)
      expect(extractMeta(html, 'property', 'og:title')).toBe(title)
      expect(extractMeta(html, 'property', 'og:description')).toBe(description)
      expect(extractMeta(html, 'property', 'og:type')).toBe('website')
      expect(extractMeta(html, 'property', 'og:url')).toBe(canonical)
      expect(extractMeta(html, 'property', 'og:image')).toBe(`${SITE_ORIGIN}/og-image.png`)
      expect(extractMeta(html, 'property', 'og:site_name')).toBe('Circuit Sketcher')

      expect(extractMeta(html, 'name', 'twitter:card')).toBe('summary_large_image')
      expect(extractMeta(html, 'name', 'twitter:title')).toBe(title)
      expect(extractMeta(html, 'name', 'twitter:description')).toBe(description)
      expect(extractMeta(html, 'name', 'twitter:image')).toBe(`${SITE_ORIGIN}/og-image.png`)

      expect(html).toContain('/favicon.svg')
      expect(html).toContain('/favicon.ico')
      expect(html).toContain('/apple-touch-icon.png')
    }
    expect(titles.size).toBe(PUBLIC_PAGES.length)
    expect(descriptions.size).toBe(PUBLIC_PAGES.length)
  })

  it('marks error and maintenance pages noindex with unique titles', () => {
    const titles = new Set<string>()
    for (const file of ERROR_PAGES) {
      const html = readWebFile(file)
      const title = extractTitle(html)
      expect(title.length).toBeGreaterThan(0)
      titles.add(title)
      expect(extractMeta(html, 'name', 'robots')).toContain('noindex')
      expect(html).toContain('/favicon.svg')
    }
    expect(titles.size).toBe(ERROR_PAGES.length)
  })

  it('includes required legal, contact, attribution, error copy, robots and storage details', () => {
    const index = readWebFile('index.html')
    expect(extractTitle(index)).toBe('Circuit Sketcher - Interactive Circuit Lab')

    const about = readWebFile('about.html')
    expect(about).toContain('Paul Falstad')
    expect(about).toContain('%CJS_REPO%')
    expect(about).toContain('%CJS_COMMIT_SHORT%')
    expect(about).toContain('/circuitjs/COPYING.txt')
    expect(about).toContain('IBM Plex Sans')
    expect(about).toContain('Chakra Petch')
    expect(about).toContain('Gemini')
    expect(about).toContain('/privacy')

    const contact = readWebFile('contact.html')
    expect(contact).toContain('mailto:ahmedashraaff113@gmail.com')
    expect(contact).toContain('%GITHUB_ISSUES_URL%')

    const cookies = readWebFile('cookies.html')
    for (const key of ['cs_oauth', 'cs_session', 'cs_pending_circuit', 'cs_cookie_notice_dismissed']) {
      expect(cookies).toContain(key)
    }
    expect(cookies).toContain('/api/auth')
    expect(cookies).toContain('10 min')
    expect(cookies).toContain('14 days')

    const privacy = readWebFile('privacy.html')
    expect(privacy).toContain('Gemini')
    expect(privacy).toContain('14 days')
    expect(privacy).toContain('Not collected: email, analytics, or tracking')
    expect(privacy).not.toContain('thumbs-up')

    const terms = readWebFile('terms.html')
    expect(terms).toContain('MIT')
    expect(terms).toContain('GPL')

    const page500 = readWebFile('500.html')
    expect(page500).toContain('<h1>Something went wrong</h1>')
    expect(page500).toMatch(/<button[^>]*data-reload[^>]*>Try again<\/button>/)
    expect(page500).toContain('/contact')

    const maint = readWebFile('maintenance.html')
    expect(maint).toContain('<h1>Temporarily unavailable</h1>')
    expect(maint).toMatch(/<button[^>]*data-reload[^>]*>Try again<\/button>/)
    expect(maint).toContain('/contact')

    const robots = readWebFile('public/robots.txt')
    expect(robots).toContain('Disallow: /api/')
    expect(robots).toContain('Sitemap: https://circuit-sketcher.duckdns.org/sitemap.xml')
  })

  it('lists the exact 6 public urls in sitemap.xml', () => {
    const sitemap = readWebFile('public/sitemap.xml')
    const locs = [...sitemap.matchAll(/<loc>([^<]+)<\/loc>/g)].map((m) => m[1].trim())
    expect(locs).toEqual(PUBLIC_PAGES.map(([, url]) => url))
  })
})
