import { Fragment, useState } from 'react'
import type { ChatMessage } from '../api/types'

/** An assistant answer: [n] markers become buttons that highlight source n. */
export default function Answer({ message, streaming }: { message: ChatMessage; streaming?: boolean }) {
  const [active, setActive] = useState<number | null>(null)
  const sources = message.sources ?? []
  const parts = message.content.split(/(\[\d+\])/g)

  return (
    <div className="bubble assistant">
      <div className="text">
        {parts.map((part, i) => {
          const m = /^\[(\d+)\]$/.exec(part)
          const n = m ? Number(m[1]) : null
          if (n !== null && sources.some((s) => s.number === n)) {
            return (
              <button key={i} className={`cite ${active === n ? 'on' : ''}`} onClick={() => setActive(active === n ? null : n)}>
                {n}
              </button>
            )
          }
          return <Fragment key={i}>{part}</Fragment>
        })}
        {streaming && <span className="cursor" />}
      </div>
      {sources.length > 0 && (
        <div className="sources">
          {sources.map((s) => (
            <div
              key={s.chunk_id}
              className={`source ${active === s.number ? 'on' : ''}`}
              onClick={() => setActive(active === s.number ? null : s.number)}
            >
              <div className="source-head">
                <span className="num">{s.number}</span>
                <span className="file">{s.filename}</span>
                <span className="muted">part {s.chunk_index + 1} · match {Math.round(s.score * 100)}%</span>
              </div>
              {active === s.number && <p className="preview">{s.preview}{s.preview.length >= 300 ? "…" : ""}</p>}
            </div>
          ))}
        </div>
      )}
      {!streaming && message.model && (
        <div className="meta">
          {message.provider}/{message.model}
          {message.latency_ms != null && ` · ${(message.latency_ms / 1000).toFixed(1)}s`}
          {message.prompt_tokens != null && ` · ${message.prompt_tokens + (message.completion_tokens ?? 0)} tokens`}
        </div>
      )}
    </div>
  )
}
