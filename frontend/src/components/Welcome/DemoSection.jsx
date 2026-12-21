import { useTranslation } from 'react-i18next'
import { DEMO_POSTER_URL, DEMO_VIDEO_URL } from './demoVideo'
import { Reveal } from './ScrollMotion'

const isFile = (url) => /\.(mp4|webm)(\?.*)?$/i.test(url)

/** The walkthrough video. While `DEMO_VIDEO_URL` is empty the slot says so honestly instead of faking a player. */
export default function DemoSection() {
  const { t } = useTranslation()
  return (
    <section id="demo" className="w-full scroll-mt-14 bg-background">
      <div className="mx-auto flex w-full max-w-6xl flex-col items-center gap-10 px-4 py-24 text-center md:px-6 md:py-28 lg:py-32">
        <Reveal className="flex max-w-[42rem] flex-col items-center gap-3">
          <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:font-semibold md:leading-[1.15] md:tracking-tight">
            {t('welcome.demo.title')}
          </h2>
          <p className="text-body-md text-on-surface-variant">{t('welcome.demo.body')}</p>
        </Reveal>
        <Reveal delay={0.18} y={40} scale={0.97} className="w-full">
          <div className="aspect-video w-full overflow-hidden rounded-3xl border border-outline-variant bg-surface-container-low shadow-soft">
            {DEMO_VIDEO_URL ? (
              isFile(DEMO_VIDEO_URL)
                ? <video src={DEMO_VIDEO_URL} poster={DEMO_POSTER_URL || undefined} controls preload="metadata" className="size-full" aria-label={t('welcome.demo.alt')} />
                : <iframe src={DEMO_VIDEO_URL} title={t('welcome.demo.alt')} allowFullScreen className="size-full border-0" />
            ) : (
              <div className="flex size-full flex-col items-center justify-center gap-3 text-on-surface-variant">
                <span className="material-symbols-outlined text-[44px] text-outline" aria-hidden="true">play_circle</span>
                <span className="text-label-md">{t('welcome.demo.soon')}</span>
              </div>
            )}
          </div>
        </Reveal>
      </div>
    </section>
  )
}
