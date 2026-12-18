import bcrypt

from app.models.user import User, UserRole


def test_register_ignores_requested_role(client):
    r = client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": "pw-123456", "role": "ADMIN"})
    assert r.status_code == 201
    assert r.json()["role"] == "EMPLOYEE"


def test_duplicate_email_rejected(client, alice):
    r = client.post("/api/v1/auth/register", json={"email": "alice@example.com", "password": "pw-123456"})
    assert r.status_code == 400


def test_invalid_email_rejected(client):
    assert client.post("/api/v1/auth/register", json={"email": "nope", "password": "pw-123456"}).status_code == 422


def test_new_passwords_use_argon2(alice, db):
    assert db.query(User).filter_by(email="alice@example.com").one().password_hash.startswith("$argon2")


def test_wrong_password_and_unknown_user(client, alice):
    assert client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "bad"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "x"}).status_code == 401


def test_me_returns_profile(client, alice):
    me = client.get("/api/v1/users/me", headers=alice).json()
    assert me["email"] == "alice@example.com" and me["role"] == "EMPLOYEE"


def test_bad_tokens_rejected(client, alice):
    assert client.get("/api/v1/users/me").status_code in (401, 403)
    tampered = {"Authorization": alice["Authorization"] + "x"}
    assert client.get("/api/v1/users/me", headers=tampered).status_code == 401


def test_legacy_bcrypt_password_still_works_and_is_upgraded(client, db, login):
    legacy = bcrypt.hashpw(b"old-pass-123", bcrypt.gensalt()).decode()
    db.add(User(email="legacy@example.com", password_hash=legacy, role=UserRole.MANAGER))
    db.commit()
    headers = login("legacy@example.com", "old-pass-123")
    assert client.get("/api/v1/users/me", headers=headers).json()["role"] == "MANAGER"
    db.expire_all()
    assert db.query(User).filter_by(email="legacy@example.com").one().password_hash.startswith("$argon2")
