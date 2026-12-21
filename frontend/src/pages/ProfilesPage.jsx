import { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { profileApi } from '../api/client'
import { ageDaysFromDob, ageDaysToDisplay, isProfileStale } from '../utils/ageUtils'
import { useAppStore } from '../store/appStore'
import { BTN_DANGER, BTN_ICON, BTN_PRIMARY, BTN_SECONDARY, CARD } from '../components/ui/classes'

export default function ProfilesPage() {
  const { t } = useTranslation()
  const [profiles, setProfiles] = useState([])
  const [loading, setLoading] = useState(true)
  const navigate = useNavigate()
  
  const { setShowProfileModal, setEditingProfile } = useAppStore()

  const loadProfiles = async () => {
    setLoading(true)
    try {
      const res = await profileApi.list()
      setProfiles(res.data)
    } catch (err) {
      console.error('Failed to load profiles', err)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadProfiles()
    
    // Listen for custom event from ProfileModal
    const handleUpdate = () => loadProfiles()
    window.addEventListener('profilesUpdated', handleUpdate)
    return () => window.removeEventListener('profilesUpdated', handleUpdate)
  }, [])

  const handleCreate = () => {
    setEditingProfile(null)
    setShowProfileModal(true)
  }

  const handleEdit = (profile) => {
    setEditingProfile(profile)
    setShowProfileModal(true)
  }

  const handleDelete = async (profileId) => {
    if (!window.confirm(t('profilesPage.confirmDelete'))) return
    try {
      await profileApi.delete(profileId)
      await loadProfiles()
      // Trigger update so ProfileSelector updates
      window.dispatchEvent(new Event('profilesUpdated'))
    } catch (err) {
      console.error('Failed to delete profile', err)
      alert(t('profilesPage.deleteFailed'))
    }
  }

  const fact = (label, value, wide = false) => (
    <div className={`flex flex-col ${wide ? 'col-span-2' : ''}`}>
      <dt className="text-label-sm font-normal text-on-surface-variant">{label}</dt>
      <dd className="text-body-sm text-on-surface">{value}</dd>
    </div>
  )

  return (
    <main className="flex h-full flex-1 flex-col overflow-y-auto bg-background">
      <div className="mx-auto w-full max-w-4xl px-4 py-6 sm:px-6 sm:py-10">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <button type="button" onClick={() => navigate('/chat')} className={BTN_ICON} aria-label={t('profilesPage.back')}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">arrow_back</span>
            </button>
            <h1 className="text-headline-sm text-on-surface sm:text-headline-md">{t('profilesPage.title')}</h1>
          </div>
          <button type="button" className={BTN_PRIMARY} onClick={handleCreate}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">add</span>
            {t('profilesPage.add')}
          </button>
        </div>

        {loading ? (
          <div className="flex justify-center py-20">
            <span className="material-symbols-outlined animate-spin text-[40px] text-primary" aria-hidden="true">progress_activity</span>
          </div>
        ) : profiles.length === 0 ? (
          <div className="flex flex-col items-center gap-4 rounded-2xl border border-dashed border-outline-variant px-6 py-14 text-center">
            <span className="material-symbols-outlined text-[40px] text-outline" aria-hidden="true">child_care</span>
            <div>
              <h2 className="mb-1 text-headline-sm text-on-surface">{t('profilesPage.emptyTitle')}</h2>
              <p className="mx-auto max-w-md text-body-sm text-on-surface-variant">{t('profilesPage.emptyBody')}</p>
            </div>
            <button type="button" className={BTN_PRIMARY} onClick={handleCreate}>{t('profilesPage.first')}</button>
          </div>
        ) : (
          <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {profiles.map(p => {
              const ageStr = ageDaysToDisplay(ageDaysFromDob(p.dob))
              const stale = isProfileStale(p.last_updated)

              return (
                <li key={p.profile_id} className={`${CARD} flex flex-col gap-4`}>
                  <div className="flex items-center gap-3">
                    <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-accent-wash text-headline-sm text-primary" aria-hidden="true">
                      {p.nickname.charAt(0).toUpperCase()}
                    </span>
                    <div className="flex min-w-0 flex-col">
                      <h2 className="truncate text-body-md font-semibold text-on-surface">{p.nickname}</h2>
                      <span className="text-label-sm font-normal text-on-surface-variant">{ageStr}</span>
                    </div>
                  </div>

                  <dl className="grid flex-1 grid-cols-2 gap-x-4 gap-y-2 rounded-xl bg-surface-container-low p-3">
                    {fact(t('profilesPage.dob'), p.dob)}
                    {fact(t('profile.gender'), t(`profile.gender${p.gender}`, { defaultValue: p.gender }))}
                    {p.weight_kg > 0 && fact(t('profilesPage.weight'), `${p.weight_kg} kg`, true)}
                    {p.medical_conditions?.length > 0 && fact(t('profilesPage.conditions'), p.medical_conditions.join(', '), true)}
                  </dl>

                  {stale && (
                    <p className="flex items-center gap-2 rounded-lg bg-soon-container px-3 py-2 text-label-sm font-normal text-on-surface">
                      <span className="material-symbols-outlined text-[18px] text-soon" aria-hidden="true">info</span>
                      {t('profilesPage.stale')}
                    </p>
                  )}

                  <div className="flex gap-2">
                    <button type="button" className={`${BTN_SECONDARY} flex-1`} onClick={() => handleEdit(p)}>{t('profilesPage.edit')}</button>
                    <button type="button" className={`${BTN_DANGER} flex-1`} onClick={() => handleDelete(p.profile_id)}>{t('profilesPage.delete')}</button>
                  </div>
                </li>
              )
            })}
          </ul>
        )}
      </div>
    </main>
  )
}
