import sys

from app.models.audit_log import AuditLog
from app.models.user import User


def _id(db, email):
    return db.query(User).filter_by(email=email).one().id


def test_admin_route_needs_admin(client, alice, admin):
    assert client.get("/api/v1/users/admin-only", headers=alice).status_code == 403
    assert client.get("/api/v1/users/admin-only", headers=admin).status_code == 200


def test_admin_changes_role_and_it_is_audited(client, db, alice, admin):
    uid = _id(db, "alice@example.com")
    assert client.patch(f"/api/v1/users/{uid}/role", json={"role": "MANAGER"}, headers=alice).status_code == 403
    r = client.patch(f"/api/v1/users/{uid}/role", json={"role": "MANAGER"}, headers=admin)
    assert r.status_code == 200 and r.json()["role"] == "MANAGER"
    assert db.query(AuditLog).filter(AuditLog.action.like("ROLE_CHANGED%")).count() == 1


def test_admin_cannot_demote_self(client, db, admin):
    uid = _id(db, "admin@example.com")
    assert client.patch(f"/api/v1/users/{uid}/role", json={"role": "EMPLOYEE"}, headers=admin).status_code == 400


def test_role_change_unknown_user(client, admin):
    r = client.patch("/api/v1/users/00000000-0000-0000-0000-000000000000/role", json={"role": "MANAGER"}, headers=admin)
    assert r.status_code == 404


def test_create_admin_script(client, db, monkeypatch, login):
    from app.scripts import create_admin

    monkeypatch.setattr(create_admin, "getpass", lambda prompt="": "admin-pass-1")
    monkeypatch.setattr(sys, "argv", ["create_admin", "Boss@Example.com"])
    create_admin.main()
    headers = login("boss@example.com", "admin-pass-1")
    assert client.get("/api/v1/users/admin-only", headers=headers).status_code == 200
