from collections.abc import Iterable
from datetime import date
from typing import Protocol


class GroupNotFound(Exception):
    pass


class ScheduleUnavailable(Exception):
    pass


class ChatRepository(Protocol):
    async def set_group(self, chat_id: int, group: str) -> None: ...

    async def get_group(self, chat_id: int) -> str | None: ...

    async def remove_chat(self, chat_id: int) -> None: ...

    async def all_subscriptions(self) -> dict[str, list[int]]: ...


class ScheduleProvider(Protocol):
    async def day_message(self, group: str, day: date) -> str | None: ...

    async def week_message(self, group: str, start: date) -> str | None: ...

    async def refresh(self, groups: Iterable[str], start: date) -> None: ...
