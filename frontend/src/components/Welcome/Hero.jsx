import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import UrgencyBadge from '../Chat/UrgencyBadge'
import UrgencyScale from '../Chat/UrgencyScale'

/** A sample exchange built from the real chat components, labelled as an example: it is NOT a live result. */
function ExampleCard() {
  const { t } = useTranslation()
  return (
    <figure className="flex w-full flex-col gap-4 rounded-2xl border border-outline-variant bg-surface-container-lowest p-5 shadow-soft-lg">
      <figcaption>
        <span className="rounded-full bg-surface-container px-2.5 py-0.5 text-label-sm text-on-surface-variant">{t('welcome.example.label')}</span>
      </figcaption>
      <p className="ml-auto max-w-[88%] rounded-2xl rounded-br-md bg-primary-container px-4 py-3 text-body-sm text-on-primary-container">
        {t('welcome.example.query')}
      </p>
      <div className="flex flex-col items-start gap-3">
        <UrgencyBadge level="urgent" size="lg" />
        <p className="text-body-md text-on-surface">{t('welcome.example.advice')}</p>
      </div>
      <div className="border-t border-outline-variant pt-4">
        <UrgencyScale current="urgent" compact />
      </div>
    </figure>
  )
}

export default function Hero() {
  const { t } = useTranslation()
  return (
    <section className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-12 md:grid-cols-[minmax(0,1fr)_minmax(0,27rem)] md:gap-16 md:px-6 md:py-[60px]">
      <div className="flex min-w-0 flex-col items-start gap-6">
        <h1 className="text-balance break-words text-[34px] font-semibold leading-[1.15] tracking-tight text-on-surface md:text-[56px]">
          {t('welcome.hero.title')}
        </h1>
        <p className="max-w-[34rem] text-body-lg text-on-surface-variant">{t('welcome.hero.subtitle')}</p>
        <div className="flex flex-wrap items-center gap-3">
          <Link
            to="/chat"
            className="inline-flex h-12 items-center gap-2 rounded-xl bg-primary px-6 text-label-md text-on-primary transition-colors hover:bg-surface-tint focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
          >
            {t('welcome.hero.cta')}
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">arrow_forward</span>
          </Link>
          <a
            href="#how"
            className="inline-flex h-12 items-center rounded-xl border border-outline px-6 text-label-md text-on-surface transition-colors hover:bg-surface-container-low focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
          >
            {t('welcome.hero.ctaSecondary')}
          </a>
        </div>
      </div>
      <ExampleCard />
    </section>
  )
}
