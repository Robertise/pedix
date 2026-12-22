import { useState, useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { profileApi } from '../../api/client'
import { useAuthStore } from '../../store/authStore'
import { useAppStore, GUEST_PROFILE_ID } from '../../store/appStore'
import { useChatStore } from '../../store/chatStore'
import { ConfirmDialog } from '../ui/Dialog'
import { ageDaysFromDob, ageDaysToDisplay } from '../../utils/ageUtils'

export default function ProfileSelector() {
  const { t } = useTranslation()
  const { user } = useAuthStore()
  const { setShowAuthModal, setShowProfileModal, selectedProfileId, setSelectedProfileId, triggerChatReset } = useAppStore()
  const isChatActive = useChatStore((s) => s.messages.length > 0)
  const [profiles, setProfiles] = useState([])
  const [isOpen, setIsOpen] = useState(false)
  const [pendingId, setPendingId] = useState(null)   // the profile to switch to once the parent agrees to lose the chat
  const dropdownRef = useRef(null)
  const navigate = useNavigate()

  useEffect(() => {
    async function loadProfiles() {
      if (!user) {
        setProfiles([])
        if (selectedProfileId !== null) {
          setSelectedProfileId(null)
          triggerChatReset()
        }
        return
      }
      try {
        const res = await profileApi.list()
        setProfiles(res.data)

        // Only auto-select if:
        //  1. There are profiles available
        //  2. The user has NOT already made an explicit selection
        //     (null = uninitialised; "guest" or a UUID = explicit choice)
        const isUninitialised = selectedProfileId === null
        if (res.data.length > 0 && isUninitialised) {
          setSelectedProfileId(res.data[0].profile_id)
        }
      } catch (err) {
        console.error('Failed to load profiles', err)
      }
    }
    loadProfiles()

    window.addEventListener('profilesUpdated', loadProfiles)
    return () => window.removeEventListener('profilesUpdated', loadProfiles)
  // selectedProfileId intentionally excluded — we read it once at startup via
  // the closure capture and must not re-trigger when the user changes selection.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user])

  useEffect(() => {
    function handleClickOutside(event) {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target)) {
        setIsOpen(false)
      }
    }
    function handleEscape(event) {
      if (event.key === 'Escape') setIsOpen(false)
    }
    document.addEventListener('mousedown', handleClickOutside)
    document.addEventListener('keydown', handleEscape)
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleEscape)
    }
  }, [])

  const handleSelect = (id) => {
    // Use the sentinel so we can distinguish "guest chosen" from "uninitialised"
    const targetId = id === null ? GUEST_PROFILE_ID : id

    // Treat null (uninitialised) and GUEST_PROFILE_ID ("guest") as equivalent when checking if target changed
    const currentNormalized = (!selectedProfileId || selectedProfileId === GUEST_PROFILE_ID) ? GUEST_PROFILE_ID : selectedProfileId
    const targetNormalized = (!targetId || targetId === GUEST_PROFILE_ID) ? GUEST_PROFILE_ID : targetId

    if (targetNormalized === currentNormalized) {
      setSelectedProfileId(targetId)
      setIsOpen(false)
      return
    }

    setIsOpen(false)
    if (isChatActive) setPendingId(targetId)
    else switchTo(targetId)
  }

  const switchTo = (id) => {
    setPendingId(null)
    setSelectedProfileId(id)
    triggerChatReset()
  }

  const handleCreateNew = () => {
    setIsOpen(false)
    if (!user) {
      setShowAuthModal(true)
    } else {
      setShowProfileModal(true)
    }
  }

  const handleManage = () => {
    setIsOpen(false)
    if (!user) {
      setShowAuthModal(true)
    } else {
      navigate('/profiles')
    }
  }

  // Resolve the active profile object (null when in guest / uninitialised)
  const isGuest = !selectedProfileId || selectedProfileId === GUEST_PROFILE_ID
  const selectedProfile = isGuest ? null : profiles.find(p => p.profile_id === selectedProfileId)

  let displayText = t('profile.guest')
  if (selectedProfile) {
    const ageDays = ageDaysFromDob(selectedProfile.dob)
    const ageStr = ageDaysToDisplay(ageDays)
    displayText = `${selectedProfile.nickname}, ${ageStr}`
  } else if (user && profiles.length === 0) {
    displayText = t('profile.none')
  }

  const item = 'flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-body-sm transition-colors focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-primary'
  const avatar = (icon) => (
    <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-accent-wash">
      <span className="material-symbols-outlined text-[18px] text-primary" aria-hidden="true">{icon}</span>
    </span>
  )

  return (
    <div className="relative" ref={dropdownRef}>
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        aria-haspopup="menu"
        aria-expanded={isOpen}
        className="flex h-10 max-w-[170px] items-center gap-2 rounded-full border border-outline-variant bg-surface-container-lowest pl-1.5 pr-3 transition-colors hover:bg-surface-container-low focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary sm:max-w-xs"
      >
        {avatar('child_care')}
        <span className="min-w-0 truncate text-label-md text-on-surface">{displayText}</span>
        <span className="material-symbols-outlined shrink-0 text-[20px] text-on-surface-variant" aria-hidden="true">
          {isOpen ? 'keyboard_arrow_up' : 'keyboard_arrow_down'}
        </span>
      </button>

      {isOpen && (
        <div role="menu" className="absolute left-1/2 top-full z-50 mt-2 flex w-60 -translate-x-1/2 flex-col overflow-hidden rounded-2xl border border-outline-variant bg-surface-container-lowest shadow-soft-lg sm:w-64">
          <div className="flex max-h-60 flex-col gap-0.5 overflow-y-auto p-1.5">
            <button type="button" role="menuitem" onClick={() => handleSelect(null)} className={`${item} hover:bg-surface-container-low ${isGuest ? 'bg-accent-wash text-primary' : 'text-on-surface'}`}>
              {avatar('person')}
              <span>{t('profile.guest')}</span>
            </button>

            {profiles.map(p => {
              const ageStr = ageDaysToDisplay(ageDaysFromDob(p.dob))
              return (
                <button
                  key={p.profile_id}
                  type="button"
                  role="menuitem"
                  onClick={() => handleSelect(p.profile_id)}
                  className={`${item} ${selectedProfileId === p.profile_id ? 'bg-accent-wash text-primary' : 'text-on-surface hover:bg-surface-container-low'}`}
                >
                  {avatar('child_care')}
                  <span className="truncate">{p.nickname}, {ageStr}</span>
                </button>
              )
            })}
          </div>

          <div className="flex flex-col border-t border-outline-variant p-1.5">
            <button type="button" role="menuitem" onClick={handleManage} className={`${item} text-on-surface-variant hover:bg-surface-container hover:text-on-surface`}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">manage_accounts</span>
              {t('profile.manage')}
            </button>
            <button type="button" role="menuitem" onClick={handleCreateNew} className={`${item} text-primary hover:bg-accent-wash`}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">add</span>
              {t('profile.create')}
            </button>
          </div>
        </div>
      )}

      {pendingId && (
        <ConfirmDialog
          title={t('profile.switchTitle')}
          body={t('profile.confirmSwitch')}
          confirmLabel={t('profile.switch')}
          onConfirm={() => switchTo(pendingId)}
          onCancel={() => setPendingId(null)}
        />
      )}
    </div>
  )
}
