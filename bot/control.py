"""Admin controls: commands queued by the portal, carried out by the bot.

The portal never talks to a broker. It only writes a row into the `commands`
table; the bot polls that table every minute (and before every trading cycle),
validates the command, applies it, and records the outcome. One process places
orders, so there is no race between the portal and the trading loop, and the
commands table doubles as the audit log. Every executed or rejected command
also sends a Telegram alert.

Persistent switches live in the kv table under "controls" and survive restarts.
Risk overrides can only make the bot more careful than the research sizing.
"""
from __future__ import annotations

ACTIONS = {
    "pause":             "Stop opening new trades (stops and exits keep working)",
    "resume":            "Allow new trades again",
    "market_off":        "Stop new trades on one market",
    "market_on":         "Allow new trades on one market",
    "close_all":         "Sell every open position now, then pause",
    "reset_kill_switch": "Clear today's daily-loss halt and restart the day from current equity",
    "set_risk":          "Change position size scale or a venue's daily loss limit",
}

SIZE_SCALE = (0.25, 1.0)          # fraction of the research sizing; never above 1
DAILY_LIMIT = (0.02, 0.10)        # daily kill-switch range a venue may be set to

DEFAULT = {"paused": False, "disabled": [], "size_scale": 1.0, "daily_limits": {}}


class Controller:
    def __init__(self, db, venues, notify=None):
        self.db = db
        self.venues = venues
        self.notify = notify or (lambda m: None)
        # remember each venue's configured risk so overrides scale from it
        self._base = {v.name: (v.risk.per_trade_pct, v.risk.daily_loss_limit_pct)
                      for v in venues}

    # ---- state --------------------------------------------------------- #
    def state(self) -> dict:
        st = dict(DEFAULT)
        st.update(self.db.get_kv("controls", {}) or {})
        return st

    def _save(self, st):
        self.db.set_kv("controls", st)

    def symbols(self) -> dict:
        return {m["symbol"]: (v, m) for v in self.venues for m in v.markets}

    def apply(self):
        """Push the saved switches into the live engines and risk managers."""
        st = self.state()
        for v in self.venues:
            base_size, base_limit = self._base[v.name]
            v.engine.paused = st["paused"]
            v.engine.disabled = set(st["disabled"])
            v.risk.per_trade_pct = base_size * st["size_scale"]
            v.risk.daily_loss_limit_pct = st["daily_limits"].get(v.name, base_limit)

    # ---- polling ------------------------------------------------------- #
    def poll(self):
        for cmd in self.db.pending_commands():
            who, action = cmd["requested_by"], cmd["action"]
            try:
                result = self._run(action, cmd["payload"])
                self.db.finish_command(cmd["id"], "done", result)
                self.notify(f"ADMIN {action} by {who}: {result}")
            except Exception as e:
                self.db.finish_command(cmd["id"], "rejected", str(e))
                self.notify(f"ADMIN {action} by {who} REJECTED: {e}")
        self.apply()

    # ---- actions ------------------------------------------------------- #
    def _run(self, action, p):
        st = self.state()
        if action == "pause":
            st["paused"] = True
            self._save(st)
            return "new trades paused"
        if action == "resume":
            st["paused"] = False
            self._save(st)
            return "new trades allowed"
        if action in ("market_off", "market_on"):
            sym = p.get("symbol")
            if sym not in self.symbols():
                raise ValueError(f"unknown market {sym!r}")
            off = set(st["disabled"])
            (off.add if action == "market_off" else off.discard)(sym)
            st["disabled"] = sorted(off)
            self._save(st)
            name = self.symbols()[sym][1]["name"]
            return f"{name} {'disabled' if action == 'market_off' else 'enabled'}"
        if action == "close_all":
            n = self._close_all()
            st["paused"] = True                     # don't buy straight back in
            self._save(st)
            return f"closed {n} position(s); new trades paused"
        if action == "reset_kill_switch":
            return self._reset(p.get("venue"))
        if action == "set_risk":
            return self._set_risk(st, p)
        raise ValueError(f"unknown action {action!r}")

    def _marks(self, venue):
        return {r["symbol"]: r["last_price"] or r["entry_price"]
                for r in self.db.positions(venue.name)}

    def _close_all(self) -> int:
        closed = 0
        for v in self.venues:
            markets = {m["symbol"]: m for m in v.markets}
            marks = self._marks(v)
            held = set(marks) | set(getattr(v.broker, "positions", {}) or {})
            for sym in held:
                m = markets.get(sym) or {"symbol": sym, "name": sym, "strategy": "manual"}
                price = marks.get(sym) or v.broker.positions[sym]["entry"]
                v.engine._do_close(m, price, "admin: close all")
                closed += 1
            v.persist()
        return closed

    def _reset(self, venue_name=None) -> str:
        done = []
        for v in self.venues:
            if venue_name and v.name != venue_name:
                continue
            equity = v.broker.equity(self._marks(v))
            v.risk.new_day(equity)                  # clears halted, new baseline
            v.persist()
            done.append(f"{v.name} from {equity:,.0f}")
        if not done:
            raise ValueError(f"unknown venue {venue_name!r}")
        return "kill switch reset: " + ", ".join(done)

    def _set_risk(self, st, p) -> str:
        msgs = []
        if "size_scale" in p:
            x = float(p["size_scale"])
            lo, hi = SIZE_SCALE
            if not lo <= x <= hi:
                raise ValueError(f"size_scale must be between {lo} and {hi}")
            st["size_scale"] = x
            msgs.append(f"size {x:.0%} of research sizing")
        for venue, pct in (p.get("daily_loss_limit_pct") or {}).items():
            if venue not in self._base:
                raise ValueError(f"unknown venue {venue!r}")
            pct = float(pct)
            lo, hi = DAILY_LIMIT
            if not lo <= pct <= hi:
                raise ValueError(f"daily limit must be between {lo:.0%} and {hi:.0%}")
            st["daily_limits"][venue] = pct
            msgs.append(f"{venue} daily limit {pct:.0%}")
        if not msgs:
            raise ValueError("nothing to change")
        self._save(st)
        return "; ".join(msgs)
