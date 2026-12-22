import { useState } from 'react'
import ChatWindow from '../components/Chat/ChatWindow'
import ReasoningTrace from '../components/Chat/ReasoningTrace'
import TraceSheet from '../components/Chat/TraceSheet'
import { useChatStore, useSelectedTrace } from '../store/chatStore'

const DEFAULT_TRACE_WIDTH = 380
const WIDE = '(min-width: 1280px)'   // Tailwind's xl, where the panel stands beside the chat

export default function ChatPage() {
  const selectMessage = useChatStore((s) => s.selectMessage)
  const { trace, isStreaming } = useSelectedTrace()
  const [isTraceOpen, setIsTraceOpen] = useState(true)
  const [isSheetOpen, setIsSheetOpen] = useState(false)
  const [traceWidth, setTraceWidth] = useState(DEFAULT_TRACE_WIDTH)

  const showTrace = (index) => {
    selectMessage(index)
    if (window.matchMedia?.(WIDE).matches) setIsTraceOpen(true)
    else setIsSheetOpen(true)
  }

  return (
    <>
      <ChatWindow onShowTrace={showTrace} />

      {/* Always present on wide screens, so the working is never hidden. Smaller screens open it over the chat. */}
      <div className="hidden h-full shrink-0 xl:block" style={{ width: isTraceOpen ? traceWidth : 48 }}>
        <ReasoningTrace
          trace={trace}
          isStreaming={isStreaming}
          isOpen={isTraceOpen}
          onToggle={() => setIsTraceOpen((open) => !open)}
          width={traceWidth}
          onWidthChange={setTraceWidth}
        />
      </div>
      <TraceSheet open={isSheetOpen} onClose={() => setIsSheetOpen(false)} trace={trace} isStreaming={isStreaming} />
    </>
  )
}
