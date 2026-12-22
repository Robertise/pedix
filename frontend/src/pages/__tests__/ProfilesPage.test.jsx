import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter } from 'react-router-dom'
import i18n, { setLang } from '../../i18n'
import { profileApi } from '../../api/client'
import { GUEST_PROFILE_ID, useAppStore } from '../../store/appStore'
import ProfilesPage from '../ProfilesPage.jsx'

globalThis.IS_REACT_ACT_ENVIRONMENT = true
const CHILD = { profile_id: 'p1', nickname: 'Bin', dob: '2024-06-01', gender: 'Male', weight_kg: 12.5, medical_conditions: [], last_updated: new Date().toISOString() }
let host, root
const show = () => act(async () => root.render(<MemoryRouter><ProfilesPage /></MemoryRouter>))
const press = (label) => act(async () => [...host.querySelectorAll('button')].find((b) => b.textContent.endsWith(label)).click())

beforeEach(() => {
  setLang('en')
  host = document.body.appendChild(document.createElement('div'))
  root = createRoot(host)
  vi.spyOn(profileApi, 'list').mockResolvedValue({ data: [CHILD] })
  vi.spyOn(profileApi, 'delete').mockResolvedValue({})
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => { act(() => root.unmount()); host.remove(); vi.restoreAllMocks() })

describe('ProfilesPage', () => {
  it('deletes a profile only after the question is confirmed', async () => {
    await show()
    await press(i18n.t('profilesPage.delete'))
    expect(host.querySelector('dialog').textContent).toContain('Bin')
    await press(i18n.t('dialog.cancel'))
    expect(host.querySelector('dialog')).toBeNull()
    expect(profileApi.delete).not.toHaveBeenCalled()

    useAppStore.setState({ selectedProfileId: 'p1' })
    await press(i18n.t('profilesPage.delete'))
    await press(i18n.t('profilesPage.confirmButton'))
    expect(profileApi.delete).toHaveBeenCalledWith('p1')
    expect(host.querySelector('dialog')).toBeNull()
    expect(useAppStore.getState().selectedProfileId).toBe(GUEST_PROFILE_ID)
  })

  it('keeps the question open and says so when deleting fails', async () => {
    profileApi.delete.mockRejectedValue(new Error('offline'))
    await show()
    await press(i18n.t('profilesPage.delete'))
    await press(i18n.t('profilesPage.confirmButton'))
    expect(host.querySelector('dialog [role="alert"]').textContent).toBe(i18n.t('profilesPage.deleteFailed'))
  })

  it('does not say "no profiles" when the list could not be loaded', async () => {
    profileApi.list.mockRejectedValue(new Error('offline'))
    await show()
    expect(host.textContent).toContain(i18n.t('profilesPage.loadFailed'))
    expect(host.textContent).not.toContain(i18n.t('profilesPage.emptyTitle'))
  })
})
