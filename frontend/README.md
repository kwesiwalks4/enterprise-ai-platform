# Frontend

React 19 + Vite + TypeScript. Pages: sign in / register, Documents (upload, status, delete), Chat (sessions, streamed answers with clickable citations, model picker), Agents (knowledge, report with PDF download, research) and Admin (usage and cost, users and roles, audit log; managers see usage only).

## Run in development

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173, proxies /api/v1/agents to :8001 and the rest of /api to :8000
```

Point the proxies elsewhere with `VITE_API_PROXY=http://host:port` and `VITE_AGENT_PROXY=http://host:port`.

## Run with Docker

`docker compose up --build` from the repo root serves the built app at http://localhost:3000. nginx serves the files and proxies `/api` to the backend, with buffering off so answers stream.

## Layout

- `src/api/` fetch wrapper (JWT, errors, server-sent events) and API types
- `src/auth/` sign-in state
- `src/pages/` Login, Documents, Chat, Agents, Admin
- `src/components/` layout and the cited-answer view
