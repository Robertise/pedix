import { useState } from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import { useTranslation } from 'react-i18next'
import { CLAUDE_CODE_COMMAND, CLAUDE_DESKTOP_CONFIG, INSTALL_COMMAND, MCP_TOOLS } from './mcpConfig'

function CopyBlock({ label, text }) {
  const { t } = useTranslation()
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      setCopied(false)
    }
  }
  return (
    <div>
      <div className="flex items-center justify-between mb-1.5">
        <span className="text-label-md text-on-surface-variant">{label}</span>
        <button
          type="button"
          onClick={copy}
          className="text-label-sm text-primary hover:bg-primary-container/30 rounded-full px-3 py-1 transition-colors"
        >
          {copied ? t('welcome.mcp.copied') : t('welcome.mcp.copy')}
        </button>
      </div>
      <pre className="rounded-xl bg-black/5 dark:bg-black/30 p-3 text-[12px] leading-relaxed font-mono overflow-x-auto whitespace-pre text-on-surface">{text}</pre>
    </div>
  )
}

/** How to connect the Pedix MCP server (read-only PedOnto tools) to Claude Desktop or Claude Code. */
export default function McpSection() {
  const { t } = useTranslation()
  const reduce = useReducedMotion()
  const [tab, setTab] = useState('desktop')
  return (
    <section id="mcp" className="mx-auto max-w-6xl px-4 md:px-6 pb-16 scroll-mt-20">
      <motion.div
        {...(reduce ? {} : { initial: { opacity: 0, y: 24 }, whileInView: { opacity: 1, y: 0 }, viewport: { once: true, margin: '-60px' }, transition: { duration: 0.5, ease: [0.22, 1, 0.36, 1] } })}
        className="rounded-3xl bg-surface-container-lowest dark:bg-surface-container border border-black/5 dark:border-white/10 shadow-soft p-6 md:p-10 grid gap-8 md:grid-cols-2"
      >
        <div>
          <span className="inline-flex items-center gap-2 rounded-full bg-secondary-container text-on-secondary-container text-label-md px-3.5 py-1.5">
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">extension</span>
            {t('welcome.mcp.badge')}
          </span>
          <h2 className="mt-4 font-headline-lg text-[24px] md:text-[30px] font-bold text-on-surface">{t('welcome.mcp.title')}</h2>
          <p className="mt-3 text-body-lg text-on-surface-variant">{t('welcome.mcp.body')}</p>
          <ul className="mt-5 space-y-2" aria-label={t('welcome.mcp.toolsLabel')}>
            {MCP_TOOLS.map((name) => (
              <li key={name} className="flex gap-3 items-baseline">
                <code className="text-[12px] font-mono bg-black/5 dark:bg-white/10 rounded px-1.5 py-0.5 shrink-0">{name}</code>
                <span className="text-body-sm text-on-surface-variant">{t(`welcome.mcp.tools.${name}`)}</span>
              </li>
            ))}
          </ul>
          <p className="mt-5 text-body-sm text-on-surface-variant">{t('welcome.mcp.safe')}</p>
        </div>

        <div className="flex flex-col gap-4 min-w-0">
          <CopyBlock label={t('welcome.mcp.step1')} text={INSTALL_COMMAND} />
          <div role="tablist" aria-label={t('welcome.mcp.step2')} className="flex gap-2">
            {[['desktop', 'Claude Desktop'], ['code', 'Claude Code']].map(([id, name]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={`rounded-full px-4 py-1.5 text-label-md transition-colors ${tab === id ? 'bg-primary text-on-primary' : 'bg-surface-container-high text-on-surface-variant hover:text-on-surface'}`}
              >
                {name}
              </button>
            ))}
          </div>
          {tab === 'desktop'
            ? <CopyBlock label={t('welcome.mcp.desktopStep')} text={CLAUDE_DESKTOP_CONFIG} />
            : <CopyBlock label={t('welcome.mcp.codeStep')} text={CLAUDE_CODE_COMMAND} />}
          <p className="text-label-sm text-on-surface-variant">{t('welcome.mcp.ask')}</p>
        </div>
      </motion.div>
    </section>
  )
}
