import uuid

import pytest

from app.core.security import hash_password
from app.models import AdminUser
from tests.helpers import API

FAKE = uuid.uuid4()

# (role, method, url, body, expected status). Allowed roles hit a fake id and get 404,
# which proves the permission check passed; forbidden roles get 403 before any lookup.
MATRIX = [
    ("support", "GET", "/admin/orders", None, 200),
    ("support", "POST", "/admin/categories", {"name": "x"}, 403),
    ("support", "GET", "/admin/payments", None, 403),
    ("support", "GET", "/admin/wallet-deposits", None, 403),
    ("support", "GET", "/admin/wallet-summary", None, 403),
    ("support", "GET", "/admin/wallet-customers", None, 403),
    ("admin", "GET", "/admin/wallet-deposits", None, 200),
    ("admin", "GET", "/admin/wallet-summary", None, 200),
    ("admin", "GET", "/admin/wallet-customers", None, 200),
    ("admin", "POST", f"/admin/wallet-deposits/{FAKE}/approve", {}, 404),
    ("anonymous", "GET", "/admin/wallet-deposits", None, 401),
    ("anonymous", "GET", "/admin/wallet-summary", None, 401),
    ("anonymous", "GET", "/admin/wallet-customers", None, 401),
    ("support", "POST", "/admin/devices", {"name": "x"}, 403),
    ("support", "GET", "/admin/users", None, 403),
    ("admin", "POST", "/admin/categories", {"name": "x"}, 201),
    ("admin", "GET", "/admin/payments", None, 200),
    ("admin", "POST", f"/admin/payments/{FAKE}/approve", {}, 404),
    ("admin", "POST", "/admin/devices", {"name": "x"}, 403),
    ("admin", "GET", "/admin/receiving-accounts", None, 403),
    ("admin", "GET", "/admin/users", None, 403),
    ("super", "GET", "/admin/users", None, 200),
    ("super", "GET", "/admin/receiving-accounts", None, 200),
    ("anonymous", "GET", "/admin/orders", None, 401),
    ("anonymous", "GET", "/admin/payments", None, 401),
    ("anonymous", "POST", "/admin/categories", {"name": "x"}, 401),
]


@pytest.mark.parametrize("role,method,url,body,expected", MATRIX)
async def test_permission_matrix(client, super_h, admin_h, support_h, role, method, url, body, expected):
    headers = {"super": super_h, "admin": admin_h, "support": support_h, "anonymous": {}}[role]
    r = await client.request(method, f"{API}{url}", json=body, headers=headers)
    assert r.status_code == expected, r.text


async def test_login_paths(client, db):
    db.add(
        AdminUser(
            email="boss@test.local",
            full_name="Boss",
            password_hash=hash_password("correct-horse-battery"),
            role="super_admin",
        )
    )
    await db.commit()

    bad = await client.post(f"{API}/auth/login", data={"username": "boss@test.local", "password": "wrong-password"})
    assert bad.status_code == 401
    unknown = await client.post(f"{API}/auth/login", data={"username": "nobody@test.local", "password": "whatever-123"})
    assert unknown.status_code == 401
    assert bad.json()["detail"] == unknown.json()["detail"]  # no user enumeration

    ok = await client.post(f"{API}/auth/login", data={"username": "boss@test.local", "password": "correct-horse-battery"})
    assert ok.status_code == 200
    me = await client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {ok.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["role"] == "super_admin"


async def test_garbage_and_missing_tokens_are_rejected(client):
    assert (await client.get(f"{API}/auth/me")).status_code == 401
    assert (await client.get(f"{API}/auth/me", headers={"Authorization": "Bearer garbage"})).status_code == 401


async def test_deactivated_admin_loses_access_immediately(client, super_h, admin_h):
    users = (await client.get(f"{API}/admin/users", headers=super_h)).json()
    target = next(u for u in users if u["role"] == "admin")
    r = await client.patch(f"{API}/admin/users/{target['id']}", json={"is_active": False}, headers=super_h)
    assert r.status_code == 200
    assert (await client.get(f"{API}/auth/me", headers=admin_h)).status_code == 401


async def test_admin_cannot_change_own_role_or_status(client, super_h):
    me = (await client.get(f"{API}/auth/me", headers=super_h)).json()
    assert (await client.patch(f"{API}/admin/users/{me['id']}", json={"role": "support"}, headers=super_h)).status_code == 400
    assert (await client.patch(f"{API}/admin/users/{me['id']}", json={"is_active": False}, headers=super_h)).status_code == 400
