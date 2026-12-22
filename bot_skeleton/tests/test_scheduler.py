import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage

from bot.config import Config
from bot.interfaces import GroupNotFound, ScheduleUnavailable
from bot.scheduler import refresh_schedules, send_daily, setup_scheduler

TZ = ZoneInfo("Europe/Minsk")
METHOD = SendMessage(chat_id=1, text="x")


class MemoryRepo:
    def __init__(self, chats):
        self.chats = dict(chats)

    async def all_subscriptions(self):
        result = {}
        for chat_id, group in self.chats.items():
            result.setdefault(group, []).append(chat_id)
        return result

    async def remove_chat(self, chat_id):
        self.chats.pop(chat_id, None)


class Schedule:
    def __init__(self, answers):
        self.answers = answers
        self.refreshed = None

    async def day_message(self, group, day):
        answer = self.answers[group]
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def refresh(self, groups, start):
        self.refreshed = (sorted(groups), start)


class Bot:
    def __init__(self, errors=None):
        self.errors = errors or {}
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None):
        error = self.errors.get(chat_id)
        if error:
            self.errors[chat_id] = error[1:]
            if error[0]:
                raise error[0]
        self.sent.append((chat_id, text, reply_markup))


def test_daily_sends_only_groups_with_lessons():
    repo = MemoryRepo({1: "521704", 2: "521704", 3: "521705", 4: "000000", 5: "521706"})
    schedule = Schedule({
        "521704": "пары",
        "521705": None,
        "000000": GroupNotFound("000000"),
        "521706": ScheduleUnavailable("timeout"),
    })
    bot = Bot()
    asyncio.run(send_daily(bot, repo, schedule, TZ))
    assert sorted(chat_id for chat_id, _, _ in bot.sent) == [1, 2]
    assert all(text == "пары" and markup is not None for _, text, markup in bot.sent)
    assert len(repo.chats) == 5


def test_daily_unsubscribes_chat_that_removed_bot():
    repo = MemoryRepo({1: "521704", 2: "521704"})
    bot = Bot(errors={1: [TelegramForbiddenError(METHOD, "bot was kicked")]})
    asyncio.run(send_daily(bot, repo, Schedule({"521704": "пары"}), TZ))
    assert 1 not in repo.chats
    assert [chat_id for chat_id, _, _ in bot.sent] == [2]


def test_daily_waits_and_retries_on_flood_limit():
    repo = MemoryRepo({1: "521704"})
    bot = Bot(errors={1: [TelegramRetryAfter(METHOD, "flood", retry_after=0)]})
    asyncio.run(send_daily(bot, repo, Schedule({"521704": "пары"}), TZ))
    assert [chat_id for chat_id, _, _ in bot.sent] == [1]


def test_daily_keeps_chat_on_bad_request():
    repo = MemoryRepo({1: "521704", 2: "521704"})
    bot = Bot(errors={1: [TelegramBadRequest(METHOD, "chat not found")]})
    asyncio.run(send_daily(bot, repo, Schedule({"521704": "пары"}), TZ))
    assert 1 in repo.chats
    assert [chat_id for chat_id, _, _ in bot.sent] == [2]


def test_refresh_passes_all_subscribed_groups_and_today():
    repo = MemoryRepo({1: "521704", 2: "521704", 3: "521705"})
    schedule = Schedule({})
    asyncio.run(refresh_schedules(repo, schedule, TZ))
    assert schedule.refreshed == (["521704", "521705"], datetime.now(TZ).date())


def test_scheduler_has_daily_and_refresh_jobs():
    config = Config(bot_token="x", tz=TZ, send_hour=7, send_minute=15, refresh_hours=3)
    scheduler = setup_scheduler(Bot(), MemoryRepo({}), Schedule({}), config)
    jobs = {job.id: job for job in scheduler.get_jobs()}
    assert set(jobs) == {"daily_schedule", "refresh_schedules"}

    fields = {f.name: str(f) for f in jobs["daily_schedule"].trigger.fields}
    assert (fields["day_of_week"], fields["hour"], fields["minute"]) == ("mon-sat", "7", "15")
    assert jobs["refresh_schedules"].trigger.interval == timedelta(hours=3)
