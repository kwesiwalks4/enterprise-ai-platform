"""Create the first ADMIN user, or promote an existing user to ADMIN.

Public registration always creates EMPLOYEE accounts, so the first admin is
bootstrapped from the command line:

    docker compose exec backend python -m app.scripts.create_admin admin@example.com

The password is prompted for (never passed on the command line).
"""
import sys
from getpass import getpass

from app.core.security import hash_password
from app.db import base  # noqa: F401 — registers all models
from app.db.session import SessionLocal
from app.models.audit_log import AuditLog
from app.models.user import User, UserRole


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: python -m app.scripts.create_admin <email>")
    email = sys.argv[1].strip().lower()

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            password = getpass("Password for new admin: ")
            if len(password) < 8:
                sys.exit("Password must be at least 8 characters")
            user = User(email=email, password_hash=hash_password(password), role=UserRole.ADMIN)
            db.add(user)
            db.flush()
            action = "ADMIN_CREATED_CLI"
        else:
            user.role = UserRole.ADMIN
            action = "ADMIN_PROMOTED_CLI"
        db.add(AuditLog(user_id=user.id, action=action))
        db.commit()
        print(f"{email} is now an ADMIN")
    finally:
        db.close()


if __name__ == "__main__":
    main()
