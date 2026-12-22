import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { DEMO_POSTER_URL, DEMO_VIDEO_URL } from './demoVideo'
import { Reveal } from './ScrollMotion'

const isFile = (url) => /\.(mp4|webm)(\?.*)?$/i.test(url)

/**
 * Plays the video once at least half of it is on screen and pauses it when it leaves. Browsers only allow sound
 * after the visitor has clicked or typed on the page (scrolling does not count); until then it starts muted and
 * `silenced` is true so the page can offer a button. A visitor who paused it, or asked for reduced motion, is left alone.
 */
function ScrollVideo({ label, unmuteLabel }) {
  const ref = useRef(null)
  const inView = useRef(false)
  const userPaused = useRef(false)
  const [silenced, setSilenced] = useState(false)

  useEffect(() => {
    const video = ref.current
    if (!window.IntersectionObserver || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return undefined
    const start = () => video.play()?.catch(() => {
      if (!inView.current) return
      video.muted = true
      setSilenced(true)
      video.play()?.catch(() => {})
    })
    const observer = new IntersectionObserver(([entry]) => {
      if (document.fullscreenElement) return
      inView.current = entry.intersectionRatio >= 0.5
      if (!inView.current) video.pause()
      else if (!userPaused.current && !video.ended) start()
    }, { threshold: [0, 0.5] })
    observer.observe(video)
    return () => observer.disconnect()
  }, [])

  return (
    <div className="relative size-full">
      <video
        ref={ref} src={DEMO_VIDEO_URL} poster={DEMO_POSTER_URL || undefined} controls playsInline preload="metadata" className="size-full" aria-label={label}
        onPlay={() => { userPaused.current = false }}
        onPause={() => { if (inView.current && !ref.current.ended) userPaused.current = true }}
        onVolumeChange={() => { if (!ref.current.muted) setSilenced(false) }}
      />
      {silenced && (
        <button type="button" onClick={() => { ref.current.muted = false; setSilenced(false) }}
          className="absolute right-3 top-3 flex items-center gap-2 rounded-full bg-black/75 px-4 py-2 text-label-md text-white hover:bg-black/90">
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">volume_off</span>
          {unmuteLabel}
        </button>
      )}
    </div>
  )
}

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
                ? <ScrollVideo label={t('welcome.demo.alt')} unmuteLabel={t('welcome.demo.unmute')} />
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
