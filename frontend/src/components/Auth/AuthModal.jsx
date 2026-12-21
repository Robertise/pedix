import { useState, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { useAuthStore } from '../../store/authStore'
import { useAppStore } from '../../store/appStore'
import { ALERT, BTN_ICON, BTN_PRIMARY, DIALOG, FIELD, FIELD_INPUT, FIELD_LABEL, LINK_BTN, OVERLAY } from '../ui/classes'

// ── Password policy (must match Cognito User Pool settings) ──────────────────
const PASSWORD_RULES = [
  // Labels live in the i18n catalog as auth.rule_<id>
  { id: 'length',    test: (p) => p.length >= 8 },
  { id: 'uppercase', test: (p) => /[A-Z]/.test(p) },
  { id: 'lowercase', test: (p) => /[a-z]/.test(p) },
  { id: 'number',    test: (p) => /[0-9]/.test(p) },
  { id: 'special',   test: (p) => /[^A-Za-z0-9]/.test(p) },
]

const maskEmail = (email) => {
  const [user, domain] = email.split('@')
  if (!domain) return email
  const visible = user.slice(0, 2)
  return `${visible}${'*'.repeat(Math.max(1, user.length - 2))}@${domain}`
}

// ── Sub-components ────────────────────────────────────────────────────────────

function PasswordChecklist({ password, show }) {
  const { t } = useTranslation()
  if (!show) return null
  return (
    <ul className="mt-1 flex flex-col gap-1">
      {PASSWORD_RULES.map((rule) => {
        const pass = rule.test(password)
        return (
          <li key={rule.id} className={`flex items-center gap-1.5 text-label-sm font-normal transition-colors ${pass ? 'text-self-care' : 'text-on-surface-variant'}`}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
              {pass ? 'check_circle' : 'radio_button_unchecked'}
            </span>
            {t(`auth.rule_${rule.id}`)}
          </li>
        )
      })}
    </ul>
  )
}

function ErrorBanner({ message, onVerify }) {
  const { t } = useTranslation()
  if (!message) return null
  return (
    <div role="alert" className={`${ALERT} flex flex-col gap-1`}>
      <span>{message}</span>
      {onVerify && (
        <button
          type="button"
          onClick={onVerify}
          className={`${LINK_BTN} self-center`}
        >
          {t('auth.enterCode')}
        </button>
      )}
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export default function AuthModal() {
  const { t } = useTranslation()
  const { showAuthModal, setShowAuthModal } = useAppStore()
  const { login, register, verify, resendCode, isLoading, error, clearError } = useAuthStore()

  // mode: 'login' | 'register' | 'verify'
  const [mode, setMode] = useState('login')
  const [email, setEmail]       = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode]         = useState('')

  // Track whether password field has been touched (to show checklist)
  const [passwordTouched, setPasswordTouched] = useState(false)
  // Show/hide password visibility per form
  const [showLoginPw, setShowLoginPw]     = useState(false)
  const [showRegisterPw, setShowRegisterPw] = useState(false)
  // Tracks the login error code so we can show contextual actions
  const [loginErrorCode, setLoginErrorCode] = useState(null)

  // Resend cooldown: countdown in seconds (0 = button active)
  const [resendCooldown, setResendCooldown] = useState(0)
  const cooldownRef = useRef(null)

  // Success banner in 'verify' → 'login' transition
  const [verifySuccess, setVerifySuccess] = useState(false)

  if (!showAuthModal) return null

  // ── Derived state ──────────────────────────────────────────────────────────

  const passwordValid = PASSWORD_RULES.every((r) => r.test(password))

  const canSubmitRegister = email.trim() !== '' && passwordValid
  const canSubmitLogin    = email.trim() !== '' && password.trim() !== ''
  const canSubmitVerify   = code.trim().length === 6

  // ── Handlers ───────────────────────────────────────────────────────────────

  const resetModal = () => {
    setMode('login')
    setEmail('')
    setPassword('')
    setCode('')
    setPasswordTouched(false)
    setLoginErrorCode(null)
    setVerifySuccess(false)
    setResendCooldown(0)
    clearError()
    if (cooldownRef.current) clearInterval(cooldownRef.current)
  }

  const handleClose = () => {
    setShowAuthModal(false)
    resetModal()
  }

  const startResendCooldown = () => {
    setResendCooldown(60)
    cooldownRef.current = setInterval(() => {
      setResendCooldown((prev) => {
        if (prev <= 1) {
          clearInterval(cooldownRef.current)
          return 0
        }
        return prev - 1
      })
    }, 1000)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    clearError()
    setLoginErrorCode(null)

    if (mode === 'login') {
      const res = await login(email, password)
      if (res.success) {
        handleClose()
      } else {
        setLoginErrorCode(res.errorCode || null)
      }

    } else if (mode === 'register') {
      // Client-side guard (button should already be disabled, but double-check)
      if (!passwordValid) return
      const res = await register(email, password)
      if (res.success) {
        // Move to verification step, start resend cooldown
        setMode('verify')
        setPassword('')
        startResendCooldown()
      }

    } else if (mode === 'verify') {
      const res = await verify(email, code)
      if (res.success) {
        setVerifySuccess(true)
        setCode('')
        setTimeout(() => {
          setMode('login')
          setVerifySuccess(false)
          clearError()
        }, 1800)
      }
    }
  }

  const handleResend = async () => {
    if (resendCooldown > 0 || isLoading) return
    clearError()
    const res = await resendCode(email)
    if (res.success) {
      startResendCooldown()
    }
  }

  const goToVerify = () => {
    setMode('verify')
    setPassword('')
    clearError()
    setLoginErrorCode(null)
  }

  // ── Titles & subtitles per mode ────────────────────────────────────────────

  const titles = {
    login:    t('auth.title.login'),
    register: t('auth.title.register'),
    verify:   verifySuccess ? t('auth.title.verified') : t('auth.title.verify'),
  }

  const subtitles = {
    login:    t('auth.sub.login'),
    register: t('auth.sub.register'),
    verify:   verifySuccess
      ? t('auth.sub.verified')
      : t('auth.sub.codeSent', { email: maskEmail(email) }),
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className={OVERLAY}>
      <div role="dialog" aria-modal="true" aria-labelledby="auth-title" className={`${DIALOG} max-w-md`}>

        {/* Close button */}
        <button
          type="button"
          onClick={handleClose}
          aria-label={t('auth.close')}
          className={`${BTN_ICON} absolute right-3 top-3`}
        >
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
        </button>

        <div className="flex flex-col gap-4 overflow-y-auto p-5 sm:p-8">

          {/* Header */}
          <div className="text-center">
            <h2 id="auth-title" className="mb-1 text-headline-sm text-on-surface">
              {titles[mode]}
            </h2>
            <p className="text-body-sm text-on-surface-variant">
              {subtitles[mode]}
            </p>
          </div>

          {/* Error banner */}
          <ErrorBanner
            message={error}
            onVerify={loginErrorCode === 'EMAIL_NOT_CONFIRMED' ? goToVerify : null}
          />

          {/* ── LOGIN form ───────────────────────────────────────────────── */}
          {mode === 'login' && (
            <form onSubmit={handleSubmit} className="flex flex-col gap-sm" noValidate>
              <div className={FIELD}>
                <label className={FIELD_LABEL}>{t('auth.email')}</label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="email"
                  className={FIELD_INPUT}
                  required
                />
              </div>

              <div className={`${FIELD} relative`}>
                <label className={FIELD_LABEL}>{t('auth.password')}</label>
                <div className="flex items-center">
                  <input
                    type={showLoginPw ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                    className={`${FIELD_INPUT} pr-8`}
                    required
                  />
                  <button
                    type="button"
                    onClick={() => setShowLoginPw((v) => !v)}
                    className="absolute right-2.5 top-1/2 flex -translate-y-1/2 items-center justify-center rounded p-1 text-on-surface-variant transition-colors hover:text-on-surface focus-visible:outline-2 focus-visible:outline-primary"
                    aria-label={showLoginPw ? t('auth.hidePw') : t('auth.showPw')}
                  >
                    <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                      {showLoginPw ? 'visibility_off' : 'visibility'}
                    </span>
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={isLoading || !canSubmitLogin}
                className={`${BTN_PRIMARY} mt-1 w-full`}
              >
                {isLoading ? t('auth.signingIn') : t('auth.signIn')}
              </button>
            </form>
          )}

          {/* ── REGISTER form ─────────────────────────────────────────────── */}
          {mode === 'register' && (
            <form onSubmit={handleSubmit} className="flex flex-col gap-sm" noValidate>
              <div className={FIELD}>
                <label className={FIELD_LABEL}>{t('auth.email')}</label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  autoComplete="email"
                  className={FIELD_INPUT}
                  required
                />
              </div>

              <div className={`${FIELD} relative ${passwordTouched && passwordValid ? 'border-self-care' : ''}`}>
                <label className={FIELD_LABEL}>{t('auth.password')}</label>
                <div className="flex items-center">
                  <input
                    type={showRegisterPw ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onFocus={() => setPasswordTouched(true)}
                    autoComplete="new-password"
                    className={`${FIELD_INPUT} pr-8`}
                  />
                  <button
                    type="button"
                    onClick={() => setShowRegisterPw((v) => !v)}
                    className="absolute right-2.5 top-1/2 flex -translate-y-1/2 items-center justify-center rounded p-1 text-on-surface-variant transition-colors hover:text-on-surface focus-visible:outline-2 focus-visible:outline-primary"
                    aria-label={showRegisterPw ? t('auth.hidePw') : t('auth.showPw')}
                  >
                    <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                      {showRegisterPw ? 'visibility_off' : 'visibility'}
                    </span>
                  </button>
                </div>
              </div>
              <PasswordChecklist password={password} show={passwordTouched} />

              <button
                type="submit"
                disabled={isLoading || !canSubmitRegister}
                className={`${BTN_PRIMARY} mt-1 w-full`}
              >
                {isLoading ? t('auth.creating') : t('auth.createAccount')}
              </button>
            </form>
          )}

          {/* ── VERIFY form ───────────────────────────────────────────────── */}
          {mode === 'verify' && !verifySuccess && (
            <form onSubmit={handleSubmit} className="flex flex-col gap-sm" noValidate>
              <div className="flex flex-col gap-xs">
                <div className={FIELD}>
                  <label className={`${FIELD_LABEL} text-center`}>
                    {t('auth.code')}
                  </label>
                  <input
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                    placeholder="123456"
                    autoComplete="one-time-code"
                    className={`${FIELD_INPUT} text-center text-headline-sm`}
                  />
                </div>
                <p className="mt-1 text-center text-label-sm font-normal text-on-surface-variant">
                  {t('auth.spam')}
                </p>
              </div>

              <button
                type="submit"
                disabled={isLoading || !canSubmitVerify}
                className={`${BTN_PRIMARY} mt-1 w-full`}
              >
                {isLoading ? t('auth.verifying') : t('auth.verifyEmail')}
              </button>

              {/* Resend code */}
              <div className="text-center">
                <button
                  type="button"
                  onClick={handleResend}
                  disabled={resendCooldown > 0 || isLoading}
                  className={LINK_BTN}
                >
                  {resendCooldown > 0 ? t('auth.resendIn', { seconds: resendCooldown }) : t('auth.resend')}
                </button>
              </div>
            </form>
          )}

          {/* Success state inside verify */}
          {mode === 'verify' && verifySuccess && (
            <div className="flex flex-col items-center gap-sm py-sm">
              <span className="material-symbols-outlined text-[44px] text-self-care" aria-hidden="true">check_circle</span>
              <p className="text-center text-body-md text-on-surface">
                {t('auth.redirecting')}
              </p>
            </div>
          )}

          {/* ── Bottom link — toggle between login / register ─────────────── */}
          {mode !== 'verify' && (
            <p className="text-center text-body-sm text-on-surface-variant">
              {mode === 'login' ? t('auth.noAccount') : t('auth.haveAccount')}
              <button
                type="button"
                onClick={() => {
                  setMode(mode === 'login' ? 'register' : 'login')
                  setPassword('')
                  setPasswordTouched(false)
                  clearError()
                  setLoginErrorCode(null)
                }}
                className={`${LINK_BTN} ml-1`}
              >
                {mode === 'login' ? t('auth.signUp') : t('auth.logIn')}
              </button>
            </p>
          )}

          {/* Back link inside verify */}
          {mode === 'verify' && !verifySuccess && (
            <p className="text-center text-body-sm text-on-surface-variant">
              {t('auth.wrongEmail')}{' '}
              <button
                type="button"
                onClick={() => { setMode('register'); clearError() }}
                className={`${LINK_BTN} ml-1`}
              >
                {t('auth.goBack')}
              </button>
            </p>
          )}

        </div>
      </div>
    </div>
  )
}
