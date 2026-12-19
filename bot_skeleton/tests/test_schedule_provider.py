import asyncio
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import pytest

from bot.interfaces import GroupNotFound, ScheduleUnavailable
from bot.schedule_provider import CppScheduleProvider, _format_lesson, _parse_output

TZ = ZoneInfo("Europe/Minsk")
MONDAY = date(2026, 12, 21)
OOP = "09:00\t10:20\tООП\tЛК\t506-5 к.\t0\tИванов И.И.\n"
LAB = "11:40\t13:00\tППОИС\tЛР\t104-4 к.\t2\tПетров П.П.\n"


def provider(engine, **kwargs) -> CppScheduleProvider:
    return CppScheduleProvider(str(engine.path), TZ, **kwargs)


def test_parse_output_sorts_by_start_and_pads_missing_fields():
    lessons = _parse_output("13:35\t15:00\tФизра\n\n09:00\t10:20\tООП\tЛК\t506-5\t0\tИванов\n")
    assert [lesson[0] for lesson in lessons] == ["09:00", "13:35"]
    assert lessons[1] == ["13:35", "15:00", "Физра", "", "", "", ""]


def test_parse_output_empty_means_no_lessons():
    assert _parse_output("") == []
    assert _parse_output("\n\n") == []


def test_parse_output_rejects_broken_line():
    with pytest.raises(ScheduleUnavailable):
        _parse_output("09:00\t10:20\n")


def test_format_lesson_with_subgroup_and_teacher():
    line = _format_lesson(["11:40", "13:00", "ППОИС", "ЛР", "104-4 к.", "2", "Петров П.П."])
    assert line.startswith("🕘 11:40–13:00 · <b>ППОИС</b> (ЛР) · 104-4 к. · подгр. 2")
    assert "👤 Петров П.П." in line


def test_format_lesson_for_whole_group_hides_subgroup_and_empty_fields():
    line = _format_lesson(["12:00", "13:25", "Физкультура", "ПЗ", "", "0", ""])
    assert line == "🕘 12:00–13:25 · <b>Физкультура</b> (ПЗ)"


def test_format_lesson_escapes_html():
    line = _format_lesson(["09:00", "10:20", "<script>&", "", "", "0", ""])
    assert "&lt;script&gt;&amp;" in line
    assert "<script>" not in line


def test_day_message_formats_engine_output(engine):
    engine.configure(days={MONDAY.isoformat(): LAB + OOP})
    text = asyncio.run(provider(engine).day_message("521704", MONDAY))
    lines = text.split("\n")
    assert lines[0] == "📅 <b>Расписание группы 521704</b>"
    assert lines[1] == "Понедельник, 21.12"
    assert "ООП" in lines[3] and "ППОИС" in lines[5]
    assert engine.calls() == ["521704 2026-12-21"]


def test_day_message_without_lessons_returns_none(engine):
    assert asyncio.run(provider(engine).day_message("521704", MONDAY)) is None


def test_exit_code_2_means_group_not_found(engine):
    engine.configure(missing=["999999"])
    with pytest.raises(GroupNotFound):
        asyncio.run(provider(engine).day_message("999999", MONDAY))


def test_exit_code_1_means_schedule_unavailable(engine):
    engine.configure(fail=True)
    with pytest.raises(ScheduleUnavailable, match="network down"):
        asyncio.run(provider(engine).day_message("521704", MONDAY))


def test_missing_binary_means_schedule_unavailable(tmp_path):
    p = CppScheduleProvider(str(tmp_path / "nope"), TZ)
    with pytest.raises(ScheduleUnavailable):
        asyncio.run(p.day_message("521704", MONDAY))


def test_engine_timeout_means_schedule_unavailable(engine):
    engine.configure(sleep=3)
    with pytest.raises(ScheduleUnavailable):
        asyncio.run(provider(engine, timeout=0.5).day_message("521704", MONDAY))


def test_repeated_requests_are_served_from_cache(engine):
    engine.configure(days={MONDAY.isoformat(): OOP})
    p = provider(engine)

    async def run():
        first = await p.day_message("521704", MONDAY)
        second = await p.day_message("521704", MONDAY)
        return first, second

    first, second = asyncio.run(run())
    assert first == second
    assert len(engine.calls()) == 1


def test_expired_cache_calls_engine_again(engine):
    engine.configure(days={MONDAY.isoformat(): OOP})
    p = provider(engine, cache_hours=0)

    async def run():
        await p.day_message("521704", MONDAY)
        await p.day_message("521704", MONDAY)

    asyncio.run(run())
    assert len(engine.calls()) == 2


def test_stale_cache_is_used_when_engine_fails(engine):
    engine.configure(days={MONDAY.isoformat(): OOP})
    p = provider(engine, cache_hours=0)

    async def run():
        fresh = await p.day_message("521704", MONDAY)
        engine.configure(fail=True)
        stale = await p.day_message("521704", MONDAY)
        return fresh, stale

    fresh, stale = asyncio.run(run())
    assert stale == fresh


def test_group_not_found_is_not_hidden_by_cache(engine):
    engine.configure(missing=["999999"])
    p = provider(engine)

    async def run():
        for _ in range(2):
            with pytest.raises(GroupNotFound):
                await p.day_message("999999", MONDAY)

    asyncio.run(run())
    assert len(engine.calls()) == 2


def test_refresh_loads_eight_days_and_later_requests_use_cache(engine):
    engine.configure(days={(MONDAY + timedelta(days=3)).isoformat(): OOP})
    p = provider(engine)

    async def run():
        await p.refresh(["521704"], MONDAY)
        return await p.day_message("521704", MONDAY + timedelta(days=3))

    text = asyncio.run(run())
    assert "ООП" in text
    assert len(engine.calls()) == 8


def test_refresh_drops_past_days_and_survives_errors(engine):
    engine.configure(missing=["999999"])
    p = provider(engine)

    async def run():
        await p.day_message("521704", MONDAY - timedelta(days=1))
        await p.refresh(["521704", "999999"], MONDAY)

    asyncio.run(run())
    days = {day for _, day in p._cache}
    assert min(days) == MONDAY
    assert {group for group, _ in p._cache} == {"521704"}


def test_week_message_skips_sunday_and_empty_days(engine):
    engine.configure(days={
        MONDAY.isoformat(): OOP,
        (MONDAY + timedelta(days=2)).isoformat(): LAB,
    })
    text = asyncio.run(provider(engine).week_message("521704", MONDAY))
    assert text.startswith("🗓 <b>Группа 521704 · 7 дней</b>\n21.12–27.12")
    assert "<b>Понедельник, 21.12</b>" in text
    assert "<b>Среда, 23.12</b>" in text
    assert "Вторник" not in text
    called_days = {call.split()[1] for call in engine.calls()}
    assert len(called_days) == 6
    assert "2026-12-27" not in called_days


def test_week_message_without_lessons_returns_none(engine):
    assert asyncio.run(provider(engine).week_message("521704", MONDAY)) is None
