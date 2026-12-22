import { useTranslation } from 'react-i18next'
import { WelcomeShot } from './WelcomeShot'
import { Reveal } from './ScrollMotion'

const STEPS = ['step1', 'step2', 'step3']

/** How Pedix decides: three plain steps beside a real screenshot of the agent timeline. */
export default function FeatureGrid() {
  const { t } = useTranslation()
  return (
    <section id="how" className="w-full scroll-mt-16 border-t border-outline-variant bg-background">
      <div className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-24 md:grid-cols-2 md:gap-16 md:px-6 md:py-28 lg:py-32">
        <div className="flex min-w-0 flex-col gap-8">
          <Reveal>
            <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:font-semibold md:leading-[1.15] md:tracking-tight">
              {t('welcome.how.title')}
            </h2>
          </Reveal>
          <ol className="flex flex-col gap-7">
            {STEPS.map((step, i) => (
              <Reveal key={step} delay={0.1 + i * 0.14} y={28}>
                <li className="flex gap-4">
                  <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-accent-wash text-label-md font-semibold text-primary" aria-hidden="true">
                    {i + 1}
                  </span>
                  <div className="flex min-w-0 flex-col gap-1.5">
                    <h3 className="text-body-md font-semibold text-on-surface">{t(`welcome.how.${step}.title`)}</h3>
                    <p className="text-body-sm text-on-surface-variant">{t(`welcome.how.${step}.body`)}</p>
                  </div>
                </li>
              </Reveal>
            ))}
          </ol>
        </div>
        <Reveal delay={0.22} y={40} scale={0.97}>
          <WelcomeShot name="trace" alt={t('welcome.how.shotAlt')} width={760} height={1180} className="mx-auto w-full max-w-[20rem] md:max-w-[23rem]" />
        </Reveal>
      </div>
    </section>
  )
}
