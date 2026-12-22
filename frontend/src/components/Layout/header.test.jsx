import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import i18n, { setLang } from '../../i18n'
import LanguageSwitcher from './LanguageSwitcher.jsx'
import Navbar from './Navbar.jsx'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
let host, root
const show = (ui) => act(() => root.render(<MemoryRouter>{ui}</MemoryRouter>))

beforeEach(() => { setLang('en'); host = document.body.appendChild(document.createElement('div')); root = createRoot(host) })
afterEach(() => { act(() => root.unmount()); host.remove() })

describe('LanguageSwitcher', () => {
  it('is one button that shows the current language and names the one it switches to', () => {
    show(<LanguageSwitcher />)
    const buttons = host.querySelectorAll('button')
    expect(buttons).toHaveLength(1)
    expect(buttons[0].textContent).toBe('EN')
    expect(buttons[0].getAttribute('aria-label')).toContain('Tiếng Việt')
    act(() => buttons[0].click())
    expect(i18n.language).toBe('vi')
    expect(host.querySelector('button').textContent).toBe('VI')
    act(() => host.querySelector('button').click())
    expect(i18n.language).toBe('en')
  })
})

describe('Navbar', () => {
  it('reaches a new chat, the graph, the welcome page and the theme from the mobile menu', () => {
    show(<Navbar />)
    act(() => host.querySelector(`[aria-label="${i18n.t('nav.openMenu')}"]`).click())
    const menu = host.querySelector(`nav[aria-label="${i18n.t('nav.openMenu')}"]`)
    expect([...menu.querySelectorAll('a')].map((a) => a.getAttribute('href'))).toEqual(['/chat', '/ontology', '/'])
    expect(menu.querySelector('button').textContent).toMatch(/mode/i)
  })
})
