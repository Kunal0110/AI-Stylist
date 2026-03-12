from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.middleware.auth_context import AuthContextMiddleware
from api.routers import wardrobe


class _Result:
    def __init__(self, data):
        self.data = data


class _Query:
    def __init__(self, data):
        self._data = data

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def execute(self):
        return _Result(self._data)


class _FakeStorageBucket:
    def create_signed_url(self, path, _ttl):
        return {"signedURL": f"https://example.test/{path}"}


class _FakeStorage:
    def from_(self, _bucket):
        return _FakeStorageBucket()


class _FakeSupabase:
    def __init__(self):
        self.auth = SimpleNamespace(
            get_user=lambda token: SimpleNamespace(
                user=SimpleNamespace(id="user-1", email="u@test.dev")
            ) if token == "token-1" else (_ for _ in ()).throw(RuntimeError("invalid"))
        )
        self.storage = _FakeStorage()

    def table(self, name):
        assert name == "user_wardrobe"
        return _Query([
            {
                "id": "item-1",
                "user_id": "user-1",
                "image_url": "https://cdn.test/image.jpg",
                "mask_url": None,
                "category": "top",
                "status": "pending",
            }
        ])


def test_list_items_endpoint_returns_items_for_authenticated_user():
    app = FastAPI()
    app.state.supabase = _FakeSupabase()
    app.add_middleware(AuthContextMiddleware)
    app.include_router(wardrobe.router)

    client = TestClient(app)
    resp = client.get("/api/wardrobe/items", headers={"Authorization": "Bearer token-1"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["id"] == "item-1"

