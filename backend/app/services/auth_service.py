from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_and_update_password
from app.models.audit_log import AuditLog
from app.models.user import User, UserRole
from app.schemas.user import UserCreate


def register_user(db: Session, data: UserCreate) -> User:
    if db.query(User).filter(User.email == data.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(email=data.email, password_hash=hash_password(data.password), role=UserRole.EMPLOYEE)
    db.add(user)
    db.commit()
    db.refresh(user)
    _log(db, user.id, "USER_REGISTERED")
    return user

def login_user(db: Session, email: str, password: str) -> str:
    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    valid, new_hash = verify_and_update_password(password, user.password_hash)
    if not valid:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if new_hash:
        # Transparently upgrade old bcrypt hashes to Argon2 on login.
        user.password_hash = new_hash
    _log(db, user.id, "USER_LOGIN")
    return create_access_token({"sub": str(user.id), "role": user.role.value})

def _log(db: Session, user_id, action: str):
    db.add(AuditLog(user_id=user_id, action=action))
    db.commit()