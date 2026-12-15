import { describe, it, expect } from 'vitest'
import { renderToString } from 'react-dom/server'
import { MemoryRouter } from 'react-router-dom'
import '../i18n'
import { AppRoutes } from '../App.jsx'

const at = (path) => renderToString(<MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter>)
const SHELL = 'fixed inset-x-0 top-0' // class of the chat shell (MainLayout)

describe('route table', () => {
  it('serves the chat inside the app shell at /chat', () => {
    expect(at('/chat')).toContain(SHELL)
  })

  it('does not use the app shell at the welcome route', () => {
    // "/" is lazy: the first render is the Suspense fallback, which has no shell.
    expect(at('/')).not.toContain(SHELL)
  })

  it('sends protected pages to the chat when signed out, and unknown paths to /', () => {
    expect(at('/profiles')).toContain(SHELL)
    expect(at('/nope')).not.toContain(SHELL)
  })
})
