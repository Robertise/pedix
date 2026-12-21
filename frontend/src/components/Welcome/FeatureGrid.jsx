import { useTranslation } from 'react-i18next'
import { WelcomeShot } from './WelcomeShot'

const STEPS = ['step1', 'step2', 'step3']

/** How Pedix decides: three plain steps beside a real screenshot of the agent timeline. */
export default function FeatureGrid() {
  const { t } = useTranslation()
  return (
    <section id="how" className="mx-auto grid w-full max-w-6xl scroll-mt-20 gap-12 px-4 py-16 md:grid-cols-2 md:gap-16 md:px-6 md:py-[60px]">
      <div className="flex min-w-0 flex-col gap-8">
        <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:leading-[1.15] md:tracking-tight md:font-semibold">{t('welcome.how.title')}</h2>
        <ol className="flex flex-col gap-6">
          {STEPS.map((step, i) => (
            <li key={step} className="flex gap-4">
              <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-accent-wash text-label-md text-primary" aria-hidden="true">{i + 1}</span>
              <div className="flex min-w-0 flex-col gap-1">
                <h3 className="text-body-md font-semibold text-on-surface">{t(`welcome.how.${step}.title`)}</h3>
                <p className="text-body-sm text-on-surface-variant">{t(`welcome.how.${step}.body`)}</p>
              </div>
            </li>
          ))}
        </ol>
      </div>
      <WelcomeShot name="trace" alt={t('welcome.how.shotAlt')} width={760} height={1180} className="mx-auto w-full max-w-[24rem] md:max-w-none" />
    </section>
  )
}
