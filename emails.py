"""Извлечение и проверка email-адресов из сообщений Telegram.

Поддерживаются обычные адреса (name@example.com) и адреса с кириллицей
(иван@почта.рф). Адрес приводится к нижнему регистру и проверяется
по базовым правилам RFC без лишних зависимостей.
"""
from __future__ import annotations

import html
import re
import unicodedata

# Локальная часть: буквы/цифры (включая кириллицу), точка, %, +, -, _.
# Домен: один и более сегментов через точку, зона — только буквы, от 2 символов.
_EMAIL_RE = re.compile(
    r"(?<![\w.+-])"
    r"("
    r"[^\W_][\w.%+-]{0,63}"
    r"@"
    r"(?:[^\W_](?:[\w-]{0,61}[^\W_])?\.)+"
    r"[^\W\d_]{2,24}"
    r")"
    r"(?![\w-])",
    re.UNICODE,
)

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
_TRAILING_PUNCT = ".,;:!?)]»\"'"

MAX_EMAIL_LENGTH = 254
MAX_LOCAL_LENGTH = 64


def _clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = _ZERO_WIDTH_RE.sub("", text)
    return html.unescape(text)


def _is_valid_domain(domain: str) -> bool:
    labels = domain.split(".")
    if len(labels) < 2:
        return False
    ascii_labels: list[str] = []
    for label in labels:
        if not label or len(label) > 63:
            return False
        if label.startswith("-") or label.endswith("-"):
            return False
        if label.isascii():
            if not re.fullmatch(r"[A-Za-z0-9-]+", label):
                return False
            ascii_labels.append(label)
        else:
            try:
                encoded = label.encode("idna").decode("ascii")
            except UnicodeError:
                return False
            if not encoded or len(encoded) > 63 or encoded.startswith("-") or encoded.endswith("-"):
                return False
            ascii_labels.append(encoded)
    tld = ascii_labels[-1]
    if not re.fullmatch(r"(?:xn--[a-z0-9-]{2,}|[A-Za-z]{2,24})", tld):
        return False
    return len(".".join(ascii_labels)) <= 253


def normalize_email(raw: str) -> str | None:
    """Возвращает нормализованный email или None, если адрес некорректен."""
    email = _clean_text(raw).strip().strip(_TRAILING_PUNCT).strip()
    if not email or email.count("@") != 1:
        return None
    local, domain = email.split("@", 1)
    if not local or not domain:
        return None
    if len(email) > MAX_EMAIL_LENGTH or len(local) > MAX_LOCAL_LENGTH:
        return None
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return None
    if not _is_valid_domain(domain):
        return None
    return email.lower()


def extract_emails(text: str) -> list[str]:
    """Находит все уникальные валидные email в тексте, сохраняя порядок."""
    cleaned = _clean_text(text)
    found: list[str] = []
    seen: set[str] = set()
    for match in _EMAIL_RE.finditer(cleaned):
        candidate = normalize_email(match.group(1))
        if candidate and candidate not in seen:
            seen.add(candidate)
            found.append(candidate)
    return found
