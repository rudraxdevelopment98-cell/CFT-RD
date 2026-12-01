"""Monitoring + admin portal (FastAPI).

Runs next to the bot and reads the same trading.db, opened in SQLite read-only
mode for every view. Every route, the page included, needs HTTP Basic auth.

Two logins:
  viewer  PORTAL_USER / PORTAL_PASSWORD          sees everything, changes nothing
  admin   PORTAL_ADMIN_USER / PORTAL_ADMIN_PASSWORD (+ PORTAL_ADMIN_TOTP)
          also sees logs and the audit trail, and may queue admin commands.

Admin commands are NOT carried out here. POST /api/admin/commands only adds a
row to the `commands` table, after checking a fresh 6-digit authenticator code
(each code works once; 5 wrong codes lock admin out for 10 minutes). The bot
picks the row up within a minute, validates it again and applies it
(bot/control.py). The portal never talks to a broker. Admin is off unless all
three admin settings are present (run `python -m tools.admin_setup`).

Basic auth sends the password with every request, so the portal binds to
127.0.0.1 by default. Reach it remotely through Tailscale (docs/REMOTE_ACCESS.md)
or an SSH tunnel, never by exposing the port to the internet.
"""
from __future__ import annotations

import os
import secrets
import time
from collections import deque
from datetime import datetime, timezone

from fastapi import Body, Depends, FastAPI, HTTPException, Query, status
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from bot import totp
from bot.control import ACTIONS, DAILY_LIMIT, SIZE_SCALE
from bot.database import Database

LOCKOUT_FAILS = 5                 # wrong admin codes ...
LOCKOUT_WINDOW = 600              # ... within this many seconds lock admin out

STATIC = os.path.join(os.path.dirname(__file__), "static")


def _age_seconds(ts: str | None) -> float | None:
    if not ts:
        return None
    return (datetime.now(timezone.utc) - datetime.fromisoformat(ts)).total_seconds()


def _max_drawdown(values: list[float]) -> float | None:
    if not values:
        return None
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, v / peak - 1)
    return worst


def _match(creds: HTTPBasicCredentials, user: str, password: str) -> bool:
    ok_user = secrets.compare_digest(creds.username.encode(), user.encode())
    ok_pass = secrets.compare_digest(creds.password.encode(), password.encode())
    return ok_user and ok_pass


def create_app(db_path: str | None = None, user: str | None = None,
               password: str | None = None, stale_after_s: float = 180,
               admin_user: str | None = None, admin_password: str | None = None,
               admin_totp_secret: str | None = None, log_path: str | None = None,
               clock=time.time) -> FastAPI:
    data_dir = os.getenv("TRADER_DATA_DIR", ".")
    db_path = db_path or os.path.join(data_dir, "trading.db")
    log_path = log_path or os.path.join(os.path.dirname(db_path) or ".", "trader.log")
    user = user or os.getenv("PORTAL_USER", "viewer")
    password = password or os.getenv("PORTAL_PASSWORD")
    if not password:
        raise RuntimeError("Set PORTAL_PASSWORD before starting the portal.")
    admin_user = admin_user or os.getenv("PORTAL_ADMIN_USER", "owner")
    admin_password = admin_password or os.getenv("PORTAL_ADMIN_PASSWORD")
    admin_totp_secret = admin_totp_secret or os.getenv("PORTAL_ADMIN_TOTP")
    admin_enabled = bool(admin_password and admin_totp_secret)
    if admin_enabled and admin_user == user:
        raise RuntimeError("Use a different username for admin and viewer.")

    basic = HTTPBasic()
    failures: deque = deque()                       # times of wrong admin codes
    used = {"counter": None}                        # last accepted code step

    def auth(creds: HTTPBasicCredentials = Depends(basic)) -> dict:
        if admin_enabled and _match(creds, admin_user, admin_password):
            return {"user": creds.username, "role": "admin"}
        if _match(creds, user, password):
            return {"user": creds.username, "role": "viewer"}
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password",
                            headers={"WWW-Authenticate": "Basic"})

    def admin(who: dict = Depends(auth)) -> dict:
        if not admin_enabled:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin is not set up.")
        if who["role"] != "admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Sign in as admin for this.")
        return who

    def check_code(code: str):
        now = clock()
        while failures and now - failures[0] > LOCKOUT_WINDOW:
            failures.popleft()
        if len(failures) >= LOCKOUT_FAILS:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                "Too many wrong codes. Admin is locked for 10 minutes.")
        step = totp.verify(admin_totp_secret, code, t=now)
        if step is None or (used["counter"] is not None and step <= used["counter"]):
            failures.append(now)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED,
                                "Wrong or already-used authenticator code.")
        used["counter"] = step

    app = FastAPI(title="Trading Bot Portal", docs_url=None, redoc_url=None,
                  openapi_url=None, dependencies=[Depends(auth)])

    def db() -> Database | None:
        if not os.path.exists(db_path):
            return None
        return Database(db_path, readonly=True)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(os.path.join(STATIC, "index.html"))

    @app.get("/api/status")
    def api_status(who: str = Depends(auth)):
        d = db()
        if d is None:
            return {"online": False, "state": "no-data", "mode": None,
                    "user": who["user"], "role": who["role"],
                    "admin_enabled": admin_enabled,
                    "message": "Bot has not written any data yet."}
        try:
            hb = d.last_heartbeat()
            run = d.get_kv("run", {}) or {}
            err = d.last_error()
            controls = d.get_kv("controls", {}) or {}
        finally:
            d.close()
        age = _age_seconds(hb["timestamp"]) if hb else None
        online = bool(hb) and hb["status"] != "stopped" and age is not None \
            and age < max(stale_after_s, 0)
        return {
            "online": online,
            "state": hb["status"] if hb else "no-heartbeat",
            "last_heartbeat": hb["timestamp"] if hb else None,
            "seconds_since_heartbeat": round(age) if age is not None else None,
            "uptime_seconds": round(hb["uptime_seconds"]) if hb else None,
            "mode": run.get("mode"),
            "started_at": run.get("started_at"),
            "last_error": err["error_message"] if err else None,
            "last_error_at": err["timestamp"] if err else None,
            "user": who["user"],
            "role": who["role"],
            "admin_enabled": admin_enabled,
            "paused": bool(controls.get("paused")),
            "disabled_markets": controls.get("disabled", []),
        }

    @app.get("/api/metrics")
    def api_metrics():
        d = db()
        if d is None:
            return {"total_equity": None, "today_pnl": None, "win_rate": None,
                    "max_drawdown": None, "trades": 0, "realized_pnl": 0, "fees": 0}
        try:
            series = d.equity_series(limit=100_000)
            stats = d.trade_stats()
        finally:
            d.close()
        values = [r["equity"] for r in series]
        today = datetime.now(timezone.utc).date().isoformat()
        todays = [r["equity"] for r in series if r["timestamp"][:10] == today]
        before = [r["equity"] for r in series if r["timestamp"][:10] < today]
        base = before[-1] if before else (todays[0] if todays else None)
        return {
            "total_equity": values[-1] if values else None,
            "today_pnl": (values[-1] - base) if values and base is not None else None,
            "win_rate": stats["win_rate"],
            "max_drawdown": _max_drawdown(values),
            "trades": stats["trades"],
            "realized_pnl": stats["realized_pnl"],
            "fees": stats["fees"],
        }

    @app.get("/api/equity")
    def api_equity(limit: int = Query(500, ge=1, le=10_000)):
        d = db()
        if d is None:
            return []
        try:
            return d.equity_series(limit=limit)
        finally:
            d.close()

    @app.get("/api/positions")
    def api_positions():
        """Every configured market with its strategy, plus the open position
        (if any) and its live P&L. Flat markets are listed too."""
        d = db()
        if d is None:
            return []
        try:
            markets = d.get_kv("markets", []) or []
            open_pos = {p["symbol"]: p for p in d.positions()}
        finally:
            d.close()
        rows, seen = [], set()
        for m in markets:
            rows.append(_row(m, open_pos.get(m["symbol"])))
            seen.add(m["symbol"])
        for sym, p in open_pos.items():           # positions for unlisted markets
            if sym not in seen:
                rows.append(_row({"venue": p["venue"], "name": p["market"],
                                  "symbol": sym, "strategy": p["strategy"]}, p))
        return rows

    @app.get("/api/trades")
    def api_trades(limit: int = Query(50, ge=1, le=1000)):
        d = db()
        if d is None:
            return []
        try:
            return d.trades(limit=limit)
        finally:
            d.close()

    # ---- admin --------------------------------------------------------- #
    @app.get("/api/admin/state")
    def admin_state(who: dict = Depends(admin)):
        d = db()
        if d is None:
            return {"controls": None, "markets": [], "venues": [], "commands": [],
                    "actions": ACTIONS, "limits": _limits()}
        try:
            controls = d.get_kv("controls", {}) or {}
            markets = d.get_kv("markets", []) or []
            cmds = d.commands(limit=25)
        finally:
            d.close()
        return {"controls": {"paused": False, "disabled": [], "size_scale": 1.0,
                             "daily_limits": {}, **controls},
                "markets": markets,
                "venues": sorted({m["venue"] for m in markets}),
                "commands": cmds, "actions": ACTIONS, "limits": _limits()}

    @app.post("/api/admin/commands", status_code=status.HTTP_201_CREATED)
    def admin_command(body: dict = Body(...), who: dict = Depends(admin)):
        check_code(str(body.get("code", "")))
        action = body.get("action")
        if action not in ACTIONS:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown action {action!r}.")
        payload = body.get("payload") or {}
        if not isinstance(payload, dict):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "payload must be an object")
        if action == "close_all" and body.get("confirm") != "CLOSE":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Type CLOSE to confirm.")
        if not os.path.exists(db_path):
            raise HTTPException(status.HTTP_409_CONFLICT, "Bot has not started yet.")
        d = Database(db_path)                       # the one write the portal makes
        try:
            cid = d.add_command(action, payload, who["user"])
        finally:
            d.close()
        return {"id": cid, "status": "pending",
                "message": "Queued. The bot applies it within about a minute."}

    @app.get("/api/admin/logs")
    def admin_logs(lines: int = Query(200, ge=1, le=2000), who: dict = Depends(admin)):
        if not os.path.exists(log_path):
            return {"lines": []}
        with open(log_path, errors="replace") as f:
            tail = deque(f, maxlen=lines)
        return {"lines": [l.rstrip("\n") for l in tail]}

    return app


def _limits() -> dict:
    return {"size_scale": list(SIZE_SCALE), "daily_loss_limit_pct": list(DAILY_LIMIT)}


def _row(market: dict, pos: dict | None) -> dict:
    row = {"venue": market.get("venue"), "market": market.get("name"),
           "symbol": market.get("symbol"), "strategy": market.get("strategy"),
           "status": "open" if pos else "flat", "size": None, "entry_price": None,
           "last_price": None, "stop_loss": None, "pnl": None, "pnl_pct": None,
           "entry_time": None}
    if pos:
        last = pos["last_price"] or pos["entry_price"]
        row.update(size=pos["size"], entry_price=pos["entry_price"], last_price=last,
                   stop_loss=pos["stop_loss"], entry_time=pos["entry_time"],
                   pnl=last * pos["size"] - (pos["cost"] or pos["entry_price"] * pos["size"]),
                   pnl_pct=last / pos["entry_price"] - 1 if pos["entry_price"] else None)
    return row
