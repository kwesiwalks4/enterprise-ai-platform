from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints import admin, auth, chat, documents, embeddings, usage, users
from app.core import metrics
from app.core.config import settings
from app.db import base  # noqa: F401 — registers all models

# The schema is owned by Alembic: run `alembic upgrade head` before starting
# the app (the Docker image does this on start). No create_all() here, so the
# database and the migration history cannot drift apart.

app = FastAPI(
    title="Enterprise AI Platform",
    description="Knowledge & Automation Platform API",
    version="1.0.0",
    docs_url="/docs",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1/auth", tags=["Authentication"])
app.include_router(users.router, prefix="/api/v1/users", tags=["Users"])
app.include_router(documents.router, prefix="/api/v1/documents", tags=["Documents"])
app.include_router(embeddings.router, prefix="/api/v1/embeddings", tags=["Embeddings"])
app.include_router(chat.router, prefix="/api/v1/chat", tags=["Chat"])
app.include_router(admin.router, prefix="/api/v1/admin", tags=["Admin"])
app.include_router(usage.router, prefix="/api/v1/usage", tags=["Admin"])

# Prometheus: /metrics (not proxied by the frontend; scraped on the internal network)
metrics.install(app)

@app.get("/", tags=["Root"])
def root():
    return {"message": "Enterprise AI Platform API"}

@app.get("/health", tags=["Root"])
def health():
    return {"status": "healthy"}