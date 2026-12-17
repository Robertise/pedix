import { describe, it, expect, beforeEach } from 'vitest'
import { renderToString } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import i18n, { setLang } from '../../i18n'
import WelcomePage from '../WelcomePage.jsx'

const render = () => renderToString(<MemoryRouter initialEntries={['/']}><WelcomePage /></MemoryRouter>)

describe('WelcomePage', () => {
  beforeEach(() => setLang('en'))

  it('links every call to action to the chat at /chat', () => {
    const html = render()
    const chatLinks = html.match(/href="\/chat"/g) || []
    expect(chatLinks.length).toBeGreaterThanOrEqual(3) // nav button, hero CTA, closing CTA
  })

  it('shows the hero title in English and in Vietnamese', () => {
    expect(render()).toContain(i18n.t('welcome.hero.title', { lng: 'en' }))
    setLang('vi')
    const html = render()
    expect(html).toContain(i18n.t('welcome.hero.title', { lng: 'vi' }))
    expect(html).not.toContain(i18n.t('welcome.hero.title', { lng: 'en' }))
  })

  it('offers a visible way to the ontology explorer (nav link, section button, preview)', () => {
    const html = render()
    expect((html.match(/href="\/ontology"/g) || []).length).toBeGreaterThanOrEqual(3)
    expect(html).toContain('Explore the knowledge graph')
  })

  it('labels the sample answer as an example, never as a live result', () => {
    expect(render()).toContain('>Example<')
  })

  it('always shows the medical disclaimer', () => {
    expect(render()).toContain('Pedix is an informational tool, not medical advice or a diagnosis.')
  })
})
