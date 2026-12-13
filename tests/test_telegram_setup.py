"""Telegram setup helper: chat-id detection and .env editing."""
from tools.telegram_setup import latest_chat_id, upsert_env


def test_latest_chat_id_takes_the_newest_message():
    updates = {"result": [
        {"message": {"chat": {"id": 111}}},
        {"my_chat_member": {}},
        {"message": {"chat": {"id": 222}}}]}
    assert latest_chat_id(updates) == 222
    assert latest_chat_id({"result": []}) is None


def test_upsert_env_updates_and_keeps_other_lines(tmp_path):
    p = tmp_path / ".env"
    p.write_text("IG_DEMO=true\nTELEGRAM_BOT_TOKEN=\n# note\n")
    upsert_env(str(p), {"TELEGRAM_BOT_TOKEN": "abc", "TELEGRAM_CHAT_ID": 42})
    text = p.read_text()
    assert "IG_DEMO=true" in text and "# note" in text
    assert "TELEGRAM_BOT_TOKEN=abc" in text and "TELEGRAM_CHAT_ID=42" in text
    assert text.count("TELEGRAM_BOT_TOKEN") == 1


def test_upsert_env_creates_missing_file(tmp_path):
    p = tmp_path / ".env"
    upsert_env(str(p), {"TELEGRAM_CHAT_ID": 7})
    assert p.read_text() == "TELEGRAM_CHAT_ID=7\n"


def test_admin_setup_writes_settings_after_a_correct_code(tmp_path, monkeypatch):
    import tools.admin_setup as a
    from bot import totp
    env = tmp_path / ".env"
    env.write_text("PORTAL_USER=viewer\n")
    secret = "JBSWY3DPEHPK3PXP"
    monkeypatch.setattr(a.totp, "new_secret", lambda: secret)
    answers = iter(["owner", totp.now_code(secret)])
    monkeypatch.setattr("builtins.input", lambda *_: next(answers))
    monkeypatch.setattr(a.getpass, "getpass", lambda *_: "a-long-admin-password")
    a.main(str(env))
    text = env.read_text()
    assert "PORTAL_ADMIN_USER=owner" in text and f"PORTAL_ADMIN_TOTP={secret}" in text
    assert "PORTAL_USER=viewer" in text
    assert "PORTAL_PASSWORD=a-long-admin-password" in text   # viewer set too


def test_clean_token_finds_the_token_in_messy_paste():
    from tools.telegram_setup import clean_token, masked
    tok = "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_x"
    assert clean_token(tok) == tok
    assert clean_token(f"  'bot{tok}' ") == tok
    assert clean_token(f"Use this token to access the HTTP API:\n{tok}\nKeep it secure") == tok
    assert clean_token("") is None and clean_token("hello") is None
    assert masked(tok).startswith("1234...") and "(46 characters)" in masked(tok)
