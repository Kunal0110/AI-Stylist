from types import SimpleNamespace

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from api.middleware.auth_context import AuthContextMiddleware


class _FakeAuth:
    def get_user(self, token: str):
        if token == "good-token":
            return SimpleNamespace(user=SimpleNamespace(id="u1", email="u1@test.dev"))
        raise RuntimeError("invalid token")


class _FakeSupabase:
    def __init__(self):
        self.auth = _FakeAuth()


def test_auth_context_sets_user_on_valid_bearer_token():
    app = FastAPI()
    app.state.supabase = _FakeSupabase()
    app.add_middleware(AuthContextMiddleware)

    @app.get("/whoami")
    async def whoami(req: Request):
        user = getattr(req.state, "user", None)
        return {"user_id": user["id"] if user else None}

    client = TestClient(app)
    resp = client.get("/whoami", headers={"Authorization": "Bearer good-token"})
    assert resp.status_code == 200
    assert resp.json()["user_id"] == "u1"


def test_auth_context_keeps_request_anonymous_when_token_invalid():
    app = FastAPI()
    app.state.supabase = _FakeSupabase()
    app.add_middleware(AuthContextMiddleware)

    @app.get("/whoami")
    async def whoami(req: Request):
        user = getattr(req.state, "user", None)
        return {"user_id": user["id"] if user else None}

    client = TestClient(app)
    resp = client.get("/whoami", headers={"Authorization": "Bearer bad-token"})
    assert resp.status_code == 200
    assert resp.json()["user_id"] is None

