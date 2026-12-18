"""The agent service trusts the backend's JWTs (same SECRET_KEY) and passes
the caller's token on to the backend, so document access rules are enforced
in one place: the backend's owner filter."""

from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

bearer = HTTPBearer()


@dataclass(frozen=True)
class Caller:
    id: str
    role: str
    token: str


def current_caller(credentials: HTTPAuthorizationCredentials = Depends(bearer)) -> Caller:
    try:
        payload = jwt.decode(credentials.credentials, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return Caller(id=payload["sub"], role=payload["role"], token=credentials.credentials)
    except (jwt.InvalidTokenError, KeyError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from None
