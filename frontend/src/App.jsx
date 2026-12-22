import { lazy, Suspense, useEffect } from 'react'
import { BrowserRouter, Routes, Route, Navigate, Outlet } from 'react-router-dom'
import { useAuthStore } from './store/authStore'
import { useAppStore } from './store/appStore'
import { clearOnAccountChange } from './store/chatStore'
import Navbar from './components/Layout/Navbar'
import ChatPage from './pages/ChatPage'
import ProfilesPage from './pages/ProfilesPage'
import AnalyticsPage from './pages/AnalyticsPage'
import AuthModal from './components/Auth/AuthModal'
import ProfileModal from './components/Profiles/ProfileModal'
import { useThemeStore } from './store/themeStore'

// The landing page is lazy-loaded so it adds nothing to the chat's first load.
const WelcomePage = lazy(() => import('./pages/WelcomePage'))
// The ontology explorer is lazy too: it brings its own canvas code and a 160 KB data file.
const OntologyPage = lazy(() => import('./pages/OntologyPage'))

// Protected route wrapper
function ProtectedRoute({ children }) {
  const { user } = useAuthStore()
  if (!user) return <Navigate to="/chat" replace />
  return children
}

function AdminRoute({ children }) {
  const { user, isAdmin } = useAuthStore()
  if (!user || !isAdmin()) return <Navigate to="/chat" replace />
  return children
}

/** Keeps the light/dark class on <html> in sync with the saved theme, on every page. */
function ThemeSync() {
  const { theme } = useThemeStore()
  useEffect(() => {
    const root = window.document.documentElement
    root.classList.remove('light', 'dark')
    root.classList.add(theme)
    root.dataset.theme = theme
  }, [theme])
  return null
}

/** Layout of the app pages (chat, profiles, analytics): fixed-height shell with the navbar. */
function MainLayout() {

  // Mobile Visual Viewport Handling: Dynamically adjust app height to fit above mobile virtual keyboard
  useEffect(() => {
    const updateViewportHeight = () => {
      const vvHeight = window.visualViewport ? window.visualViewport.height : window.innerHeight
      document.documentElement.style.setProperty('--vv-height', `${vvHeight}px`)
      if (window.scrollY !== 0) {
        window.scrollTo(0, 0)
      }
    }

    updateViewportHeight()

    if (window.visualViewport) {
      window.visualViewport.addEventListener('resize', updateViewportHeight)
      window.visualViewport.addEventListener('scroll', updateViewportHeight)
    }
    window.addEventListener('resize', updateViewportHeight)

    return () => {
      if (window.visualViewport) {
        window.visualViewport.removeEventListener('resize', updateViewportHeight)
        window.visualViewport.removeEventListener('scroll', updateViewportHeight)
      }
      window.removeEventListener('resize', updateViewportHeight)
    }
  }, [])

  return (
    <div 
      style={{ height: 'var(--vv-height, 100vh)', overscrollBehavior: 'none' }}
      className="fixed inset-x-0 top-0 bg-background text-on-surface font-body-md overflow-hidden flex flex-col transition-colors duration-200"
    >
      <Navbar />
      <div className="flex flex-1 overflow-hidden min-h-0 w-full">
        <Outlet />
      </div>
      <AuthModal />
      <ProfileModal />
    </div>
  )
}

/** Route table. "/" is the welcome page; the chat lives at "/chat" and stays directly reachable; "/ontology" is the knowledge graph. */
export function AppRoutes() {
  const { chatResetKey } = useAppStore()
  return (
    <Routes>
      <Route path="/" element={<Suspense fallback={<div className="fixed inset-0 bg-background" />}><WelcomePage /></Suspense>} />
      <Route path="/ontology" element={<Suspense fallback={<div className="fixed inset-0 bg-background" />}><OntologyPage /></Suspense>} />
      <Route element={<MainLayout />}>
        <Route path="/chat"      element={<ChatPage key={chatResetKey} />} />
        <Route path="/profiles"  element={
          <ProtectedRoute><ProfilesPage /></ProtectedRoute>
        } />
        <Route path="/analytics" element={
          <AdminRoute><AnalyticsPage /></AdminRoute>
        } />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  useEffect(() => clearOnAccountChange(), [])
  return (
    <BrowserRouter>
      <ThemeSync />
      <AppRoutes />
    </BrowserRouter>
  )
}
