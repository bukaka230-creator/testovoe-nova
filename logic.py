"""Бизнес-логика бота: разбор сообщения, сборка записи и ответы пользователю.

Модуль не зависит от aiogram, чтобы его можно было тестировать отдельно.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Sequence

from emails import extract_emails
from storage import EmailRecord, EmailStorage, WORKSHEET_NAME

logger = logging.getLogger(__name__)

MSK = timezone(timedelta(hours=3))
MAX_REPLY_EMAILS = 10
MAX_SOURCE_TEXT = 1000

WELCOME_TEXT = (
    "Привет! Пришлите любой email — я сохраню его в Google Таблицу, на лист «Задача 2».\n\n"
    "Например: client@example.com\n"
    "Можно отправить несколько адресов в одном сообщении."
)

HELP_TEXT = (
    "Отправьте email текстом или перешлите сообщение с адресом.\n"
    "Бот найдёт адрес, проверит его и добавит строку на лист «Задача 2».\n\n"
    "Примеры: «Иван, ivan@example.ru» или просто client@example.com.\n"
    "Команды: /start — приветствие, /help — эта справка."
)

NO_EMAIL_TEXT = (
    "Не нашёл email в сообщении. Пришлите адрес в формате name@example.com — "
    "например, client@example.com."
)

SAVE_ERROR_TEXT = (
    "Не получилось записать email в таблицу. Попробуйте отправить сообщение ещё раз чуть позже."
)

NON_TEXT_TEXT = "Пришлите email текстом — например, client@example.com."


def moscow_timestamp(moment: datetime | None = None) -> str:
    """Дата и время в МСК в формате ДД.ММ.ГГГГ ЧЧ:ММ:СС МСК."""
    current = moment or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(MSK).strftime("%d.%m.%Y %H:%M:%S МСК")


def normalize_username(username: str | None) -> str:
    value = (username or "").strip().lstrip("@")
    return f"@{value}" if value else "—"


def build_records(
    text: str,
    *,
    user_id: int,
    username: str | None,
    full_name: str,
    timestamp: str,
    emails: Sequence[str] | None = None,
) -> list[EmailRecord]:
    """Собирает по одной записи на каждый найденный email."""
    found = list(emails) if emails is not None else extract_emails(text)
    clean_text = (text or "").strip()
    if len(clean_text) > MAX_SOURCE_TEXT:
        clean_text = clean_text[:MAX_SOURCE_TEXT].rstrip() + "…"
    handle = normalize_username(username)
    name = (full_name or "").strip() or "—"
    return [
        EmailRecord(
            timestamp=timestamp,
            user_id=int(user_id),
            username=handle,
            full_name=name,
            email=email,
            source_text=clean_text,
        )
        for email in found
    ]


def success_text(emails: Sequence[str], sheet_name: str = WORKSHEET_NAME) -> str:
    items = list(emails)
    if len(items) == 1:
        return f"Готово: {items[0]} сохранён на лист «{sheet_name}»."
    shown = items[:MAX_REPLY_EMAILS]
    lines = [f"Готово: сохранено адресов — {len(items)}."]
    lines.extend(shown)
    rest = len(items) - len(shown)
    if rest > 0:
        lines.append(f"…и ещё {rest}.")
    return "\n".join(lines)


@dataclass
class HandleResult:
    ok: bool
    emails: list[str]
    reply: str
    saved: int = 0


async def process_text(
    text: str,
    *,
    user_id: int,
    username: str | None,
    full_name: str,
    storage: EmailStorage,
    sheet_name: str | None = None,
    moment: datetime | None = None,
) -> HandleResult:
    """Обрабатывает текстовое сообщение: находит email и пишет их в хранилище."""
    emails = extract_emails(text or "")
    sheet = sheet_name or getattr(storage, "sheet_name", WORKSHEET_NAME)
    if not emails:
        return HandleResult(ok=False, emails=[], reply=NO_EMAIL_TEXT)

    records = build_records(
        text,
        user_id=user_id,
        username=username,
        full_name=full_name,
        timestamp=moscow_timestamp(moment),
        emails=emails,
    )
    try:
        saved = await storage.save(records)
    except Exception:
        logger.exception("Не удалось сохранить email в хранилище (user_id=%s)", user_id)
        return HandleResult(ok=False, emails=emails, reply=SAVE_ERROR_TEXT)
    logger.info("Сохранено записей: %s (user_id=%s)", saved, user_id)
    return HandleResult(ok=True, emails=emails, reply=success_text(emails, sheet), saved=saved)
