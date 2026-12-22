import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useAppStore } from '../../store/appStore'
import { profileApi } from '../../api/client'
import { ALERT, BTN_GHOST, BTN_PRIMARY, FIELD, FIELD_INPUT, FIELD_LABEL } from '../ui/classes'
import Dialog from '../ui/Dialog'

/** Create or edit a child's profile. The form is mounted when it opens, so it always starts from the right profile. */
export default function ProfileModal() {
  const { showProfileModal, editingProfile } = useAppStore()
  return showProfileModal ? <ProfileForm key={editingProfile?.profile_id || 'new'} profile={editingProfile} /> : null
}

function ProfileForm({ profile }) {
  const { t } = useTranslation()
  const { setShowProfileModal, setEditingProfile, setSelectedProfileId } = useAppStore()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [formData, setFormData] = useState({
    nickname: profile?.nickname || '',
    dob: profile?.dob || '',
    gender: profile?.gender || 'Unknown',
    weight_kg: profile?.weight_kg || '',
    medical_conditions: (profile?.medical_conditions || []).join(', '),
  })

  const handleClose = () => {
    setShowProfileModal(false)
    setEditingProfile(null)
  }

  const handleChange = (e) => {
    const { name, value } = e.target
    setFormData(prev => ({ ...prev, [name]: value }))
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setLoading(true)
    setError(null)
    
    const conditionsArray = formData.medical_conditions
      .split(',')
      .map(s => s.trim())
      .filter(s => s.length > 0)

    const payload = {
      nickname: formData.nickname,
      dob: formData.dob,
      gender: formData.gender,
      weight_kg: parseFloat(formData.weight_kg) || 0.0,
      medical_conditions: conditionsArray
    }

    try {
      if (profile) {
        await profileApi.update(profile.profile_id, payload)
      } else {
        const res = await profileApi.create(payload)
        // Auto-select the newly created profile
        if (res.data && res.data.profile_id) {
          setSelectedProfileId(res.data.profile_id)
        }
      }
      handleClose()
      // ProfileSelector and ProfilesPage reload their lists on this event
      window.dispatchEvent(new Event('profilesUpdated'))
    } catch (err) {
      setError(err.response?.data?.detail || t('profile.saveFailed'))
    } finally {
      setLoading(false)
    }
  }

  const field = (label, input, id) => (
    <div className={FIELD}>
      <label htmlFor={id} className={FIELD_LABEL}>{label}</label>
      {input}
    </div>
  )

  return (
    <Dialog titleId="profile-title" onClose={handleClose} className="max-w-lg">
      <div className="flex flex-col gap-5">
        <div className="pr-10">
          <h2 id="profile-title" className="text-headline-sm text-on-surface">{profile ? t('profile.edit') : t('profile.new')}</h2>
          <p className="mt-1 text-body-sm text-on-surface-variant">{t('profile.intro')}</p>
        </div>

        {error && <div role="alert" className={ALERT}>{error}</div>}

        <form onSubmit={handleSubmit} className="flex flex-col gap-3">
          {field(t('profile.name'),
            <input id="pf-name" type="text" name="nickname" value={formData.nickname} onChange={handleChange} className={FIELD_INPUT} required />, 'pf-name')}
          <div className="grid gap-3 sm:grid-cols-2">
            {field(t('profile.dob'),
              <input id="pf-dob" type="date" name="dob" value={formData.dob} onChange={handleChange} className={`${FIELD_INPUT} dark:[color-scheme:dark]`} required max={new Date().toISOString().split('T')[0]} />, 'pf-dob')}
            {field(t('profile.gender'),
              <select id="pf-gender" name="gender" value={formData.gender} onChange={handleChange} className={`${FIELD_INPUT} cursor-pointer dark:[color-scheme:dark]`}>
                <option value="Unknown">{t('profile.genderUnknown')}</option>
                <option value="Male">{t('profile.genderMale')}</option>
                <option value="Female">{t('profile.genderFemale')}</option>
                <option value="Other">{t('profile.genderOther')}</option>
              </select>, 'pf-gender')}
          </div>
          {field(t('profile.weight'),
            <input id="pf-weight" type="number" name="weight_kg" step="0.1" min="2" value={formData.weight_kg} onChange={handleChange} className={FIELD_INPUT} />, 'pf-weight')}
          {field(t('profile.conditions'),
            <input id="pf-cond" type="text" name="medical_conditions" placeholder={t('profile.conditionsPlaceholder')} value={formData.medical_conditions} onChange={handleChange} className={FIELD_INPUT} />, 'pf-cond')}

          <div className="mt-2 flex justify-end gap-2">
            <button type="button" onClick={handleClose} className={BTN_GHOST}>{t('profile.cancel')}</button>
            <button type="submit" disabled={loading} className={BTN_PRIMARY}>
              {loading ? t('profile.saving') : t('profile.save')}
            </button>
          </div>
        </form>
      </div>
    </Dialog>
  )
}
