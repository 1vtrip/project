import asyncio
import logging
import os
import sys
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from bot.config import load_config
from bot.handlers import router
from bot.schedule_provider import CppScheduleProvider
from bot.scheduler import setup_scheduler
from bot.storage import SqliteChatRepository

# cpp_core лежит в корне репозитория, рядом с папкой bot_skeleton
DEFAULT_BINARY = (
    Path(__file__).resolve().parents[2]
    / "cpp_core"
    / "build"
    / ("schedule_engine.exe" if sys.platform == "win32" else "schedule_engine")
)


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    config = load_config()

    bot = Bot(config.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

    repo = SqliteChatRepository(os.getenv("DB_PATH", "bot.db"))
    await repo.init()
    schedule = CppScheduleProvider(os.getenv("SCHEDULE_BIN", str(DEFAULT_BINARY)), config.tz)

    # Всё, что передано в Dispatcher, aiogram подставит в хендлеры по имени аргумента
    dp = Dispatcher(repo=repo, schedule=schedule, config=config)
    dp.include_router(router)

    await bot.set_my_commands([
        BotCommand(command="today", description="Расписание на сегодня"),
        BotCommand(command="setgroup", description="Привязать беседу к группе"),
        BotCommand(command="stop", description="Отключить рассылку"),
        BotCommand(command="help", description="Справка"),
    ])

    scheduler = setup_scheduler(bot, repo, schedule, config)
    scheduler.start()
    try:
        # resolve_used_update_types включает my_chat_member — без него не узнаем о добавлении в беседу
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        scheduler.shutdown()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass