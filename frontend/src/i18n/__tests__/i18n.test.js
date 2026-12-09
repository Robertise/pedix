import { describe, it, expect, beforeEach } from 'vitest'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import en from '../locales/en.json'
import vi from '../locales/vi.json'
import i18n, { setLang, currentLang, detectInitialLang } from '../index.js'
import { ageDaysToDisplay } from '../../utils/ageUtils.js'

// Flatten {a:{b:"x"}} -> {"a.b":"x"}
function flatten(obj, prefix = '') {
  return Object.entries(obj).reduce((acc, [k, v]) => {
    const key = prefix ? `${prefix}.${k}` : k
    return typeof v === 'object' ? { ...acc, ...flatten(v, key) } : { ...acc, [key]: v }
  }, {})
}
// Plural suffixes differ per language (en: _one/_other, vi: _other), so compare base keys.
const base = (k) => k.replace(/_(zero|one|two|few|many|other)$/, '')
const baseKeys = (o) => new Set(Object.keys(flatten(o)).map(base))

describe('catalog parity', () => {
  it('en and vi define the same keys', () => {
    expect([...baseKeys(vi)].sort()).toEqual([...baseKeys(en)].sort())
  })
  it('placeholders match between languages', () => {
    const fe = flatten(en), fv = flatten(vi)
    const ph = (s) => (s.match(/{{\s*\w+\s*}}/g) || []).sort().join(',')
    for (const k of Object.keys(fv)) {
      const enKey = fe[k] !== undefined ? k : Object.keys(fe).find((x) => base(x) === base(k))
      // Vietnamese may drop a placeholder only for the word-form helpers of yearsMonths
      if (k === 'age.yearsMonths') continue
      expect(ph(fv[k]), k).toBe(ph(fe[enKey]))
    }
  })
  it('no empty vi values except intentionally empty descriptions', () => {
    for (const [k, v] of Object.entries(flatten(vi))) {
      if (k.endsWith('stage5.description')) continue
      expect(v.trim().length, k).toBeGreaterThan(0)
    }
  })
})

describe('every t() key used in src exists', () => {
  it('finds all static keys in the catalog', () => {
    const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
    const files = []
    const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => {
      const p = path.join(d, e.name)
      if (e.isDirectory()) { if (e.name !== '__tests__') walk(p) }
      else if (/\.(jsx?|js)$/.test(e.name)) files.push(p)
    })
    walk(root)
    const all = baseKeys(en)
    const missing = []
    for (const f of files) {
      const src = fs.readFileSync(f, 'utf8')
      for (const m of src.matchAll(/\bt\(\s*'([a-zA-Z0-9_.]+)'/g)) {
        if (!all.has(m[1])) missing.push(`${path.basename(f)}: ${m[1]}`)
      }
    }
    expect(missing).toEqual([])
  })
})

describe('language switching', () => {
  beforeEach(() => localStorage.clear())

  it('detects Vietnamese browsers and falls back to English', () => {
    Object.defineProperty(navigator, 'language', { value: 'vi-VN', configurable: true })
    expect(detectInitialLang()).toBe('vi')
    Object.defineProperty(navigator, 'language', { value: 'fr-FR', configurable: true })
    expect(detectInitialLang()).toBe('en')
  })
  it('a saved choice wins over the browser language', () => {
    Object.defineProperty(navigator, 'language', { value: 'vi-VN', configurable: true })
    localStorage.setItem('pedix-lang', 'en')
    expect(detectInitialLang()).toBe('en')
  })
  it('setLang changes language, <html lang> and storage', async () => {
    await i18n.changeLanguage('en')
    setLang('vi')
    expect(currentLang()).toBe('vi')
    expect(document.documentElement.lang).toBe('vi')
    expect(localStorage.getItem('pedix-lang')).toBe('vi')
    expect(i18n.t('urgency.emergency')).toBe('KHẨN CẤP')
    setLang('xx') // unsupported -> ignored
    expect(currentLang()).toBe('vi')
  })
})

describe('age display', () => {
  it('English', async () => {
    await i18n.changeLanguage('en')
    expect(ageDaysToDisplay(1)).toBe('1 day old')
    expect(ageDaysToDisplay(14)).toBe('14 days old')
    expect(ageDaysToDisplay(95)).toBe('3 months old')
    expect(ageDaysToDisplay(365 + 40)).toBe('1 year 1 month old')
    expect(ageDaysToDisplay(365 * 2)).toBe('2 years old')
    expect(ageDaysToDisplay(null)).toBe('Unknown age')
  })
  it('Vietnamese', async () => {
    await i18n.changeLanguage('vi')
    expect(ageDaysToDisplay(1)).toBe('1 ngày tuổi')
    expect(ageDaysToDisplay(95)).toBe('3 tháng tuổi')
    expect(ageDaysToDisplay(365 + 40)).toBe('1 tuổi 1 tháng')
    expect(ageDaysToDisplay(365 * 2)).toBe('2 tuổi')
    expect(ageDaysToDisplay(undefined)).toBe('Chưa rõ tuổi')
  })
})

describe('MedDRA reaction labels', () => {
  it('translates known terms in vi, any case, and keeps English otherwise', async () => {
    const { reactionLabel } = await import('../meddra.js')
    expect(reactionLabel('PYREXIA', 'vi')).toBe('Sốt')
    expect(reactionLabel('Drug Administration Error', 'vi')).toBe('Sai sót khi dùng thuốc')
    expect(reactionLabel('SOME RARE TERM', 'vi')).toBe('SOME RARE TERM')
    expect(reactionLabel('PYREXIA', 'en')).toBe('PYREXIA')
  })
})
