"""Чтение файлов Excel/CSV и разбор годового отчёта."""
import csv
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook

# Порядок показателей совпадает с порядком столбцов в годовом файле.
METRICS = ('threat_level', 'threat_change', 'counter_threat_capacity')
HEADERS = ['Элемент', 'Оценка уровня угрозы', 'Изменение угрозы, %', 'Возможность контругроз']
CHAIN_HEADERS = ['Этап', 'Элемент']

MAX_ROWS = 100_000
MAX_COLUMNS = 50
MAX_UNPACKED_XLSX = 100 * 1024 * 1024


class InputError(ValueError):
    """Ошибка во входных данных. Текст показывается пользователю."""


@dataclass
class Table:
    headers: list
    rows: list
    formats: dict
    csv_file: bool


def normalize_name(value):
    """Название для сравнения: без лишних пробелов и без учёта регистра."""
    return ' '.join(str(value or '').split()).casefold()


def clean_name(value):
    return ' '.join(value.split())


def shift_decimal(value, places):
    """Сдвигает запятую без округления: shift_decimal(Decimal('-0.3'), 2) == Decimal('-30')."""
    sign, digits, exponent = value.as_tuple()
    return Decimal((sign, digits, exponent + places))


def display_value(value, metric):
    """Изменение угрозы хранится долей, а показывается в процентах."""
    return shift_decimal(value, 2) if metric == 'threat_change' else value


def is_empty(value):
    return value is None or value == ''


# --- Чтение файла ---

def read_table(data, filename):
    """Читает один лист. Для Excel запоминает форматы ячеек, чтобы узнать процентные."""
    suffix = Path(filename).suffix.lower()
    formats = {}
    try:
        if suffix == '.xlsx':
            raw = _read_xlsx(data, formats)
        elif suffix == '.csv':
            raw = _read_csv(data)
        else:
            raise InputError('Выберите файл Excel (.xlsx) или CSV.')
    except InputError:
        raise
    except (BadZipFile, UnicodeError, csv.Error, KeyError, ValueError, OSError, IndexError, ParseError, TypeError, OverflowError, RuntimeError) as exc:
        raise InputError('Не удалось прочитать файл. Проверьте его формат и целостность.') from exc

    if not raw:
        raise InputError('Файл пуст.')
    if len(raw) > MAX_ROWS:
        raise InputError('В файле слишком много строк.')

    header = raw[0]
    while header and header[-1] in (None, ''):
        header.pop()
    headers = [str(value or '').strip() for value in header]
    rows = [(row_no, row) for row_no, row in enumerate(raw[1:], 2)
            if any(not is_empty(value) for value in row)]
    return Table(headers, rows, formats, suffix == '.csv')


def _read_xlsx(data, formats):
    with ZipFile(BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_XLSX:
            raise InputError('Распакованная книга превышает 100 МБ.')
    wb = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
    try:
        if len(wb.sheetnames) != 1 or len(wb.worksheets) != 1:
            raise InputError('В файле должен быть один лист.')
        ws = wb.worksheets[0]
        if (ws.max_row or 0) > MAX_ROWS or (ws.max_column or 0) > MAX_COLUMNS:
            raise InputError('В файле слишком много строк или столбцов.')
        raw = []
        for row_no, row in enumerate(ws, 1):
            if row_no > MAX_ROWS or len(row) > MAX_COLUMNS:
                raise InputError('В файле слишком много строк или столбцов.')
            values = []
            for column, cell in enumerate(row):
                # Формулу помечаем словарём, чтобы потом отклонить её с понятным сообщением.
                if cell.data_type == 'e':
                    raise InputError(f'Ошибка Excel в ячейке {cell.coordinate}.')
                values.append({'formula': cell.value} if cell.data_type == 'f' else cell.value)
                if column in (1, 2, 3):
                    formats[row_no, column] = cell.number_format or ''
            raw.append(values)
        return raw
    finally:
        wb.close()


def _read_csv(data):
    try:
        text = data.decode('utf-8-sig')
    except UnicodeError:
        text = data.decode('cp1251')
    # В заголовке процента и в числах могут встречаться запятые.
    match = re.search(r'[;,\t|]', text.partition('\n')[0])
    separator = match.group() if match else ';'
    if '\x00' in text:
        raise InputError('Проверьте кодировку CSV.')
    rows = []
    for row in csv.reader(StringIO(text, newline=''), delimiter=separator, strict=True):
        if len(rows) >= MAX_ROWS or len(row) > MAX_COLUMNS:
            raise InputError('В файле слишком много строк или столбцов.')
        rows.append(row)
    return rows


def check_headers(table, expected, year=None):
    years = [int(m[1]) for h in table.headers if (m := re.search(r'\((\d{4})\)$', h))]
    if years and any(y != year for y in years):
        raise InputError('Год в заголовке не совпадает с выбранным. Проверьте файл и год загрузки.')
    headers = [re.sub(r'\s*\(\d{4}\)$', '', h) for h in table.headers]
    if list(map(normalize_name, headers)) != list(map(normalize_name, expected)):
        raise InputError('Порядок столбцов в первой строке — ' + '; '.join(expected) + '.')


# --- Числа ---

def number(raw, metric, number_format=''):
    """Изменение угрозы приводится к доле: −30 % -> −0.3."""
    if isinstance(raw, (bool, dict)):
        raise InputError('Нужно готовое число. Формулы и логические значения не принимаются.')
    text = str(raw).strip().replace('−', '-').replace(' ', '').replace(' ', '')
    has_percent = text.endswith('%')
    if has_percent:
        text = text[:-1]
    try:
        value = Decimal(text.replace(',', '.'))
    except InvalidOperation as exc:
        raise InputError(f'«{raw}» не является числом.') from exc
    if not value.is_finite():
        raise InputError('Значение должно быть конечным числом.')

    if abs(value.adjusted()) > 300 or len(value.as_tuple().digits) > 100:
        raise InputError('Проверьте порядок и точность числа.')
    format_code = re.sub(r'"[^"]*"|\\.', '', number_format)
    excel_percent = not isinstance(raw, str) and '%' in format_code
    if metric == 'threat_change':
        # Ячейка Excel в процентном формате уже хранит долю, повторно не делим.
        if not excel_percent:
            value = shift_decimal(value, -2)
    elif has_percent or excel_percent:
        raise InputError('Для уровня угрозы и возможности контругроз нужны числа в исходной шкале.')

    if metric == 'threat_level' and not -1 <= value <= 0:
        raise InputError('Оценка уровня угрозы должна быть от −1 до 0.')
    if metric == 'counter_threat_capacity' and not 0 <= value <= 1:
        raise InputError('Возможность контругроз должна быть от 0 до 1.')
    return value


def checked_rows(table, headers, year=None):
    check_headers(table, headers, year)
    if not table.rows:
        raise InputError('В файле нет строк с данными.')
    seen = {}
    for n, row in table.rows:
        if any(not is_empty(v) for v in row[len(headers):]):
            raise InputError(f'Строка {n}. Лишние столбцы.')
        row = (row + [None] * len(headers))[:len(headers)]
        for i in range(headers.index('Элемент') + 1):
            if not isinstance(row[i], str) or not row[i].strip():
                raise InputError(f'Строка {n}. Заполните поле «{headers[i]}».')
            row[i] = clean_name(row[i])
            if len(row[i]) > 500 or re.search(r'[\x00-\x1f]', row[i]):
                raise InputError(f'Строка {n}. Проверьте название (до 500 символов без управляющих знаков).')
        name = row[headers.index('Элемент')]
        key = normalize_name(name)
        if key in seen:
            raise InputError(f'Строка {n}. Элемент «{name}» уже указан в строке {seen[key]}. '
                             'Названия должны быть уникальны во всём наборе.')
        seen[key] = n
        yield n, row


def normalize_chain(table):
    return [{'stage_name': stage, 'element_name': name}
            for n, (stage, name) in checked_rows(table, CHAIN_HEADERS)]


def normalize_facts(table, elements, year):
    by_name = {e['name_key']: e['id'] for e in elements}
    values, rows, loaded = {}, [], set()
    for n, row in checked_rows(table, HEADERS, year):
        # Убираем защитный апостроф при повторной загрузке собственной CSV-выгрузки.
        if table.csv_file and row[0].startswith(("''", "'=", "'+", "'-", "'@")):
            row[0] = row[0][1:]
        element = by_name.get(normalize_name(row[0]))
        if element is None:
            raise InputError(f'Строка {n}. Элемента «{row[0]}» нет в цепочке. Проверьте название и набор.')
        if element in loaded:
            raise InputError(f'Строка {n}. Повтор элемента после обработки CSV.')
        loaded.add(element)
        shown = [row[0]]
        for column, code in enumerate(METRICS, 1):
            raw = row[column]
            if is_empty(raw) or isinstance(raw, str) and not raw.strip():
                shown.append(None)
                continue
            try:
                value = number(raw, code, table.formats.get((n, column), ''))
            except InputError as exc:
                raise InputError(f'Строка {n}, столбец «{HEADERS[column]}». {exc}') from exc
            values[element, code] = value
            shown.append(display_value(value, code))
        rows.append(shown)
    if not values:
        raise InputError('В файле нет числовых значений. Данные не изменены.')
    return values, rows
