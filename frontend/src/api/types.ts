export type Role = 'ADMIN' | 'MANAGER' | 'EMPLOYEE'

export interface User {
  id: string
  email: string
  role: Role
  created_at: string
}

export type DocumentStatus = 'PENDING' | 'PROCESSING' | 'PROCESSED' | 'FAILED'

export interface DocumentItem {
  id: string
  filename: string
  original_filename: string
  document_type: 'PDF' | 'DOCX' | 'TXT' | 'HTML'
  owner_id: string
  upload_date: string
  file_size: number
  status: DocumentStatus
  page_count: number | null
  error_message: string | null
}

export interface DocumentList {
  total: number
  page: number
  page_size: number
  items: DocumentItem[]
}

export interface Source {
  number: number
  chunk_id: string
  document_id: string
  filename: string
  chunk_index: number
  score: number
  preview: string
}

export interface ChatMessage {
  id: string
  session_id: string
  role: 'user' | 'assistant'
  content: string
  sources: Source[] | null
  provider: string | null
  model: string | null
  prompt_tokens: number | null
  completion_tokens: number | null
  cost_usd: string | null
  latency_ms: number | null
  created_at: string
}

export interface ChatSession {
  id: string
  title: string | null
  created_at: string
  updated_at: string
}

export interface ChatSessionDetail extends ChatSession {
  messages: ChatMessage[]
}

export interface ChatSessionList {
  total: number
  page: number
  page_size: number
  items: ChatSession[]
}

export interface LLMProvider {
  name: string
  description: string
  free: boolean
  configured: boolean
  default_model: string | null
  is_default: boolean
}

export interface AskOptions {
  provider?: string
  model?: string
  document_ids?: string[]
}

// --- agents (agent-service) ---

export type AgentName = 'knowledge' | 'report' | 'research'

export interface AgentSource {
  ref: string
  filename?: string | null
  document_id?: string | null
  chunk_id?: string | null
  score?: number
  title?: string
  url?: string
  preview: string
}

export interface AgentUsage {
  provider: string
  model: string
  llm_calls: number
  prompt_tokens: number
  completion_tokens: number
  latency_ms: number
}

export interface AgentResult {
  agent: AgentName
  answer?: string // knowledge
  markdown?: string // report
  title?: string // report
  summary?: string // research
  sources: AgentSource[]
  steps: string[]
  usage: AgentUsage
}

// --- admin ---

export interface UsageRow {
  source: string // "chat" or "agent:<name>"
  provider: string | null
  model: string | null
  answers: number
  llm_calls: number
  prompt_tokens: number
  completion_tokens: number
  cost_usd: number
  avg_latency_ms: number | null
}

export interface Usage {
  since: string
  answers: number
  active_users: number
  prompt_tokens: number
  completion_tokens: number
  cost_usd: number
  by_model: UsageRow[]
}

export interface AuditEntry {
  id: string
  user_id: string | null
  user_email: string | null
  action: string
  timestamp: string
}

export interface AuditPage {
  total: number
  page: number
  page_size: number
  items: AuditEntry[]
}
