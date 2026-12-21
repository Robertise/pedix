import { useState, useEffect } from 'react'
import { useTranslation } from 'react-i18next'
import { useAppStore } from '../../store/appStore'
import { profileApi } from '../../api/client'
import { ALERT, BTN_GHOST, BTN_ICON, BTN_PRIMARY, DIALOG, FIELD, FIELD_INPUT, FIELD_LABEL, OVERLAY } from '../ui/classes'

export default function ProfileModal() {
  const { t } = useTranslation()
  const { showProfileModal, setShowProfileModal, editingProfile, setEditingProfile, setSelectedProfileId } = useAppStore()
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  
  const [formData, setFormData] = useState({
    nickname: '',
    dob: '',
    gender: 'Unknown',
    weight_kg: '',
    medical_conditions: ''
  })

  useEffect(() => {
    if (showProfileModal) {
      if (editingProfile) {
        setFormData({
          nickname: editingProfile.nickname || '',
          dob: editingProfile.dob || '',
          gender: editingProfile.gender || 'Unknown',
          weight_kg: editingProfile.weight_kg || '',
          medical_conditions: (editingProfile.medical_conditions || []).join(', ')
        })
      } else {
        setFormData({
          nickname: '',
          dob: '',
          gender: 'Unknown',
          weight_kg: '',
          medical_conditions: ''
        })
      }
      setError(null)
    }
  }, [showProfileModal, editingProfile])

  if (!showProfileModal) return null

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
      if (editingProfile) {
        await profileApi.update(editingProfile.profile_id, payload)
      } else {
        const res = await profileApi.create(payload)
        // Auto-select the newly created profile
        if (res.data && res.data.profile_id) {
          setSelectedProfileId(res.data.profile_id)
        }
      }
      handleClose()
      // We might need to trigger a re-fetch in ProfileSelector or ProfilesPage, 
      // but usually ProfileSelector fetches on mount or depends on something else.
      // For a SPA without a global query cache like react-query, we can just rely on the component remounting 
      // or we can pass a callback, but we will just reload window or manage it via state if needed.
      // Easiest is to force a re-fetch in ProfileSelector by updating a timestamp in appStore if necessary.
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
    <div className={OVERLAY}>
      <div role="dialog" aria-modal="true" aria-labelledby="profile-title" className={`${DIALOG} max-w-lg`}>
        <button type="button" onClick={handleClose} aria-label={t('profile.close')} className={`${BTN_ICON} absolute right-3 top-3`}>
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">close</span>
        </button>

        <div className="flex flex-col gap-4 overflow-y-auto p-5 sm:p-8">
          <div className="text-center">
            <h2 id="profile-title" className="mb-1 text-headline-sm text-on-surface">
              {editingProfile ? t('profile.edit') : t('profile.new')}
            </h2>
            <p className="text-body-sm text-on-surface-variant">{t('profile.intro')}</p>
          </div>

          {error && <div role="alert" className={ALERT}>{error}</div>}

          <form onSubmit={handleSubmit} className="flex flex-col gap-3">
            {field(t('profile.name'),
              <input id="pf-name" type="text" name="nickname" value={formData.nickname} onChange={handleChange} className={FIELD_INPUT} required />, 'pf-name')}
            {field(t('profile.dob'),
              <input id="pf-dob" type="date" name="dob" value={formData.dob} onChange={handleChange} className={`${FIELD_INPUT} dark:[color-scheme:dark]`} required max={new Date().toISOString().split('T')[0]} />, 'pf-dob')}
            {field(t('profile.gender'),
              <select id="pf-gender" name="gender" value={formData.gender} onChange={handleChange} className={`${FIELD_INPUT} cursor-pointer dark:[color-scheme:dark]`}>
                <option value="Unknown">{t('profile.genderUnknown')}</option>
                <option value="Male">{t('profile.genderMale')}</option>
                <option value="Female">{t('profile.genderFemale')}</option>
                <option value="Other">{t('profile.genderOther')}</option>
              </select>, 'pf-gender')}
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
      </div>
    </div>
  )
}
