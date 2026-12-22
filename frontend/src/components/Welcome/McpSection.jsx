import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { CLAUDE_CODE_COMMAND, CLAUDE_DESKTOP_CONFIG, INSTALL_COMMAND, MCP_TOOLS } from './mcpConfig'
import { Reveal } from './ScrollMotion'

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
      <div className="mb-1.5 flex items-center justify-between gap-3">
        <span className="text-label-md text-on-surface-variant">{label}</span>
        <button
          type="button"
          onClick={copy}
          className="min-h-9 shrink-0 whitespace-nowrap rounded-full px-3.5 py-1 text-label-md text-primary transition-colors hover:bg-primary-container focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          {copied ? t('welcome.mcp.copied') : t('welcome.mcp.copy')}
        </button>
      </div>
      <pre className="overflow-x-auto whitespace-pre rounded-2xl bg-surface-container-low px-4 py-3.5 font-mono text-[13px] leading-relaxed text-on-surface">{text}</pre>
    </div>
  )
}

/** How to connect the Pedix MCP server (read-only PedOnto tools) to Claude Desktop or Claude Code. */
export default function McpSection() {
  const { t } = useTranslation()
  const [tab, setTab] = useState('desktop')
  return (
    <section id="mcp" className="w-full scroll-mt-16 border-y border-outline-variant bg-surface-container-low">
      <div className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-20 md:grid-cols-2 md:gap-16 md:px-6 md:py-28">
        <Reveal delay={0.04} y={32} className="flex min-w-0 flex-col gap-5">
          <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:font-semibold md:leading-[1.15] md:tracking-tight">
            {t('welcome.mcp.title')}
          </h2>
          <p className="text-body-md text-on-surface-variant">{t('welcome.mcp.body')}</p>
          <ul className="flex flex-col gap-3" aria-label={t('welcome.mcp.toolsLabel')}>
            {MCP_TOOLS.map((name) => (
              <li key={name} className="flex flex-col items-start gap-1.5 sm:flex-row sm:items-baseline sm:gap-3">
                <code className="shrink-0 rounded-full border border-outline-variant bg-surface px-3 py-1 font-mono text-[13px] text-on-surface">{name}</code>
                <span className="text-body-sm text-on-surface-variant">{t(`welcome.mcp.tools.${name}`)}</span>
              </li>
            ))}
          </ul>
          <p className="text-body-sm text-on-surface-variant">{t('welcome.mcp.safe')}</p>
        </Reveal>

        <Reveal delay={0.2} y={36} className="flex min-w-0 flex-col gap-4 rounded-3xl border border-outline-variant bg-surface p-5 shadow-soft sm:p-7">
          <CopyBlock label={t('welcome.mcp.step1')} text={INSTALL_COMMAND} />
          <div role="tablist" aria-label={t('welcome.mcp.step2')} className="flex gap-2">
            {[['desktop', 'Claude Desktop'], ['code', 'Claude Code']].map(([id, name]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={`min-h-10 rounded-full px-5 py-2 text-label-md transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${tab === id ? 'bg-primary text-on-primary' : 'bg-surface-container text-on-surface-variant hover:text-on-surface'}`}
              >
                {name}
              </button>
            ))}
          </div>
          {tab === 'desktop'
            ? <CopyBlock label={t('welcome.mcp.desktopStep')} text={CLAUDE_DESKTOP_CONFIG} />
            : <CopyBlock label={t('welcome.mcp.codeStep')} text={CLAUDE_CODE_COMMAND} />}
          <p className="text-label-sm font-normal text-on-surface-variant">{t('welcome.mcp.ask')}</p>
        </Reveal>
      </div>
    </section>
  )
}
