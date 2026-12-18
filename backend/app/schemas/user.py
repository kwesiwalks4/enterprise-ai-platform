from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr

from app.models.user import UserRole


class UserCreate(BaseModel):
    # Public self-registration: no role field. New users are always EMPLOYEE;
    # only an ADMIN can change a role (PATCH /api/v1/users/{user_id}/role).
    email: EmailStr
    password: str

class UserRoleUpdate(BaseModel):
    role: UserRole

class UserOut(BaseModel):
    id: UUID
    email: str
    role: UserRole
    created_at: datetime

    model_config = {"from_attributes": True}
