import { describe, it, expect, beforeEach } from 'vitest'
import { renderToString } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import i18n, { setLang } from '../../i18n'
import OntologyPage from '../OntologyPage.jsx'
import en from '../../i18n/locales/en.json'
import vi from '../../i18n/locales/vi.json'
import { readFileSync } from 'node:fs'

const render = () => renderToString(<MemoryRouter initialEntries={['/ontology']}><OntologyPage /></MemoryRouter>)

describe('OntologyPage', () => {
  beforeEach(() => setLang('en'))

  it('renders a header with a way back to the chat and the loading state', () => {
    const html = render()
    expect(html).toContain('href="/chat"')
    expect(html).toContain(i18n.t('ontology.loading', { lng: 'en' }))
  })

  it('speaks Vietnamese', () => {
    setLang('vi')
    expect(render()).toContain(i18n.t('ontology.loading', { lng: 'vi' }))
  })
})

describe('ontology translations', () => {
  const data = JSON.parse(readFileSync('public/ontology/pedonto.graph.json', 'utf-8'))
  it('cover every relation and node type in the data, in both languages', () => {
    const rels = new Set(data.links.map((l) => l.rel))
    const types = new Set(data.nodes.map((n) => n.type).filter((t) => t !== 'ColorMapping'))
    for (const dict of [en, vi]) {
      for (const r of rels) expect(dict.ontology.rel[r], r).toBeTruthy()
      for (const t of types) expect(dict.ontology.type[t], t).toBeTruthy()
    }
  })
  it('have the same keys in English and Vietnamese', () => {
    const keys = (o, p = '') => Object.entries(o).flatMap(([k, v]) => (v && typeof v === 'object' ? keys(v, `${p}${k}.`) : [`${p}${k}`]))
    expect(keys(vi.ontology).sort()).toEqual(keys(en.ontology).sort())
    expect(keys(vi.welcome.ontology).sort()).toEqual(keys(en.welcome.ontology).sort())
  })
})
