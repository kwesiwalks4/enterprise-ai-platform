import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.security import get_current_user, require_role
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.user import User, UserRole
from app.schemas.user import UserOut, UserRoleUpdate

router = APIRouter()

@router.get("/me", response_model=UserOut)
def get_me(user=Depends(get_current_user), db: Session = Depends(get_db)):
    """The signed-in user's profile, read from the database (so the email
    is included and a deleted account no longer works)."""
    me = db.query(User).filter(User.id == uuid.UUID(str(user["id"]))).first()
    if me is None:
        raise HTTPException(status_code=401, detail="User no longer exists")
    return me

@router.get("/admin-only")
def admin_panel(user=Depends(require_role(UserRole.ADMIN))):
    return {"message": "Welcome, admin", "user": user}

@router.patch("/{user_id}/role", response_model=UserOut)
def change_role(
    user_id: uuid.UUID,
    data: UserRoleUpdate,
    db: Session = Depends(get_db),
    admin=Depends(require_role(UserRole.ADMIN)),
):
    """Change a user's role (ADMIN only). The new role applies from the
    user's next login, since the role is carried in the JWT."""
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if str(target.id) == str(admin["id"]) and data.role != UserRole.ADMIN:
        raise HTTPException(status_code=400, detail="Admins cannot demote themselves")

    old_role = target.role.value
    target.role = data.role
    db.add(AuditLog(
        user_id=uuid.UUID(str(admin["id"])),
        action=f"ROLE_CHANGED user={target.id} {old_role}->{data.role.value}",
    ))
    db.commit()
    db.refresh(target)
    return target
