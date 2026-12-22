import { useState, useEffect } from 'react'
import ChatWindow from '../components/Chat/ChatWindow'
import ReasoningTrace from '../components/Chat/ReasoningTrace'
import { useAppStore } from '../store/appStore'

const DEFAULT_TRACE_WIDTH = 380

export default function ChatPage() {
  const [messages, setMessages] = useState([])
  const [selectedMessageIndex, setSelectedMessageIndex] = useState(null)
  const [isTraceOpen, setIsTraceOpen] = useState(true)
  const [traceWidth, setTraceWidth] = useState(DEFAULT_TRACE_WIDTH)
  const { setActiveTrace, setIsStreaming } = useAppStore()

  // Auto-select the latest agent message that has a trace (reasoning_trace or is streaming).
  useEffect(() => {
    const lastAgentIdx = messages.reduce(
      (acc, m, i) =>
        m.role === 'agent' &&
        (m.content?.reasoning_trace || m.content?.type === 'streaming')
          ? i
          : acc,
      -1
    )
    if (lastAgentIdx !== -1) setSelectedMessageIndex(lastAgentIdx)
  }, [messages.length])

  const selectedMsg = selectedMessageIndex !== null ? messages[selectedMessageIndex] : null
  const isStreaming = selectedMsg?.content?.type === 'streaming'
  // While the agents run the trace lives in `trace`; the finished answer carries it as `reasoning_trace`.
  const activeTrace = (isStreaming ? selectedMsg.content.trace : selectedMsg?.content?.reasoning_trace) ?? null

  // Sync trace state to global store for mobile drawer consumption
  useEffect(() => {
    setActiveTrace(activeTrace)
    setIsStreaming(isStreaming)
  }, [activeTrace, isStreaming, setActiveTrace, setIsStreaming])

  return (
    <>
      <ChatWindow
        messages={messages}
        setMessages={setMessages}
        selectedMessageIndex={selectedMessageIndex}
        onSelectMessage={setSelectedMessageIndex}
      />

      {/* Reasoning trace panel: always present on wide screens, so the working is never hidden. Mobile uses the drawer. */}
      <div className="hidden h-full shrink-0 xl:block" style={{ width: isTraceOpen ? traceWidth : 48 }}>
        <ReasoningTrace
          trace={activeTrace}
          isStreaming={isStreaming}
          isOpen={isTraceOpen}
          onToggle={() => setIsTraceOpen(prev => !prev)}
          width={traceWidth}
          onWidthChange={setTraceWidth}
        />
      </div>
    </>
  )
}
