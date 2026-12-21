import { useTranslation } from 'react-i18next'
import { DEMO_POSTER_URL, DEMO_VIDEO_URL } from './demoVideo'

const isFile = (url) => /\.(mp4|webm)(\?.*)?$/i.test(url)

/** The walkthrough video. While `DEMO_VIDEO_URL` is empty the slot says so honestly instead of faking a player. */
export default function DemoSection() {
  const { t } = useTranslation()
  return (
    <section id="demo" className="mx-auto flex w-full max-w-6xl scroll-mt-20 flex-col items-center gap-8 border-t border-outline-variant px-4 py-16 text-center md:px-6 md:py-[60px]">
      <div className="flex flex-col items-center gap-3">
        <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:leading-[1.15] md:tracking-tight md:font-semibold">{t('welcome.demo.title')}</h2>
        <p className="text-body-md text-on-surface-variant">{t('welcome.demo.body')}</p>
      </div>
      <div className="aspect-video w-full overflow-hidden rounded-2xl border border-outline-variant bg-surface-container-low">
        {DEMO_VIDEO_URL ? (
          isFile(DEMO_VIDEO_URL)
            ? <video src={DEMO_VIDEO_URL} poster={DEMO_POSTER_URL || undefined} controls preload="metadata" className="size-full" aria-label={t('welcome.demo.alt')} />
            : <iframe src={DEMO_VIDEO_URL} title={t('welcome.demo.alt')} allowFullScreen className="size-full border-0" />
        ) : (
          <div className="flex size-full flex-col items-center justify-center gap-3 text-on-surface-variant">
            <span className="material-symbols-outlined text-[40px] text-outline" aria-hidden="true">play_circle</span>
            <span className="text-label-md">{t('welcome.demo.soon')}</span>
          </div>
        )}
      </div>
    </section>
  )
}
