# Database Design — Enterprise AI Knowledge & Automation Platform

## 1. Overview

The platform uses **PostgreSQL** as its relational store, accessed via **SQLAlchemy 2.1**
and versioned with **Alembic** migrations. The relational database holds users, audit
logs, and document metadata (including per-chunk records). The raw vector embeddings
themselves live in the **Qdrant** vector database; the `document_chunks` table stores a
reference (`vector_id`) that links each chunk to its vector in Qdrant.

- **Primary keys:** UUID v4 (`uuid` type).
- **Timestamps:** `TIMESTAMPTZ`, server-defaulted to `now()`.
- **Naming:** snake_case tables and columns.

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    USERS ||--o{ AUDIT_LOGS : "generates"
    USERS ||--o{ DOCUMENTS : "owns"
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : "contains"

    USERS {
        uuid id PK
        string email UK
        string password_hash
        enum role
        timestamptz created_at
    }

    AUDIT_LOGS {
        uuid id PK
        uuid user_id FK
        string action
        timestamptz timestamp
    }

    DOCUMENTS {
        uuid id PK
        uuid owner_id FK
        string filename
        string content_type
        bigint size_bytes
        enum status
        int chunk_count
        timestamptz created_at
        timestamptz updated_at
    }

    DOCUMENT_CHUNKS {
        uuid id PK
        uuid document_id FK
        int chunk_index
        text content
        string vector_id
        jsonb metadata
        timestamptz created_at
    }
```

## 3. Tables

### 3.1 `users`

Stores platform accounts and their role for RBAC.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PK, default `uuid4` | Unique user identifier. |
| email | VARCHAR | NOT NULL, UNIQUE, indexed | Login identifier. |
| password_hash | VARCHAR | NOT NULL | bcrypt hash of the password. |
| role | ENUM(`ADMIN`,`MANAGER`,`EMPLOYEE`) | NOT NULL, default `EMPLOYEE` | RBAC role. |
| created_at | TIMESTAMPTZ | server default `now()` | Account creation time. |

**Indexes:** PK on `id`; unique index on `email`.

### 3.2 `audit_logs`

Append-only record of security-relevant actions for governance.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PK, default `uuid4` | Log entry identifier. |
| user_id | UUID | FK → `users.id`, NULLABLE | Actor (nullable for system/anonymous events). |
| action | VARCHAR | NOT NULL | Action name (e.g. `LOGIN`, `REGISTER`, `DOCUMENT_UPLOAD`). |
| timestamp | TIMESTAMPTZ | server default `now()` | When the action occurred. |

**Indexes:** PK on `id`; recommended index on `user_id` and `timestamp` for querying.
**Relationships:** `user_id` → `users.id` (`ON DELETE SET NULL` recommended to preserve history).

### 3.3 `documents`

*Phase 3.* Metadata for each uploaded document and its processing lifecycle.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PK, default `uuid4` | Document identifier. |
| owner_id | UUID | FK → `users.id`, NOT NULL | Uploading user. |
| filename | VARCHAR | NOT NULL | Original file name. |
| content_type | VARCHAR | NOT NULL | MIME type (e.g. `application/pdf`). |
| size_bytes | BIGINT | NOT NULL | File size in bytes. |
| status | ENUM(`PENDING`,`PROCESSING`,`INDEXED`,`FAILED`) | NOT NULL, default `PENDING` | Ingestion status. |
| chunk_count | INTEGER | NOT NULL, default `0` | Number of chunks produced. |
| created_at | TIMESTAMPTZ | server default `now()` | Upload time. |
| updated_at | TIMESTAMPTZ | server default `now()`, on update `now()` | Last status change. |

**Indexes:** PK on `id`; index on `owner_id`; index on `status`.
**Relationships:** `owner_id` → `users.id` (`ON DELETE CASCADE`).

### 3.4 `document_chunks`

*Phase 3/4.* One row per text chunk; links to its embedding vector in Qdrant.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PK, default `uuid4` | Chunk identifier. |
| document_id | UUID | FK → `documents.id`, NOT NULL | Parent document. |
| chunk_index | INTEGER | NOT NULL | Ordinal position within the document. |
| content | TEXT | NOT NULL | Raw chunk text. |
| vector_id | VARCHAR | NULLABLE, indexed | ID of the vector in Qdrant (`NULL` until indexed). |
| metadata | JSONB | NULLABLE | Page numbers, headings, and other extraction metadata. |
| created_at | TIMESTAMPTZ | server default `now()` | Creation time. |

**Indexes:** PK on `id`; index on `document_id`; unique composite index on
`(document_id, chunk_index)`; index on `vector_id`.
**Relationships:** `document_id` → `documents.id` (`ON DELETE CASCADE`).

## 4. Relationships Summary

| Parent | Child | Cardinality | On Delete |
|--------|-------|-------------|-----------|
| users | audit_logs | 1 → many | SET NULL |
| users | documents | 1 → many | CASCADE |
| documents | document_chunks | 1 → many | CASCADE |

## 5. Vector Store Linkage (Qdrant)

Embeddings are stored in a Qdrant collection (e.g. `document_chunks`), keyed by the same
identifier saved in `document_chunks.vector_id`. Each Qdrant point payload carries
`document_id`, `chunk_id`, and `owner_id` to support filtered, access-controlled search.
This separation keeps the relational database lean while enabling high-performance ANN
retrieval.

## 6. Migration Strategy

- Schema changes are managed exclusively through **Alembic** (`alembic revision
  --autogenerate` → review → `alembic upgrade head`).
- The legacy `Base.metadata.create_all()` call is retained only for quick local bootstrap
  and will be superseded by migrations in production.
- The initial migration captures the `users` and `audit_logs` tables; `documents` and
  `document_chunks` are introduced in the Phase 3 migration.

## Chat history

**chat_sessions**: `id` (UUID PK), `user_id` (FK users, cascade), `title` (≤200), `created_at`, `updated_at` (bumped on each new message).

**messages**: `id` (UUID PK), `session_id` (FK chat_sessions, cascade), `role` (`user` | `assistant`), `content`, `sources` (JSONB: document_id, chunk_id, filename, chunk_index, score), `provider`, `model`, `prompt_tokens`, `completion_tokens`, `cost_usd` (numeric 12,6), `latency_ms`, `created_at`. Index on `(session_id, created_at)`.

The per-message token, cost and latency columns are filled by the RAG step and shown in the chat UI. Cost reports read the `llm_usage` ledger below instead, because deleting a chat deletes its messages.

## Usage and cost ledger

**llm_usage** (migration `f6a7b8c9d0e1`): one row per chat answer or agent run.
`id` (UUID PK), `user_id` (FK users, `SET NULL` on delete), `source` (`chat` or `agent:<name>`), `provider`, `model`, `llm_calls`, `prompt_tokens`, `completion_tokens`, `cost_usd` (numeric 12,6, from `app/llm/pricing.py`; 0 for free tiers, null for unknown models), `latency_ms`, `created_at` (indexed).

- Chat answers are written by the RAG chain in the same transaction as the message.
- Agent runs are reported by the agent service through `POST /api/v1/usage` with the caller's token, so a user can only add rows for themselves, and the cost is computed on the server.
- The migration backfills the ledger from existing assistant messages.
- `GET /api/v1/admin/usage` aggregates it by source, provider and model.

Rows survive chat deletion on purpose: usage is a billing record, not chat content. They hold no question or answer text.

## Audit actions

`audit_logs.action` is a short string that starts with a verb: `USER_REGISTERED`, `USER_LOGIN`, `ROLE_CHANGED`, `DOCUMENT_UPLOADED`, `DOCUMENT_DELETED`, `CHAT_SESSION_CREATED`, `CHAT_SESSION_DELETED`, `RAG_QUERY` (with provider, model and the ids of the documents used). `GET /api/v1/admin/audit-logs?action=RAG_QUERY` filters by prefix.
