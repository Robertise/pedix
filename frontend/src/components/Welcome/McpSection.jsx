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
      <div className="mb-1.5 flex items-center justify-between">
        <span className="text-label-md text-on-surface-variant">{label}</span>
        <button
          type="button"
          onClick={copy}
          className="min-h-9 rounded-lg px-3 py-1 text-label-sm text-primary transition-colors hover:bg-accent-wash focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
        >
          {copied ? t('welcome.mcp.copied') : t('welcome.mcp.copy')}
        </button>
      </div>
      <pre className="overflow-x-auto whitespace-pre rounded-xl border border-outline-variant bg-surface p-3.5 font-mono text-[13px] leading-relaxed text-on-surface shadow-sm">{text}</pre>
    </div>
  )
}

/** How to connect the Pedix MCP server (read-only PedOnto tools) to Claude Desktop or Claude Code. */
export default function McpSection() {
  const { t } = useTranslation()
  const [tab, setTab] = useState('desktop')
  return (
    <section id="mcp" className="w-full scroll-mt-14 border-y border-outline-variant bg-surface-container-low">
      <div className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 py-24 md:grid-cols-2 md:gap-16 md:px-6 md:py-28 lg:py-32">
        <Reveal delay={0.04} y={32} className="flex min-w-0 flex-col gap-5">
          <h2 className="break-words text-headline-lg-mobile text-on-surface md:text-[44px] md:font-semibold md:leading-[1.15] md:tracking-tight">
            {t('welcome.mcp.title')}
          </h2>
          <p className="text-body-md text-on-surface-variant">{t('welcome.mcp.body')}</p>
          <ul className="flex flex-col gap-3" aria-label={t('welcome.mcp.toolsLabel')}>
            {MCP_TOOLS.map((name) => (
              <li key={name} className="flex items-baseline gap-3">
                <code className="shrink-0 rounded-md border border-outline-variant bg-surface px-2 py-0.5 font-mono text-[13px] text-on-surface">{name}</code>
                <span className="text-body-sm text-on-surface-variant">{t(`welcome.mcp.tools.${name}`)}</span>
              </li>
            ))}
          </ul>
          <p className="text-body-sm text-on-surface-variant">{t('welcome.mcp.safe')}</p>
        </Reveal>

        <Reveal delay={0.2} y={36} className="flex min-w-0 flex-col gap-4 rounded-2xl border border-outline-variant bg-surface-container-lowest p-5 shadow-soft sm:p-6">
          <CopyBlock label={t('welcome.mcp.step1')} text={INSTALL_COMMAND} />
          <div role="tablist" aria-label={t('welcome.mcp.step2')} className="flex gap-2">
            {[['desktop', 'Claude Desktop'], ['code', 'Claude Code']].map(([id, name]) => (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={tab === id}
                onClick={() => setTab(id)}
                className={`min-h-9 rounded-lg px-4 py-1.5 text-label-md transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary ${tab === id ? 'bg-primary text-on-primary' : 'bg-surface-container text-on-surface-variant hover:text-on-surface'}`}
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
