import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from bot.interfaces import GroupNotFound, ScheduleUnavailable
from bot.views import ScheduleCb, View, render, schedule_keyboard

TZ = ZoneInfo("Europe/Minsk")


class RecordingSchedule:
    def __init__(self, text=None, error=None):
        self.text = text
        self.error = error
        self.calls = []

    async def day_message(self, group, day):
        self.calls.append(("day", group, day))
        if self.error:
            raise self.error
        return self.text

    async def week_message(self, group, start):
        self.calls.append(("week", group, start))
        if self.error:
            raise self.error
        return self.text


def texts(markup):
    return [button.text for row in markup.inline_keyboard for button in row]


def test_keyboard_marks_open_tab():
    assert texts(schedule_keyboard(View.TODAY)) == ["• Сегодня", "Завтра", "7 дней"]
    assert texts(schedule_keyboard(View.WEEK)) == ["Сегодня", "Завтра", "• 7 дней"]


def test_callback_data_roundtrip():
    packed = ScheduleCb(view=View.TOMORROW).pack()
    assert ScheduleCb.unpack(packed).view == View.TOMORROW


def test_render_today_and_tomorrow_ask_right_dates():
    schedule = RecordingSchedule(text="расписание")
    today = datetime.now(TZ).date()
    assert asyncio.run(render(View.TODAY, "521704", schedule, TZ)) == "расписание"
    asyncio.run(render(View.TOMORROW, "521704", schedule, TZ))
    asyncio.run(render(View.WEEK, "521704", schedule, TZ))
    assert schedule.calls == [
        ("day", "521704", today),
        ("day", "521704", today + timedelta(days=1)),
        ("week", "521704", today),
    ]


def test_render_without_lessons():
    schedule = RecordingSchedule(text=None)
    assert asyncio.run(render(View.TODAY, "521704", schedule, TZ)).startswith("Сегодня, в ")
    assert asyncio.run(render(View.TOMORROW, "521704", schedule, TZ)).startswith("Завтра, в ")
    assert asyncio.run(render(View.WEEK, "521704", schedule, TZ)) == "В ближайшие 7 дней пар нет 🎉"


def test_render_errors():
    missing = RecordingSchedule(error=GroupNotFound("521704"))
    down = RecordingSchedule(error=ScheduleUnavailable("timeout"))
    assert "не найдена" in asyncio.run(render(View.TODAY, "521704", missing, TZ))
    assert "не отвечает" in asyncio.run(render(View.WEEK, "521704", down, TZ))
