from conftest import register_and_login


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_register_success_normalizes_email(client):
    r = client.post("/api/auth/register",
                    json={"email": "  Teacher@Example.COM ".strip(), "full_name": "  Co Lan  ", "password": "1234"})
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "teacher@example.com"
    assert body["full_name"] == "Co Lan"
    assert "hashed_password" not in body


def test_register_duplicate_email(client):
    payload = {"email": "a@example.com", "full_name": "AA", "password": "1234"}
    assert client.post("/api/auth/register", json=payload).status_code == 201
    payload["email"] = "A@EXAMPLE.com"
    r = client.post("/api/auth/register", json=payload)
    assert r.status_code == 400


def test_register_validation(client):
    r = client.post("/api/auth/register", json={"email": "bad", "full_name": "A", "password": "1"})
    assert r.status_code == 422


def test_login_json_success_and_me(client):
    headers = register_and_login(client)
    r = client.get("/api/auth/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["email"] == "teacher@example.com"


def test_login_wrong_password(client):
    register_and_login(client)
    r = client.post("/api/auth/login", json={"email": "teacher@example.com", "password": "nope"})
    assert r.status_code == 400


def test_login_unknown_email(client):
    r = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "x"})
    assert r.status_code == 400


def test_login_via_oauth2_form(client):
    """Swagger 'Authorize' sends form-data (username/password). Docstring claims it is supported."""
    register_and_login(client)
    r = client.post("/api/auth/login", data={"username": "teacher@example.com", "password": "secret123"})
    assert r.status_code == 200, r.text


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_me_with_invalid_token(client):
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401
