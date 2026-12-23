import asyncio
import subprocess
import sys
from pathlib import Path

# chat_store собирается вместе с schedule_engine в cpp_core/build
DEFAULT_STORE_BINARY = (
    Path(__file__).resolve().parents[2]
    / "cpp_core"
    / "build"
    / ("chat_store.exe" if sys.platform == "win32" else "chat_store")
)
NOT_FOUND_CODE = 3


class StorageError(RuntimeError):
    """chat_store не запустился, не ответил вовремя или завершился с ошибкой."""


class CppChatRepository:
    """Подписки бесед. SQL-запросы выполняет C++-программа chat_store, Python её вызывает."""

    def __init__(
        self, path: str, binary: str = str(DEFAULT_STORE_BINARY), timeout: float = 10
    ) -> None:
        self._path = path
        self._binary = binary
        self._timeout = timeout

    async def init(self) -> None:
        """Создаёт файл базы и таблицу, если их ещё нет."""
        await self._run("init")

    async def set_group(self, chat_id: int, group: str) -> None:
        """Новая беседа и смена группы — одной командой."""
        await self._run("set", str(chat_id), group)

    async def get_group(self, chat_id: int) -> str | None:
        result = await self._run("get", str(chat_id), allowed=(0, NOT_FOUND_CODE))
        if result.returncode == NOT_FOUND_CODE:
            return None
        return result.stdout.strip()

    async def remove_chat(self, chat_id: int) -> None:
        await self._run("remove", str(chat_id))

    async def all_subscriptions(self) -> dict[str, list[int]]:
        """Возвращает {группа: [chat_id, ...]}, чтобы расписание запрашивалось один раз на группу."""
        result: dict[str, list[int]] = {}
        output = (await self._run("list")).stdout
        for line in output.splitlines():
            group, chat_id = line.split("\t")
            result.setdefault(group, []).append(int(chat_id))
        return result

    async def _run(
        self, *args: str, allowed: tuple[int, ...] = (0,)
    ) -> subprocess.CompletedProcess[str]:
        """Запускает chat_store в отдельном потоке, чтобы не блокировать бота."""
        try:
            result = await asyncio.to_thread(
                subprocess.run,
                [self._binary, self._path, *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self._timeout,
            )
        except subprocess.TimeoutExpired as e:
            raise StorageError(f"chat_store не ответил за {self._timeout} с") from e
        except OSError as e:
            raise StorageError(f"не удалось запустить {self._binary}: {e!r}") from e

        if result.returncode not in allowed:
            raise StorageError(
                f"chat_store {args[0]}: код выхода {result.returncode}: {result.stderr.strip()}"
            )
        return result
