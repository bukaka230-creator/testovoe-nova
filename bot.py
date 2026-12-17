"""Telegram-бот: принимает email и складывает их в Google Таблицу (лист «Задача 2»).

Запуск:
    python bot.py          — запустить бота (long polling)
    python bot.py --check  — проверить токен бота и доступ к таблице
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Python с python.org на macOS может идти без корневых сертификатов.
# Подставляем бандл certifi, чтобы HTTPS к Telegram и Google работал всегда.
try:
    import certifi

    os.environ["SSL_CERT_FILE"] = certifi.where()
except ImportError:
    pass

from aiogram import Bot, Dispatcher, F, Router  # noqa: E402
from aiogram.filters import Command, CommandStart  # noqa: E402
from aiogram.types import Message  # noqa: E402

from logic import (  # noqa: E402
    HELP_TEXT,
    NON_TEXT_TEXT,
    WELCOME_TEXT,
    process_text,
)
from storage import ConfigError, EmailStorage, create_storage  # noqa: E402

logger = logging.getLogger("novaskill_bot")


def build_router(storage: EmailStorage, sheet_name: str) -> Router:
    router = Router(name="email_router")

    @router.message(CommandStart())
    async def cmd_start(message: Message) -> None:
        await message.answer(WELCOME_TEXT)

    @router.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        await message.answer(HELP_TEXT)

    @router.message(F.text)
    async def on_text(message: Message) -> None:
        user = message.from_user
        result = await process_text(
            message.text or "",
            user_id=user.id if user else 0,
            username=user.username if user else None,
            full_name=user.full_name if user else "",
            storage=storage,
            sheet_name=sheet_name,
        )
        await message.answer(result.reply)

    @router.message()
    async def on_non_text(message: Message) -> None:
        await message.answer(NON_TEXT_TEXT)

    return router


def get_token() -> str:
    token = (os.getenv("BOT_TOKEN") or "").strip()
    if not token or "your_bot_token" in token:
        raise ConfigError(
            "Не задан BOT_TOKEN. Получите токен у @BotFather и укажите его в файле .env."
        )
    return token


def resolve_service_account_path() -> None:
    """Если путь к JSON-ключу относительный, ищем файл в папке telegram-bot."""
    raw = (os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE") or "").strip()
    if raw and not os.path.isabs(raw):
        candidate = BASE_DIR / raw
        if candidate.is_file():
            os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"] = str(candidate)


async def run_check(bot: Bot, storage: EmailStorage) -> int:
    me = await bot.get_me()
    print(f"Бот на связи: @{me.username} (id={me.id})")
    description = await storage.check()
    print(description)
    print("Проверка пройдена. Можно запускать: python bot.py")
    return 0


async def run_polling(bot: Bot, storage: EmailStorage) -> None:
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router(storage, storage.sheet_name))
    me = await bot.get_me()
    logger.info("Бот @%s запущен. Лист для записи: «%s»", me.username, storage.sheet_name)
    await bot.delete_webhook(drop_pending_updates=False)
    await dispatcher.start_polling(bot)


def main() -> int:
    parser = argparse.ArgumentParser(description="NovaSkill email → Google Sheets бот")
    parser.add_argument("--check", action="store_true", help="проверить токен и доступ к таблице")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        token = get_token()
        resolve_service_account_path()
        storage = create_storage(os.environ)
    except ConfigError as exc:
        print(f"Ошибка настроек: {exc}", file=sys.stderr)
        return 2

    async def runner() -> int:
        bot = Bot(token=token)
        try:
            if args.check:
                return await run_check(bot, storage)
            await run_polling(bot, storage)
            return 0
        finally:
            await bot.session.close()

    try:
        return asyncio.run(runner())
    except KeyboardInterrupt:
        print("Остановлено.")
        return 0
    except Exception as exc:  # noqa: BLE001 - понятное сообщение вместо трейсбека
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
