"""Regression: a generation charge is refunded when the job is never handed off.

Before this fix, `POST /api/v1/generate` charged the Free cap (committed on its own) and then
wrote the BYOK envelope, status and idempotency record to Redis. If any of those writes
failed, the user lost a generation and no job ran. The charge commits independently, so it
cannot roll back with the Redis writes; the route now refunds the exact rows it charged.

No live DB or Redis: the charge and the account lookup are stubbed, and Redis is fakeredis.
"""

from __future__ import annotations

import pytest

from backend.main import app
from backend.src.accounts import repo as accounts_repo
from backend.src.auth.deps import optional_user
from backend.src.auth.principal import Principal
from backend.src.billing import quota

CHARGED_IDS = [101, 102]


class _FakeAccount:
    id = "00000000-0000-0000-0000-000000000001"


class _FakeConn:
    pass


class _FakePool:
    def acquire(self):
        class _CM:
            async def __aenter__(self_inner):
                return _FakeConn()

            async def __aexit__(self_inner, *exc):
                return False

        return _CM()


@pytest.fixture
def harness(monkeypatch):
    """Authed caller, DB present, charge returns CHARGED_IDS, refunds recorded."""
    calls = {"charge": 0, "refund": []}

    async def _get_or_create(conn, **kw):
        return _FakeAccount()

    async def _charge(conn, **kw):
        calls["charge"] += 1
        return list(CHARGED_IDS)

    async def _refund(conn, *, event_ids):
        calls["refund"].append(list(event_ids))

    monkeypatch.setattr(accounts_repo, "get_or_create_account", _get_or_create)
    monkeypatch.setattr(quota, "charge_generation", _charge)
    monkeypatch.setattr(quota, "refund_generation", _refund)
    monkeypatch.setattr(app.state, "db", _FakePool(), raising=False)
    app.dependency_overrides[optional_user] = lambda: Principal(
        sub="refund-user", email="refund@x.z", issuer="test", is_super_admin=False
    )
    try:
        yield calls
    finally:
        app.dependency_overrides.pop(optional_user, None)


def _body(api_key: str) -> dict:
    import uuid

    return {
        "request_id": str(uuid.uuid4()),
        "topic": "Photosynthesis",
        "level": "student",
        "api_key": api_key,
        "provider_id": "anthropic",
    }


@pytest.mark.asyncio
async def test_success_keeps_charge(client, fake_redis, harness, known_test_api_key):
    r = await client.post("/api/v1/generate", json=_body(known_test_api_key))
    assert r.status_code == 202, r.text
    assert harness["charge"] == 1
    assert harness["refund"] == []


@pytest.mark.asyncio
async def test_redis_failure_after_charge_refunds_exact_ids(
    client, fake_redis, harness, known_test_api_key, monkeypatch
):
    async def _boom(*args, **kwargs):
        raise RuntimeError("redis unavailable")

    monkeypatch.setattr(fake_redis, "set", _boom)

    # ASGITransport re-raises app exceptions, so the original error surfaces here.
    with pytest.raises(RuntimeError, match="redis unavailable"):
        await client.post("/api/v1/generate", json=_body(known_test_api_key))

    assert harness["charge"] == 1
    assert harness["refund"] == [CHARGED_IDS], "must refund exactly the rows this request charged"


@pytest.mark.asyncio
async def test_refund_failure_still_raises_original_error(
    client, fake_redis, harness, known_test_api_key, monkeypatch
):
    async def _boom(*args, **kwargs):
        raise RuntimeError("redis unavailable")

    async def _refund_boom(conn, *, event_ids):
        raise OSError("db down during refund")

    monkeypatch.setattr(fake_redis, "set", _boom)
    monkeypatch.setattr(quota, "refund_generation", _refund_boom)

    with pytest.raises(RuntimeError, match="redis unavailable"):
        await client.post("/api/v1/generate", json=_body(known_test_api_key))


@pytest.mark.asyncio
async def test_refused_charge_is_not_refunded(
    client, fake_redis, harness, known_test_api_key, monkeypatch
):
    async def _refused(conn, **kw):
        raise quota.pro_required("Free plan is limited")

    monkeypatch.setattr(quota, "charge_generation", _refused)

    r = await client.post("/api/v1/generate", json=_body(known_test_api_key))
    assert r.status_code == 402, r.text
    assert harness["refund"] == [], "nothing was charged, so nothing is refunded"
