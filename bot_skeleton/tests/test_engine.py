import subprocess

import pytest

from bot.main import DEFAULT_BINARY

pytestmark = pytest.mark.skipif(
    not DEFAULT_BINARY.exists(), reason="C++-модуль не собран: cmake --build cpp_core/build"
)


def run(*args):
    return subprocess.run([str(DEFAULT_BINARY), *args], capture_output=True, text=True, timeout=10)


def test_without_arguments_prints_usage():
    result = run()
    assert result.returncode == 1
    assert "usage" in result.stderr
    assert result.stdout == ""


@pytest.mark.parametrize("group", ["52170", "5217045", "52a704"])
def test_rejects_bad_group(group):
    result = run(group, "2026-12-21")
    assert result.returncode == 1
    assert "six digits" in result.stderr


@pytest.mark.parametrize("day", ["21.12.2026", "2026-13-01", "2026-02-30", "tomorrow"])
def test_rejects_bad_date(day):
    result = run("521704", day)
    assert result.returncode == 1
    assert "invalid date" in result.stderr
