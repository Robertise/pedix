import { useMemo, useRef } from 'react'
import { useInView } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import GraphTrace from '../Chat/GraphTrace.jsx'
import { Reveal } from './ScrollMotion'
import { sampleTrace } from './traceSample'

const STEPS = ['step1', 'step2', 'step3']

/** The reasoning panel of the chat with a recorded run. Its steps rise one by one when the reader gets there. */
function TraceExample() {
  const { t } = useTranslation()
  const ref = useRef(null)
  const seen = useInView(ref, { once: true, amount: 0.15 })
  // eslint-disable-next-line react-hooks/purity -- the moment the run starts to play
  const trace = useMemo(() => sampleTrace(seen ? Date.now() : null), [seen])
  return (
    <figure ref={ref} className="mx-auto w-full max-w-[27rem] overflow-hidden rounded-3xl border border-outline-variant bg-surface shadow-soft">
      <figcaption className="flex flex-col gap-1 border-b border-outline-variant px-5 py-4 sm:px-6">
        <span className="text-[16px] font-semibold leading-snug text-on-surface">{t('trace.title')}</span>
        <span className="text-body-sm text-on-surface-variant">{t('welcome.how.example')}</span>
      </figcaption>
      {/* takes its full height before it is seen, so nothing on the page moves when it plays */}
      <div className={`p-5 sm:p-6 ${seen ? '' : 'invisible'}`}>
        <GraphTrace key={String(seen)} trace={trace} showWhy={false} />
      </div>
    </figure>
  )
}

/** How Pedix decides: three plain steps beside the reasoning panel itself. */
export default function FeatureGrid() {
  const { t } = useTranslation()
  return (
    <section id="how" className="w-full scroll-mt-16 border-t border-outline-variant bg-background">
      <div className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-20 md:grid-cols-2 md:gap-16 md:px-6 md:py-28">
        <div className="flex min-w-0 flex-col gap-10">
          <Reveal>
            <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:font-semibold md:leading-[1.15] md:tracking-tight">
              {t('welcome.how.title')}
            </h2>
          </Reveal>
          <ol className="flex flex-col gap-8">
            {STEPS.map((step, i) => (
              <Reveal key={step} delay={0.1 + i * 0.14} y={28}>
                <li className="flex gap-5">
                  <span className="flex size-11 shrink-0 items-center justify-center rounded-full bg-primary-container font-headline-sm text-[18px] font-semibold text-on-primary-container" aria-hidden="true">
                    {i + 1}
                  </span>
                  <div className="flex min-w-0 flex-col gap-1.5 pt-1.5">
                    <h3 className="text-[19px] font-semibold leading-snug text-on-surface">{t(`welcome.how.${step}.title`)}</h3>
                    <p className="text-body-md text-on-surface-variant">{t(`welcome.how.${step}.body`)}</p>
                  </div>
                </li>
              </Reveal>
            ))}
          </ol>
        </div>
        <TraceExample />
      </div>
    </section>
  )
}
