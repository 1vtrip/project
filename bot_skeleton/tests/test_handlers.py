import asyncio
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from aiogram.enums import ChatMemberStatus, ChatType

from bot.config import Config
from bot.handlers import cmd_setgroup, cmd_stop, cmd_today, is_admin, on_migrate
from bot.interfaces import GroupNotFound, ScheduleUnavailable

CONFIG = Config(bot_token="x", tz=ZoneInfo("Europe/Minsk"), send_hour=7, send_minute=0, refresh_hours=3)


class Message:
    def __init__(self, chat_type=ChatType.SUPERGROUP, chat_id=-100, user_id=5, sender_chat=None,
                 migrate_to_chat_id=None):
        self.chat = SimpleNamespace(id=chat_id, type=chat_type)
        self.from_user = SimpleNamespace(id=user_id) if user_id else None
        self.sender_chat = sender_chat
        self.migrate_to_chat_id = migrate_to_chat_id
        self.answers = []

    async def answer(self, text, reply_markup=None):
        self.answers.append(text)


class Bot:
    def __init__(self, status=ChatMemberStatus.MEMBER):
        self.status = status
        self.asked = 0

    async def get_chat_member(self, chat_id, user_id):
        self.asked += 1
        return SimpleNamespace(status=self.status)


class Repo:
    def __init__(self, chats=None):
        self.chats = dict(chats or {})

    async def set_group(self, chat_id, group):
        self.chats[chat_id] = group

    async def get_group(self, chat_id):
        return self.chats.get(chat_id)

    async def remove_chat(self, chat_id):
        self.chats.pop(chat_id, None)


class Schedule:
    def __init__(self, error=None):
        self.error = error

    async def day_message(self, group, day):
        if self.error:
            raise self.error
        return "пары"

    async def week_message(self, group, start):
        return "неделя"


def command(args):
    return SimpleNamespace(args=args)


def test_private_chat_is_always_admin():
    bot = Bot()
    assert asyncio.run(is_admin(Message(chat_type=ChatType.PRIVATE), bot))
    assert bot.asked == 0


def test_anonymous_admin_writes_as_chat():
    message = Message(user_id=None, sender_chat=SimpleNamespace(id=-100))
    assert asyncio.run(is_admin(message, Bot()))


def test_message_without_user_is_not_admin():
    assert not asyncio.run(is_admin(Message(user_id=None), Bot()))


@pytest.mark.parametrize("status, expected", [
    (ChatMemberStatus.CREATOR, True),
    (ChatMemberStatus.ADMINISTRATOR, True),
    (ChatMemberStatus.MEMBER, False),
])
def test_group_admin_status(status, expected):
    assert asyncio.run(is_admin(Message(), Bot(status))) is expected


@pytest.mark.parametrize("args", [None, "", "12345", "1234567", "abcdef"])
def test_setgroup_rejects_bad_group_number(args):
    message, repo = Message(), Repo()
    asyncio.run(cmd_setgroup(message, command(args), Bot(ChatMemberStatus.ADMINISTRATOR), repo, Schedule(), CONFIG))
    assert "6 цифр" in message.answers[0]
    assert repo.chats == {}


def test_setgroup_requires_admin():
    message, repo = Message(), Repo()
    asyncio.run(cmd_setgroup(message, command("521704"), Bot(), repo, Schedule(), CONFIG))
    assert "администраторы" in message.answers[0]
    assert repo.chats == {}


def test_setgroup_saves_existing_group():
    message, repo = Message(), Repo()
    asyncio.run(cmd_setgroup(message, command(" 521704 "), Bot(ChatMemberStatus.ADMINISTRATOR), repo, Schedule(), CONFIG))
    assert repo.chats == {-100: "521704"}
    assert message.answers[0].startswith("✅")


def test_setgroup_refuses_unknown_group():
    message, repo = Message(), Repo()
    asyncio.run(cmd_setgroup(message, command("999999"), Bot(ChatMemberStatus.ADMINISTRATOR), repo,
                             Schedule(GroupNotFound("999999")), CONFIG))
    assert "не найдена" in message.answers[0]
    assert repo.chats == {}


def test_setgroup_saves_when_site_is_down():
    message, repo = Message(), Repo()
    asyncio.run(cmd_setgroup(message, command("521704"), Bot(ChatMemberStatus.ADMINISTRATOR), repo,
                             Schedule(ScheduleUnavailable("timeout")), CONFIG))
    assert repo.chats == {-100: "521704"}


def test_today_without_group_asks_for_setgroup():
    message = Message()
    asyncio.run(cmd_today(message, Repo(), Schedule(), CONFIG))
    assert "/setgroup" in message.answers[0]


def test_today_sends_schedule():
    message = Message()
    asyncio.run(cmd_today(message, Repo({-100: "521704"}), Schedule(), CONFIG))
    assert message.answers == ["пары"]


def test_stop_by_admin_removes_chat():
    message, repo = Message(), Repo({-100: "521704"})
    asyncio.run(cmd_stop(message, Bot(ChatMemberStatus.ADMINISTRATOR), repo))
    assert repo.chats == {}


def test_stop_by_member_is_refused():
    message, repo = Message(), Repo({-100: "521704"})
    asyncio.run(cmd_stop(message, Bot(), repo))
    assert repo.chats == {-100: "521704"}


def test_migration_to_supergroup_moves_binding():
    message, repo = Message(chat_id=-1, migrate_to_chat_id=-1001), Repo({-1: "521704"})
    asyncio.run(on_migrate(message, repo))
    assert repo.chats == {-1001: "521704"}
