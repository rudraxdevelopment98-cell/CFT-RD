"""Portal admin: who may queue commands, the 6-digit code, lockout, audit."""
import pytest
from fastapi.testclient import TestClient

from bot import totp
from bot.database import Database
from portal.app import create_app

VIEWER = ("viewer", "view-pass")
ADMIN = ("owner", "admin-pass-long")
SECRET = totp.new_secret()


@pytest.fixture
def env(tmp_path):
    path = str(tmp_path / "trading.db")
    db = Database(path)
    db.set_kv("markets", [{"venue": "paper", "name": "GOLD", "symbol": "GOLD",
                           "strategy": "trend"}])
    db.close()
    (tmp_path / "trader.log").write_text("line 1\nline 2\nBUY GOLD\n")
    t = {"now": 1_000_000.0}
    app = create_app(path, *VIEWER, admin_user=ADMIN[0], admin_password=ADMIN[1],
                     admin_totp_secret=SECRET, clock=lambda: t["now"])
    return TestClient(app), path, t


def _post(client, t, action="pause", code=None, **extra):
    code = code or totp.now_code(SECRET, t["now"])
    return client.post("/api/admin/commands", auth=ADMIN,
                       json={"action": action, "code": code, **extra})


def test_status_reports_role(env):
    c, _, _ = env
    assert c.get("/api/status", auth=VIEWER).json()["role"] == "viewer"
    s = c.get("/api/status", auth=ADMIN).json()
    assert s["role"] == "admin" and s["admin_enabled"] is True
    assert s["paused"] is False


def test_admin_can_see_everything_a_viewer_can(env):
    c, _, _ = env
    for p in ("/api/metrics", "/api/positions", "/api/trades", "/api/equity"):
        assert c.get(p, auth=ADMIN).status_code == 200


def test_viewer_cannot_use_admin_routes(env):
    c, _, t = env
    assert c.get("/api/admin/state", auth=VIEWER).status_code == 403
    assert c.get("/api/admin/logs", auth=VIEWER).status_code == 403
    r = c.post("/api/admin/commands", auth=VIEWER,
               json={"action": "pause", "code": totp.now_code(SECRET, t["now"])})
    assert r.status_code == 403


def test_valid_code_queues_a_pending_command_for_the_bot(env):
    c, path, t = env
    r = _post(c, t, "market_off", payload={"symbol": "GOLD"})
    assert r.status_code == 201 and r.json()["status"] == "pending"
    [cmd] = Database(path, readonly=True).commands()
    assert cmd["action"] == "market_off" and cmd["requested_by"] == "owner"
    assert cmd["payload"] == {"symbol": "GOLD"} and cmd["status"] == "pending"


def test_wrong_or_reused_code_is_refused(env):
    c, path, t = env
    assert _post(c, t, code="000000").status_code == 401
    good = totp.now_code(SECRET, t["now"])
    assert _post(c, t, code=good).status_code == 201
    assert _post(c, t, code=good).status_code == 401     # same code twice
    assert len(Database(path, readonly=True).commands()) == 1


def test_five_wrong_codes_lock_admin_for_ten_minutes(env):
    c, _, t = env
    for _ in range(5):
        assert _post(c, t, code="000000").status_code == 401
    assert _post(c, t).status_code == 429                # even a right code
    t["now"] += 601
    assert _post(c, t).status_code == 201


def test_close_all_needs_typed_confirmation(env):
    c, _, t = env
    assert _post(c, t, "close_all").status_code == 400
    t["now"] += 30
    assert _post(c, t, "close_all", confirm="CLOSE").status_code == 201


def test_unknown_action_rejected(env):
    c, _, t = env
    assert _post(c, t, "withdraw_funds").status_code == 400


def test_admin_state_and_logs(env):
    c, _, t = env
    _post(c, t, "pause")
    s = c.get("/api/admin/state", auth=ADMIN).json()
    assert s["controls"]["paused"] is False              # bot hasn't applied it yet
    assert s["commands"][0]["action"] == "pause"
    assert s["venues"] == ["paper"] and "close_all" in s["actions"]
    logs = c.get("/api/admin/logs?lines=2", auth=ADMIN).json()["lines"]
    assert logs == ["line 2", "BUY GOLD"]


def test_admin_off_when_not_configured(tmp_path):
    c = TestClient(create_app(str(tmp_path / "x.db"), *VIEWER))
    assert c.get("/api/status", auth=VIEWER).json()["admin_enabled"] is False
    assert c.get("/api/admin/state", auth=VIEWER).status_code == 404
    assert c.get("/api/status", auth=ADMIN).status_code == 401


def test_admin_and_viewer_names_must_differ(tmp_path):
    with pytest.raises(RuntimeError):
        create_app(str(tmp_path / "x.db"), "same", "p1", admin_user="same",
                   admin_password="p2", admin_totp_secret=SECRET)
