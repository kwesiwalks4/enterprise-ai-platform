import { useState } from 'react'
import { ApiError, api, json, postForBlob } from '../api/client'
import type { AgentName, AgentResult } from '../api/types'
import Markdown from '../components/Markdown'

const AGENTS: Record<AgentName, { label: string; help: string; placeholder: string }> = {
  knowledge: {
    label: 'Knowledge',
    help: 'Answers from your documents. If the first search misses, it rewrites the query and tries again.',
    placeholder: 'How many days of annual leave do I get?',
  },
  report: {
    label: 'Report',
    help: 'Plans sections, gathers passages for each, writes a cited report you can download as PDF. Uses about 6 LLM calls.',
    placeholder: 'Employee benefits overview',
  },
  research: {
    label: 'Research',
    help: 'Searches your documents and the web (Wikipedia) at the same time, then writes a summary that keeps the two apart.',
    placeholder: 'How does our remote work policy compare with common practice?',
  },
}

export default function AgentsPage() {
  const [agent, setAgent] = useState<AgentName>('knowledge')
  const [input, setInput] = useState('')
  const [useWeb, setUseWeb] = useState(true)
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<AgentResult | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function run() {
    const text = input.trim()
    if (!text || running) return
    setRunning(true)
    setError(null)
    setResult(null)
    const body =
      agent === 'report' ? { topic: text } : agent === 'research' ? { question: text, use_web: useWeb } : { question: text }
    try {
      setResult(await api<AgentResult>(`/agents/${agent}`, json(body)))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'The agent failed. Try again.')
    } finally {
      setRunning(false)
    }
  }

  async function downloadPdf() {
    if (!result?.markdown) return
    const blob = await postForBlob('/agents/report/pdf', { markdown: result.markdown, title: result.title ?? 'Report' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${(result.title ?? 'report').replace(/[^A-Za-z0-9]+/g, '-').toLowerCase()}.pdf`
    a.click()
    URL.revokeObjectURL(url)
  }

  const output = result?.answer ?? result?.summary ?? result?.markdown

  return (
    <div className="page">
      <h2>Agents</h2>
      <div className="tabs" role="tablist">
        {(Object.keys(AGENTS) as AgentName[]).map((name) => (
          <button
            key={name}
            role="tab"
            aria-selected={agent === name}
            className={agent === name ? 'on' : ''}
            onClick={() => {
              setAgent(name)
              setResult(null)
              setError(null)
            }}
          >
            {AGENTS[name].label}
          </button>
        ))}
      </div>
      <p className="muted">{AGENTS[agent].help}</p>
      <div className="agent-form">
        <textarea
          rows={2}
          value={input}
          placeholder={AGENTS[agent].placeholder}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault()
              run()
            }
          }}
        />
        <div className="composer-bar">
          {agent === 'research' ? (
            <label className="check">
              <input type="checkbox" checked={useWeb} onChange={(e) => setUseWeb(e.target.checked)} /> Include web search
            </label>
          ) : (
            <span />
          )}
          <button className="primary" onClick={run} disabled={running || !input.trim()}>
            {running ? 'Working…' : `Run ${AGENTS[agent].label.toLowerCase()} agent`}
          </button>
        </div>
      </div>
      {error && <p className="error">{error}</p>}

      {result && output && (
        <div className="agent-result">
          <div className="card">
            {result.markdown ? <Markdown text={result.markdown} /> : <Markdown text={output} />}
            {result.markdown && (
              <button onClick={downloadPdf} className="pdf">
                Download PDF
              </button>
            )}
          </div>
          {result.sources.length > 0 && (
            <div className="sources">
              <h3>Sources</h3>
              {result.sources.map((s) => (
                <div key={s.ref} className="source">
                  <div className="source-head">
                    <span className="num">{s.ref}</span>
                    {s.url ? (
                      <a className="file" href={s.url} target="_blank" rel="noreferrer">
                        {s.title}
                      </a>
                    ) : (
                      <span className="file">{s.filename}</span>
                    )}
                    {s.score !== undefined && <span className="muted">match {Math.round(s.score * 100)}%</span>}
                  </div>
                  <p className="preview">{s.preview}</p>
                </div>
              ))}
            </div>
          )}
          <details className="steps">
            <summary>How the agent worked ({result.steps.length} steps)</summary>
            <ol>
              {result.steps.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ol>
          </details>
          <p className="meta">
            {result.usage.provider} · {result.usage.model} · {result.usage.llm_calls} LLM calls ·{' '}
            {result.usage.prompt_tokens + result.usage.completion_tokens} tokens · {(result.usage.latency_ms / 1000).toFixed(1)} s
          </p>
        </div>
      )}
    </div>
  )
}
