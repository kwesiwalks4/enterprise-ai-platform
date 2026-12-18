import { useCallback, useEffect, useRef, useState } from 'react'
import type { DragEvent } from 'react'
import { api } from '../api/client'
import type { DocumentItem, DocumentList } from '../api/types'

const ACCEPT = '.pdf,.docx,.txt,.html,.htm'
const BUSY = new Set(['PENDING', 'PROCESSING'])

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

export default function DocumentsPage() {
  const [docs, setDocs] = useState<DocumentItem[]>([])
  const [uploading, setUploading] = useState<string[]>([])
  const [error, setError] = useState<string | null>(null)
  const [dragging, setDragging] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  const load = useCallback(async () => {
    const list = await api<DocumentList>('/documents/?page_size=100')
    setDocs(list.items)
  }, [])

  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [load])

  // Poll while anything is still being processed.
  useEffect(() => {
    if (!docs.some((d) => BUSY.has(d.status))) return
    const t = setInterval(() => load().catch(() => {}), 2000)
    return () => clearInterval(t)
  }, [docs, load])

  async function upload(files: FileList | File[]) {
    setError(null)
    for (const file of Array.from(files)) {
      setUploading((u) => [...u, file.name])
      try {
        const form = new FormData()
        form.append('file', file)
        await api<DocumentItem>('/documents/upload', { method: 'POST', body: form })
      } catch (e) {
        setError(`${file.name}: ${e instanceof Error ? e.message : 'upload failed'}`)
      } finally {
        setUploading((u) => u.filter((n) => n !== file.name))
      }
      await load()
    }
  }

  async function remove(doc: DocumentItem) {
    if (!confirm(`Delete ${doc.original_filename}? It will no longer be used in answers.`)) return
    await api(`/documents/${doc.id}`, { method: 'DELETE' })
    await load()
  }

  function onDrop(e: DragEvent) {
    e.preventDefault()
    setDragging(false)
    if (e.dataTransfer.files.length) upload(e.dataTransfer.files)
  }

  return (
    <div className="page">
      <h2>Documents</h2>
      <div
        className={`dropzone ${dragging ? 'dragging' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => input.current?.click()}
      >
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          multiple
          hidden
          onChange={(e) => {
            if (e.target.files) upload(e.target.files)
            e.target.value = ''
          }}
        />
        <strong>Drop files here or click to upload</strong>
        <span className="muted">PDF, Word, TXT or HTML, up to 50 MB</span>
        {uploading.length > 0 && <span className="muted">Uploading and indexing {uploading.join(', ')}…</span>}
      </div>
      {error && <p className="error">{error}</p>}

      {docs.length === 0 ? (
        <p className="muted empty">No documents yet. Upload one to start asking questions about it.</p>
      ) : (
        <table className="doc-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Size</th>
              <th>Pages</th>
              <th>Status</th>
              <th>Uploaded</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {docs.map((d) => (
              <tr key={d.id}>
                <td>{d.original_filename}</td>
                <td>{d.document_type}</td>
                <td>{formatSize(d.file_size)}</td>
                <td>{d.page_count ?? '–'}</td>
                <td>
                  <span className={`status status-${d.status.toLowerCase()}`} title={d.error_message ?? ''}>
                    {d.status === 'PROCESSED' ? 'Ready' : d.status.charAt(0) + d.status.slice(1).toLowerCase()}
                  </span>
                </td>
                <td>{new Date(d.upload_date).toLocaleString()}</td>
                <td>
                  <button className="link danger" onClick={() => remove(d)}>
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
