"""Keep a copy of each original upload in S3 when S3_BUCKET is set (AWS
deploy). The local file is still written first, because text extraction
reads it; on ECS that disk is temporary, so S3 is the durable copy."""
from __future__ import annotations

import logging

from app.core.config import settings

logger = logging.getLogger(__name__)


def archive_upload(local_path: str, key: str, content_type: str | None = None) -> str | None:
    """Upload to s3://S3_BUCKET/uploads/<key>. Returns the S3 URI, or None
    when S3 is not configured. Failures are logged, not raised: the
    document is already processed and searchable."""
    if not settings.S3_BUCKET:
        return None
    try:
        import boto3

        extra = {"ContentType": content_type} if content_type else {}
        boto3.client("s3", region_name=settings.AWS_REGION).upload_file(
            local_path, settings.S3_BUCKET, f"uploads/{key}", ExtraArgs=extra or None
        )
        return f"s3://{settings.S3_BUCKET}/uploads/{key}"
    except Exception:  # noqa: BLE001 — boto raises many types
        logger.exception("S3 archive failed for %s", key)
        return None
