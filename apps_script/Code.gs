/**
 * NovaSkill — приём email от Telegram-бота в Google Таблицу.
 *
 * Два способа подключения (вариант Б, без Google Cloud):
 *
 *   A. Привязанный скрипт (из таблицы):
 *      1. Откройте Google Таблицу.
 *      2. Расширения → Apps Script. Удалите заготовку и вставьте этот файл.
 *      3. SPREADSHEET_ID ниже можно оставить пустым — скрипт возьмёт активную таблицу.
 *
 *   B. Отдельный скрипт (если меню «Расширения» не открывается):
 *      1. Откройте https://script.google.com → Новый проект.
 *      2. Удалите заготовку и вставьте этот файл.
 *      3. Впишите SPREADSHEET_ID — ID таблицы из ссылки
 *         docs.google.com/spreadsheets/d/<ID>/edit.
 *
 * Далее в обоих случаях:
 *   - Придумайте секрет: SHARED_SECRET ниже и APPS_SCRIPT_SECRET в .env.
 *   - Развернуть → Новое развёртывание → тип «Веб-приложение»:
 *       Запуск от имени: Я;
 *       Доступ: Все, у кого есть ссылка (Anyone);
 *     Разрешите доступ и скопируйте URL, заканчивающийся на /exec.
 *   - Пропишите в .env: APPS_SCRIPT_URL=<URL> и APPS_SCRIPT_SECRET=<секрет>.
 *
 * Скрипт сам создаст лист «Задача 2» и шапку, если их ещё нет.
 * Значения записываются как обычный текст (формат «@»), чтобы «=» в сообщении
 * не превращалось в формулу.
 */

const SHARED_SECRET = ''; // тот же секрет, что в APPS_SCRIPT_SECRET (пусто — проверка выключена)
const SPREADSHEET_ID = ''; // нужен только для отдельного скрипта (способ B); для привязанного — пусто
const DEFAULT_SHEET = 'Задача 2';
const HEADERS = [
  'Дата и время (МСК)',
  'Telegram ID',
  'Username',
  'Имя',
  'Email',
  'Исходное сообщение'
];

function getSpreadsheet_() {
  const active = SpreadsheetApp.getActiveSpreadsheet();
  if (active) {
    return active;
  }
  if (SPREADSHEET_ID) {
    return SpreadsheetApp.openById(SPREADSHEET_ID);
  }
  throw new Error('Скрипт не привязан к таблице: впишите SPREADSHEET_ID в начало Code.gs');
}

function getSheet_(name) {
  const ss = getSpreadsheet_();
  const sheetName = name || DEFAULT_SHEET;
  let sheet = ss.getSheetByName(sheetName);
  if (!sheet) {
    sheet = ss.insertSheet(sheetName);
  }
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(HEADERS);
    sheet.setFrozenRows(1);
    sheet.getRange(1, 1, 1, HEADERS.length).setFontWeight('bold');
  }
  return sheet;
}

function json_(obj) {
  return ContentService
    .createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function doPost(e) {
  try {
    const raw = (e && e.postData && e.postData.contents) || '{}';
    const data = JSON.parse(raw);

    if (SHARED_SECRET && String(data.secret || '') !== SHARED_SECRET) {
      return json_({ ok: false, error: 'forbidden' });
    }

    const sheet = getSheet_(data.sheet);

    if (data.ping) {
      return json_({ ok: true, pong: true, sheet: sheet.getName() });
    }

    const rows = Array.isArray(data.rows)
      ? data.rows.filter(function (row) {
          return Array.isArray(row) && row.length === HEADERS.length;
        }).map(function (row) {
          return row.map(function (cell) { return cell == null ? '' : String(cell); });
        })
      : [];

    if (!rows.length) {
      return json_({ ok: false, error: 'no rows' });
    }

    const startRow = sheet.getLastRow() + 1;
    const range = sheet.getRange(startRow, 1, rows.length, HEADERS.length);
    range.setNumberFormat('@'); // обычный текст: исключаем формулы из пользовательских строк
    range.setValues(rows);

    return json_({ ok: true, added: rows.length, sheet: sheet.getName() });
  } catch (err) {
    return json_({ ok: false, error: String(err) });
  }
}

function doGet() {
  return json_({ ok: true, service: 'novaskill-email-bot', hint: 'Используйте POST из Telegram-бота.' });
}
