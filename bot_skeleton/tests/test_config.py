from zoneinfo import ZoneInfo

import pytest

from bot.config import load_config


def test_defaults(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    config = load_config()
    assert config.bot_token == "123:abc"
    assert config.tz == ZoneInfo("Europe/Minsk")
    assert (config.send_hour, config.send_minute, config.refresh_hours) == (7, 0, 3)


def test_values_from_env_file(tmp_path):
    (tmp_path / ".env").write_text(
        "BOT_TOKEN=1:x\nBOT_TZ=Europe/Warsaw\nSEND_HOUR=6\nSEND_MINUTE=30\nREFRESH_HOURS=1\n",
        encoding="utf-8",
    )
    config = load_config()
    assert config.tz == ZoneInfo("Europe/Warsaw")
    assert (config.send_hour, config.send_minute, config.refresh_hours) == (6, 30, 1)


def test_missing_token_is_an_error():
    with pytest.raises(RuntimeError, match="BOT_TOKEN"):
        load_config()
