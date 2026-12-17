"""Хранилища email-записей: Google Sheets API, Apps Script или локальный JSONL."""
from __future__ import annotations

import asyncio
import json
import os
import ssl
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence

WORKSHEET_NAME = "Задача 2"
HEADERS = ["Дата и время (МСК)", "Telegram ID", "Username", "Имя", "Email", "Исходное сообщение"]


class ConfigError(RuntimeError):
    """Не хватает настроек для выбранного хранилища."""


@dataclass(frozen=True)
class EmailRecord:
    timestamp: str
    user_id: int
    username: str
    full_name: str
    email: str
    source_text: str

    def as_row(self) -> list[str]:
        return [
            self.timestamp,
            str(self.user_id),
            self.username,
            self.full_name,
            self.email,
            self.source_text,
        ]


class EmailStorage(Protocol):
    sheet_name: str

    async def save(self, records: Sequence[EmailRecord]) -> int: ...

    async def check(self) -> str: ...


class LocalJsonlStorage:
    """Локальный файл для демонстрации и тестов (STORAGE=local)."""

    def __init__(self, path: str | os.PathLike[str], sheet_name: str = WORKSHEET_NAME) -> None:
        self.path = Path(path)
        self.sheet_name = sheet_name
        self._lock = asyncio.Lock()

    async def save(self, records: Sequence[EmailRecord]) -> int:
        async with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                for record in records:
                    fh.write(json.dumps(record.as_row(), ensure_ascii=False) + "\n")
        return len(records)

    async def check(self) -> str:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        return f"Локальное хранилище готово: {self.path} (режим демонстрации, без Google Таблицы)"


class SheetsStorage:
    """Запись в Google Таблицу через Google Sheets API и сервисный аккаунт.

    Лист «Задача 2» создаётся автоматически, если его ещё нет; шапка таблицы
    добавляется при первом запуске. Значения пишутся как обычный текст (RAW),
    поэтому сообщения с «=», «+», «-» или «@» не становятся формулами.
    """

    def __init__(
        self,
        spreadsheet_id: str,
        *,
        service_account_file: str | None = None,
        service_account_json: str | None = None,
        worksheet_name: str = WORKSHEET_NAME,
    ) -> None:
        if not spreadsheet_id:
            raise ConfigError("Не задан SPREADSHEET_ID.")
        if not service_account_file and not service_account_json:
            raise ConfigError(
                "Укажите GOOGLE_SERVICE_ACCOUNT_FILE (путь к JSON) или "
                "GOOGLE_SERVICE_ACCOUNT_JSON (содержимое JSON)."
            )
        self.spreadsheet_id = spreadsheet_id
        self.service_account_file = service_account_file
        self.service_account_json = service_account_json
        self.sheet_name = worksheet_name
        self._lock = asyncio.Lock()
        self._worksheet: Any = None

    def _connect(self) -> Any:
        if self._worksheet is not None:
            return self._worksheet
        try:
            import gspread  # импорт внутри, чтобы тесты работали без gspread
        except ImportError as exc:  # pragma: no cover - зависит от окружения
            raise ConfigError(
                "Не установлен gspread. Выполните: pip install -r requirements.txt"
            ) from exc

        if self.service_account_file:
            client = gspread.service_account(filename=self.service_account_file)
        else:
            client = gspread.service_account_from_dict(json.loads(self.service_account_json or "{}"))

        spreadsheet = client.open_by_key(self.spreadsheet_id)
        try:
            worksheet = spreadsheet.worksheet(self.sheet_name)
        except gspread.WorksheetNotFound:
            worksheet = spreadsheet.add_worksheet(
                title=self.sheet_name, rows=1000, cols=len(HEADERS)
            )
        first_row = worksheet.row_values(1)
        if not any(str(cell).strip() for cell in first_row):
            worksheet.append_row(HEADERS, value_input_option="RAW")
        self._worksheet = worksheet
        return worksheet

    def _save_sync(self, records: Sequence[EmailRecord]) -> int:
        worksheet = self._connect()
        rows = [record.as_row() for record in records]
        worksheet.append_rows(rows, value_input_option="RAW")
        return len(rows)

    async def save(self, records: Sequence[EmailRecord]) -> int:
        if not records:
            return 0
        async with self._lock:
            return await asyncio.to_thread(self._save_sync, list(records))

    def _check_sync(self) -> str:
        worksheet = self._connect()
        data_rows = max(0, len(worksheet.get_all_values()) - 1)
        return f"Google Sheets доступна: лист «{worksheet.title}», строк с данными — {data_rows}."

    async def check(self) -> str:
        return await asyncio.to_thread(self._check_sync)


class AppsScriptStorage:
    """Запись через веб-приложение Apps Script, привязанное к Google Таблице.

    Вариант без Google Cloud: скрипт apps_script/Code.gs публикуется как
    веб-приложение, а бот отправляет ему JSON с массивом строк.
    """

    def __init__(
        self,
        url: str,
        *,
        secret: str = "",
        worksheet_name: str = WORKSHEET_NAME,
        timeout_sec: float = 20.0,
    ) -> None:
        if not url:
            raise ConfigError("Не задан APPS_SCRIPT_URL.")
        self.url = url
        self.secret = secret
        self.sheet_name = worksheet_name
        self.timeout_sec = timeout_sec

    def build_payload(self, records: Sequence[EmailRecord]) -> dict[str, Any]:
        return {
            "secret": self.secret,
            "sheet": self.sheet_name,
            "rows": [record.as_row() for record in records],
        }

    @staticmethod
    def _ssl_context() -> ssl.SSLContext:
        """Контекст с сертификатами certifi: не зависит от CA-хранилища системы."""
        try:
            import certifi

            return ssl.create_default_context(cafile=certifi.where())
        except Exception:
            return ssl.create_default_context()

    async def _post(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        try:
            import aiohttp
        except ImportError as exc:  # pragma: no cover - зависит от окружения
            raise ConfigError("Не установлен aiohttp. Выполните: pip install -r requirements.txt") from exc

        timeout = aiohttp.ClientTimeout(total=self.timeout_sec)
        connector = aiohttp.TCPConnector(ssl=self._ssl_context())
        async with aiohttp.ClientSession(timeout=timeout, connector=connector) as session:
            async with session.post(self.url, json=dict(payload), allow_redirects=True) as response:
                text = await response.text()
                if response.status != 200:
                    raise RuntimeError(f"Apps Script вернул HTTP {response.status}: {text[:200]}")
                try:
                    data = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise RuntimeError(f"Apps Script вернул не JSON: {text[:200]}") from exc
                if not data.get("ok"):
                    raise RuntimeError(f"Apps Script отклонил запрос: {data.get('error', data)}")
                return data

    async def save(self, records: Sequence[EmailRecord]) -> int:
        if not records:
            return 0
        data = await self._post(self.build_payload(records))
        return int(data.get("added", len(records)))

    async def check(self) -> str:
        data = await self._post(
            {"secret": self.secret, "sheet": self.sheet_name, "ping": True, "rows": []}
        )
        return f"Apps Script доступен: лист «{data.get('sheet', self.sheet_name)}» готов."


def create_storage(env: Mapping[str, str]) -> EmailStorage:
    """Выбирает хранилище по переменным окружения.

    Приоритет: STORAGE=local → Google Sheets API (SPREADSHEET_ID) → Apps Script
    (APPS_SCRIPT_URL). Если ничего не задано, выбрасывает ConfigError.
    """
    worksheet_name = (env.get("WORKSHEET_NAME") or WORKSHEET_NAME).strip() or WORKSHEET_NAME

    if (env.get("STORAGE") or "").strip().lower() == "local":
        path = env.get("LOCAL_DB_PATH") or "local_data/emails.jsonl"
        return LocalJsonlStorage(path, sheet_name=worksheet_name)

    spreadsheet_id = (env.get("SPREADSHEET_ID") or "").strip()
    if spreadsheet_id:
        return SheetsStorage(
            spreadsheet_id,
            service_account_file=(env.get("GOOGLE_SERVICE_ACCOUNT_FILE") or "").strip() or None,
            service_account_json=(env.get("GOOGLE_SERVICE_ACCOUNT_JSON") or "").strip() or None,
            worksheet_name=worksheet_name,
        )

    apps_script_url = (env.get("APPS_SCRIPT_URL") or "").strip()
    if apps_script_url:
        return AppsScriptStorage(
            apps_script_url,
            secret=(env.get("APPS_SCRIPT_SECRET") or "").strip(),
            worksheet_name=worksheet_name,
        )

    raise ConfigError(
        "Не выбрано хранилище. Задайте в .env одно из: "
        "SPREADSHEET_ID + GOOGLE_SERVICE_ACCOUNT_FILE (Google Sheets API), "
        "APPS_SCRIPT_URL + APPS_SCRIPT_SECRET (Apps Script) или STORAGE=local."
    )
