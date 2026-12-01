"""Admin commands: validated, applied by the bot, audited, never a broker
call from the portal side."""
import pytest

from bot import strategies
from bot.brokers import PaperBroker
from bot.control import Controller
from bot.database import Database
from bot.live import LiveTrader, Venue
from bot.risk import RiskManager
from bot.totp import code_at, new_secret, now_code, provisioning_uri, verify
from conftest import ohlcv

GOLD = {"name": "GOLD", "symbol": "GOLD", "strategy": "script"}
OIL = {"name": "OIL", "symbol": "OIL", "strategy": "script"}


@pytest.fixture
def script():
    plan = {"sig": None}
    strategies.REGISTRY["script"] = lambda df: (plan["sig"], 0.05)
    yield plan
    strategies.REGISTRY.pop("script", None)


@pytest.fixture
def setup(tmp_path, script):
    db = Database(str(tmp_path / "t.db"))
    risk = RiskManager(per_trade_pct=0.5, daily_loss_limit_pct=0.05, max_open=2)
    risk.new_day(10_000)
    notes = []
    v = Venue("paper", PaperBroker(cash=10_000), risk, [GOLD, OIL],
              fetch=lambda m: ohlcv([100] * 30), db=db, notify=notes.append,
              retry_sleep=lambda s: None)
    ctl = Controller(db, [v], notify=notes.append)
    return db, v, ctl, notes, script


def _cmd(db, ctl, action, **payload):
    db.add_command(action, payload, "owner")
    ctl.poll()
    return db.commands(1)[0]


def test_pause_blocks_new_trades_but_stops_still_fire(setup):
    db, v, ctl, notes, plan = setup
    plan["sig"] = "enter"
    v.tick()                                            # opens GOLD + OIL, stop 95
    assert set(v.broker.positions) == {"GOLD", "OIL"}
    v.broker.close("OIL", 100)
    db.close_position(venue="paper", symbol="OIL", exit_price=100, reason="test")
    v.engine.stops.pop("OIL")

    assert _cmd(db, ctl, "pause")["status"] == "done"
    v.tick()
    assert "OIL" not in v.broker.positions              # paused: no new entry
    v.fetch = lambda m: ohlcv([100] * 29 + [90, 90])    # last closed bar 90 < stop
    v.tick()
    assert "GOLD" not in v.broker.positions             # stop still enforced
    assert any(n.startswith("ADMIN pause by owner") for n in notes)


def test_market_off_only_blocks_that_market(setup):
    db, v, ctl, notes, plan = setup
    assert _cmd(db, ctl, "market_off", symbol="OIL")["result"] == "OIL disabled"
    plan["sig"] = "enter"
    v.tick()
    assert set(v.broker.positions) == {"GOLD"}
    _cmd(db, ctl, "market_on", symbol="OIL")
    v.tick()
    assert set(v.broker.positions) == {"GOLD", "OIL"}


def test_close_all_sells_everything_records_trades_and_pauses(setup):
    db, v, ctl, notes, plan = setup
    plan["sig"] = "enter"
    v.tick()
    c = _cmd(db, ctl, "close_all")
    assert c["status"] == "done" and c["result"].startswith("closed 2")
    assert v.broker.positions == {} and db.positions() == []
    assert {t["reason"] for t in db.trades()} == {"admin: close all"}
    assert ctl.state()["paused"] is True


def test_reset_kill_switch(setup):
    db, v, ctl, notes, plan = setup
    v.risk.halted = True
    c = _cmd(db, ctl, "reset_kill_switch")
    assert c["status"] == "done" and v.risk.halted is False
    assert v.risk.day_start_equity == 10_000


def test_set_risk_within_limits_and_survives_restart(setup):
    db, v, ctl, notes, plan = setup
    c = _cmd(db, ctl, "set_risk", size_scale=0.5,
             daily_loss_limit_pct={"paper": 0.03})
    assert c["status"] == "done"
    assert v.risk.per_trade_pct == pytest.approx(0.25)
    assert v.risk.daily_loss_limit_pct == pytest.approx(0.03)
    # a fresh controller (bot restart) re-applies the saved overrides
    v.risk.per_trade_pct, v.risk.daily_loss_limit_pct = 0.5, 0.05
    Controller(db, [v]).apply()
    assert v.risk.per_trade_pct == pytest.approx(0.25)


@pytest.mark.parametrize("action,payload,why", [
    ("set_risk", {"size_scale": 2.0}, "between"),       # can't exceed research size
    ("set_risk", {"daily_loss_limit_pct": {"paper": 0.5}}, "between"),
    ("set_risk", {}, "nothing"),
    ("market_off", {"symbol": "DOGE"}, "unknown market"),
    ("withdraw", {}, "unknown action"),
])
def test_bad_commands_are_rejected_and_audited(setup, action, payload, why):
    db, v, ctl, notes, plan = setup
    c = _cmd(db, ctl, action, **payload)
    assert c["status"] == "rejected" and why in c["result"]
    assert any("REJECTED" in n for n in notes)
    assert ctl.state()["size_scale"] == 1.0


def test_each_command_runs_once(setup):
    db, v, ctl, notes, plan = setup
    db.add_command("pause", {}, "owner")
    ctl.poll()
    ctl.poll()
    assert sum(n.startswith("ADMIN pause") for n in notes) == 1


def test_trader_polls_commands_while_sleeping(setup):
    db, v, ctl, notes, plan = setup
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        if len(sleeps) == 1:
            db.add_command("pause", {}, "owner")        # arrives mid-sleep

    LiveTrader([v], period_s=180, sleep=sleep, db=db, heartbeat_s=60,
               notify=notes.append).run(max_cycles=2)
    assert db.commands(1)[0]["status"] == "done"
    assert v.engine.paused is True


# ---- TOTP ------------------------------------------------------------------ #
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"         # "12345678901234567890"


def test_totp_matches_rfc6238_vectors():
    assert code_at(RFC_SECRET, 59 // 30) == "287082"
    assert code_at(RFC_SECRET, 1111111109 // 30) == "081804"


def test_totp_verify_window_and_format():
    s = new_secret()
    t = 1_000_000
    assert verify(s, now_code(s, t), t) == t // 30
    assert verify(s, now_code(s, t - 30), t) is not None     # 1 step of drift ok
    assert verify(s, now_code(s, t - 90), t) is None
    assert verify(s, "12ab56", t) is None and verify(s, "", t) is None
    assert provisioning_uri(s, "owner").startswith("otpauth://totp/")
