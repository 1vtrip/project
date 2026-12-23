import json
import os
import stat
import sys
from pathlib import Path

import pytest
from dotenv import load_dotenv

ENGINE_SOURCE = """#!{python}
import json
import os
import sys
import time
from pathlib import Path

base = Path(__file__).parent
calls_dir = base / "calls"
calls_dir.mkdir(exist_ok=True)
(calls_dir / f"{{time.time_ns()}}-{{os.getpid()}}.log").write_text(
    " ".join(sys.argv[1:]) + "\\n", encoding="utf-8"
)
config = json.loads((base / "config.json").read_text(encoding="utf-8"))
group, day = sys.argv[1], sys.argv[2]
time.sleep(config.get("sleep", 0))
if group in config.get("missing", []):
    sys.exit(2)
if config.get("fail"):
    print("network down", file=sys.stderr)
    sys.exit(1)
sys.stdout.buffer.write(config.get("days", {{}}).get(day, "").encode("utf-8"))
"""


class FakeEngine:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.config: dict = {}
        source = ENGINE_SOURCE.format(python=sys.executable)
        if os.name == "nt":
            script = directory / "engine.py"
            script.write_text(source, encoding="utf-8")
            self.path = directory / "engine.cmd"
            self.path.write_text(
                f'@echo off\r\n"{sys.executable}" "{script}" %*\r\n', encoding="utf-8"
            )
        else:
            self.path = directory / "engine"
            self.path.write_text(source, encoding="utf-8")
            self.path.chmod(self.path.stat().st_mode | stat.S_IXUSR)
        self.configure()

    def configure(self, **options) -> None:
        self.config.update(options)
        (self.directory / "config.json").write_text(
            json.dumps(self.config, ensure_ascii=False), encoding="utf-8"
        )

    def calls(self) -> list[str]:
        calls_dir = self.directory / "calls"
        if not calls_dir.exists():
            return []
        return [
            line
            for path in sorted(calls_dir.glob("*.log"))
            for line in path.read_text(encoding="utf-8").splitlines()
        ]


@pytest.fixture
def engine(tmp_path: Path) -> FakeEngine:
    return FakeEngine(tmp_path)


ENV_NAMES = ("BOT_TOKEN", "BOT_TZ", "SEND_HOUR", "SEND_MINUTE", "REFRESH_HOURS")


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    saved = {name: os.environ.pop(name) for name in ENV_NAMES if name in os.environ}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("bot.config.load_dotenv", lambda: load_dotenv(tmp_path / ".env"))
    yield
    for name in ENV_NAMES:
        os.environ.pop(name, None)
    os.environ.update(saved)
