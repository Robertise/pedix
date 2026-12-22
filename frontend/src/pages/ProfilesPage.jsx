import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { profileApi } from '../api/client'
import { ageDaysFromDob, ageDaysToDisplay, isProfileStale } from '../utils/ageUtils'
import { formatDate } from '../utils/format'
import { GUEST_PROFILE_ID, useAppStore } from '../store/appStore'
import { ConfirmDialog } from '../components/ui/Dialog'
import { BTN_GHOST, BTN_ICON, BTN_PRIMARY, BTN_SECONDARY, CARD } from '../components/ui/classes'

export default function ProfilesPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const { setShowProfileModal, setEditingProfile, selectedProfileId, setSelectedProfileId } = useAppStore()
  const [profiles, setProfiles] = useState(null)      // null until the first answer
  const [failed, setFailed] = useState(false)
  const [deleting, setDeleting] = useState(null)      // { profile, busy, failed } while the question is open

  const load = useCallback(() => profileApi.list()
    .then((res) => { setProfiles(res.data); setFailed(false) })
    .catch((err) => { console.error('Failed to load profiles', err); setFailed(true) }), [])

  useEffect(() => {
    load()
    window.addEventListener('profilesUpdated', load)    // sent by ProfileModal
    return () => window.removeEventListener('profilesUpdated', load)
  }, [load])

  const openForm = (profile) => {
    setEditingProfile(profile)
    setShowProfileModal(true)
  }

  const confirmDelete = async () => {
    const { profile } = deleting
    setDeleting({ profile, busy: true })
    try {
      await profileApi.delete(profile.profile_id)
      if (selectedProfileId === profile.profile_id) setSelectedProfileId(GUEST_PROFILE_ID)
      setDeleting(null)
      window.dispatchEvent(new Event('profilesUpdated'))
    } catch (err) {
      console.error('Failed to delete profile', err)
      setDeleting({ profile, failed: true })
    }
  }

  return (
    <main className="flex h-full flex-1 flex-col overflow-y-auto bg-background">
      <div className="mx-auto w-full max-w-5xl px-4 py-6 sm:px-6 sm:py-10">
        <div className="mb-7 flex flex-wrap items-start gap-x-3 gap-y-4">
          <button type="button" onClick={() => navigate('/chat')} className={`${BTN_ICON} -ml-1.5 mt-0.5`} aria-label={t('profilesPage.back')} title={t('profilesPage.back')}>
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">arrow_back</span>
          </button>
          <div className="min-w-0 flex-1">
            <h1 className="text-headline-md text-on-surface">{t('profilesPage.title')}</h1>
            <p className="mt-1 text-body-md text-on-surface-variant">{t('profilesPage.intro')}</p>
          </div>
          {profiles?.length > 0 && (
            <button type="button" className={`${BTN_PRIMARY} max-sm:w-full`} onClick={() => openForm(null)}>
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">add</span>
              {t('profilesPage.add')}
            </button>
          )}
        </div>

        {failed && !profiles && (
          <div role="alert" className="flex flex-col items-center gap-4 rounded-3xl bg-surface-container-low px-6 py-14 text-center">
            <p className="text-body-md text-on-surface">{t('profilesPage.loadFailed')}</p>
            <button type="button" className={BTN_SECONDARY} onClick={load}>{t('profilesPage.retry')}</button>
          </div>
        )}
        {!failed && !profiles && (
          <div className="flex justify-center py-20">
            <span className="material-symbols-outlined animate-spin text-[40px] text-primary" aria-hidden="true">progress_activity</span>
          </div>
        )}
        {profiles?.length === 0 && (
          <div className="flex flex-col items-center gap-5 rounded-[30px] border border-outline-variant bg-surface px-6 py-16 text-center">
            <span className="flex size-16 items-center justify-center rounded-full bg-primary-container">
              <span className="material-symbols-outlined text-[32px] text-on-primary-container" aria-hidden="true">child_care</span>
            </span>
            <div>
              <h2 className="mb-1.5 text-headline-sm text-on-surface">{t('profilesPage.emptyTitle')}</h2>
              <p className="mx-auto max-w-md text-body-md text-on-surface-variant">{t('profilesPage.emptyBody')}</p>
            </div>
            <button type="button" className={BTN_PRIMARY} onClick={() => openForm(null)}>{t('profilesPage.first')}</button>
          </div>
        )}
        {profiles?.length > 0 && (
          <ul className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {profiles.map((p) => (
              <ProfileCard key={p.profile_id} profile={p} onEdit={() => openForm(p)} onDelete={() => setDeleting({ profile: p })} />
            ))}
          </ul>
        )}
      </div>

      {deleting && (
        <ConfirmDialog
          danger
          title={t('profilesPage.confirmTitle', { name: deleting.profile.nickname })}
          body={t('profilesPage.confirmDelete')}
          confirmLabel={t('profilesPage.confirmButton')}
          busy={deleting.busy}
          error={deleting.failed ? t('profilesPage.deleteFailed') : null}
          onConfirm={confirmDelete}
          onCancel={() => setDeleting(null)}
        />
      )}
    </main>
  )
}

function ProfileCard({ profile, onEdit, onDelete }) {
  const { t, i18n } = useTranslation()
  const facts = [
    [t('profilesPage.dob'), formatDate(profile.dob, i18n.language)],
    [t('profile.gender'), t(`profile.gender${profile.gender}`, { defaultValue: profile.gender })],
    [t('profilesPage.weight'), profile.weight_kg > 0 ? `${profile.weight_kg.toLocaleString(i18n.language)} kg` : t('profilesPage.none')],
    [t('profilesPage.conditions'), profile.medical_conditions?.length > 0 ? profile.medical_conditions.join(', ') : t('profilesPage.none')],
  ]
  return (
    <li className={`${CARD} flex flex-col gap-5`}>
      <div className="flex items-center gap-3.5">
        <span className="flex size-12 shrink-0 items-center justify-center rounded-full bg-primary-container font-headline-sm text-[20px] font-semibold text-on-primary-container" aria-hidden="true">
          {profile.nickname.charAt(0).toUpperCase()}
        </span>
        <div className="min-w-0">
          <h2 className="truncate text-[20px] font-semibold leading-snug text-on-surface">{profile.nickname}</h2>
          <p className="text-body-sm text-on-surface-variant">{ageDaysToDisplay(ageDaysFromDob(profile.dob))}</p>
        </div>
      </div>

      <dl className="grid flex-1 grid-cols-2 gap-2">
        {facts.map(([term, value]) => (
          <div key={term} className="rounded-2xl bg-surface-container-low px-4 py-2.5">
            <dt className="text-[12.5px] leading-snug text-on-surface-variant">{term}</dt>
            <dd className="mt-0.5 break-words text-body-sm font-medium text-on-surface">{value}</dd>
          </div>
        ))}
      </dl>

      {isProfileStale(profile.last_updated) && (
        <p className="flex items-start gap-2 rounded-2xl bg-soon-container px-4 py-2.5 text-body-sm text-on-surface">
          <span className="material-symbols-outlined mt-px text-[18px] text-soon" aria-hidden="true">schedule</span>
          {t('profilesPage.stale')}
        </p>
      )}

      <div className="flex items-center gap-2">
        <button type="button" className={BTN_SECONDARY} onClick={onEdit}>
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">edit</span>
          {t('profilesPage.edit')}
        </button>
        <button type="button" className={`${BTN_GHOST} hover:!bg-error-container hover:!text-on-error-container`} onClick={onDelete}>{t('profilesPage.delete')}</button>
      </div>
    </li>
  )
}
