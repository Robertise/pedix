import { useState } from 'react'
import { useTranslation } from 'react-i18next'

export default function PreVisitChecklist({ items }) {
  const { t, i18n } = useTranslation()
  const [checked, setChecked] = useState({})
  const [copied, setCopied] = useState(false)

  if (!items || items.length === 0) return null

  const toggle = (idx) =>
    setChecked(prev => ({ ...prev, [idx]: !prev[idx] }))

  const checkedCount = Object.values(checked).filter(Boolean).length

  const getFormattedChecklist = () => {
    const lines = items.map((item, idx) => `${checked[idx] ? '[x]' : '[ ]'} ${item}`)
    return `${t('checklist.docTitle')}\n${t('checklist.docDate')}: ${new Date().toLocaleDateString(i18n.language)}\n---------------------------------\n${lines.join('\n')}`
  }

  const handleCopy = () => {
    const text = getFormattedChecklist()
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }

  const handleDownload = () => {
    const text = getFormattedChecklist()
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${t('checklist.fileName')}_${new Date().toISOString().slice(0, 10)}.txt`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
  }

  const btn = 'inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-label-sm text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary'

  return (
    <section className="flex flex-col gap-2 rounded-xl border border-outline-variant bg-surface-container-lowest p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="flex items-center gap-2 text-label-md text-on-surface">
          <span className="material-symbols-outlined text-[20px] text-primary" aria-hidden="true">checklist</span>
          {t('checklist.title')}
        </h4>
        <div className="flex items-center gap-1">
          <span className="mr-1 rounded-full bg-accent-wash px-2.5 py-0.5 text-label-sm text-primary">
            {t('checklist.ready', { checked: checkedCount, total: items.length })}
          </span>
          <button type="button" onClick={handleCopy} title={t('checklist.copyTitle')} className={btn}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">{copied ? 'check' : 'content_copy'}</span>
            <span>{copied ? t('checklist.copied') : t('checklist.copy')}</span>
          </button>
          <button type="button" onClick={handleDownload} title={t('checklist.downloadTitle')} className={btn}>
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">download</span>
            <span>{t('checklist.export')}</span>
          </button>
        </div>
      </div>
      <ul className="flex flex-col">
        {items.map((item, idx) => {
          const isChecked = !!checked[idx]
          return (
            <li key={idx}>
              <label className={`flex cursor-pointer items-start gap-3 rounded-lg px-2 py-2 transition-colors ${isChecked ? 'bg-accent-wash' : 'hover:bg-surface-container-low'}`}>
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 cursor-pointer rounded border-outline bg-surface text-primary accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                  checked={isChecked}
                  onChange={() => toggle(idx)}
                />
                <span className={`text-body-sm transition-colors ${isChecked ? 'text-on-surface-variant line-through' : 'text-on-surface'}`}>{item}</span>
              </label>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
