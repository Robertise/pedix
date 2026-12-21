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

describe('WelcomePage MCP section', () => {
  beforeEach(() => setLang('en'))

  it('shows how to connect the MCP server, with the exact commands and all five tools', () => {
    const html = render()
    expect(html).toContain('id="mcp"')
    expect(html).toContain('claude_desktop_config.json')
    expect(html).toContain('mcp_server')
    expect(html).toContain('pip install -r mcp_server/requirements.txt')
    for (const tool of ['triage_assess', 'search_concepts', 'explain_concept', 'medicine_cautions', 'ontology_info']) {
      expect(html).toContain(tool)
    }
    expect(html).toContain('href="#mcp"')
  })

  it('is translated', () => {
    setLang('vi')
    const html = render()
    expect(html).toContain(i18n.t('welcome.mcp.title', { lng: 'vi' }))
  })

  it('the tools listed on the page are the tools the server really has', async () => {
    const { MCP_TOOLS } = await import('../../components/Welcome/mcpConfig.js')
    const { readFileSync } = await import('node:fs')
    const { resolve } = await import('node:path')
    const server = readFileSync(resolve(globalThis.process.cwd(), '../mcp_server/server.py'), 'utf8')
    const defined = [...server.matchAll(/^ {4}def (\w+)\(/gm)].map((m) => m[1]).filter((n) => n !== 'main')
    expect([...MCP_TOOLS].sort()).toEqual(defined.sort())
  })
})
