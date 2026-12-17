"""Выгрузка наблюдений в CSV и Excel.

За один установленный год выгружается таблица в формате годового файла: её можно загрузить обратно.
За несколько периодов — список наблюдений с источниками.
"""
import csv
from decimal import Decimal
from io import BytesIO, StringIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .importing import HEADERS, METRICS, InputError

OBSERVATION_HEADERS = ['Элемент', 'Этап', 'Год', 'Показатель', 'Значение', 'Единица',
                       'Файл', 'Источник']
XLSX_TYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def export_data(elements, facts, periods, file_format):
    annual = len(periods) == 1

    if annual:
        year = periods[0]
        headers, rows = annual_table(elements, facts, year, as_excel=file_format == 'xlsx')
        filename = f'Угрозы_{year}'
    else:
        headers, rows = OBSERVATION_HEADERS, observation_table(facts)
        filename = 'Исходные_данные'

    if file_format == 'csv':
        return to_csv(headers, rows), filename + '.csv', 'text/csv; charset=utf-8'
    return to_xlsx(headers, rows, annual), filename + '.xlsx', XLSX_TYPE


def annual_table(elements, facts, year, as_excel):
    """Строка на каждый элемент, столбцы — три показателя. Пропуск остаётся пустой ячейкой."""
    headers = list(HEADERS)
    headers[2] += f' ({year:04d})'
    by_key = {(fact['element_id'], fact['metric_code']): fact for fact in facts}
    rows = []
    for element in elements:
        row = [element['element_name']]
        for metric in METRICS:
            fact = by_key.get((element['id'], metric))
            if fact is None:
                row.append(None)
            elif as_excel and metric == 'threat_change':
                row.append(fact['value'])  # в Excel доля с процентным форматом ячейки
            else:
                row.append(fact['display_value'])
        rows.append(row)
    return headers, rows


def observation_table(facts):
    rows = []
    for fact in facts:
        rows.append([
            fact['element_name'],
            fact['stage_name'],
            fact['year'],
            fact['metric_name'],
            fact['display_value'],
            '%' if fact['metric_code'] == 'threat_change' else 'Исходная шкала',
            fact['file_name'],
            fact['source_title'],
        ])
    return rows


def csv_value(value):
    if isinstance(value, Decimal):
        return format(value, 'f')
    # Текст, который Excel принял бы за формулу, экранируем апострофом.
    if isinstance(value, str) and value.startswith("'"):
        return "'" + value
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')):
        return "'" + value
    return value


def to_csv(headers, rows):
    stream = StringIO(newline='')
    writer = csv.writer(stream, delimiter=';')
    writer.writerow(headers)
    for row in rows:
        writer.writerow([csv_value(value) for value in row])
    return ('﻿' + stream.getvalue()).encode('utf-8')


def to_xlsx(headers, rows, annual):
    wb = Workbook()
    ws = wb.active
    ws.title = 'Данные'
    ws.append(headers)
    for row in rows:
        ws.append(row)

    for row in ws:
        for cell in row:
            cell.font = Font(name='Arial', size=11)
            cell.alignment = Alignment(vertical='center', wrap_text=True)
            if isinstance(cell.value, str):
                cell.data_type = 's'  # текст вроде «=…» не должен стать формулой
            if isinstance(cell.value, (int, float, Decimal)):
                cell.number_format = '0.###############'
            if annual and cell.column == 3 and cell.row > 1:
                cell.number_format = '0.###############%'
    for cell in ws[1]:
        cell.font = Font(name='Arial', size=11, bold=True)
        cell.fill = PatternFill('solid', fgColor='E9EDFF')
    for index in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(index)].width = 45 if index == 1 else 28
    ws.row_dimensions[1].height = 36
    ws.freeze_panes = 'A2'
    ws.auto_filter.ref = ws.dimensions

    stream = BytesIO()
    wb.save(stream)
    wb.close()
    return stream.getvalue()


def export_pivot(context, fmt):
    """Выгружаем видимые строки, включая раскрытый этап. Изменение угрозы выводим в процентах."""

    if fmt not in ('xlsx', 'csv'):
        raise InputError('Выберите Excel или CSV.')
    params = context['params']
    caption = [context['operations'][params['operation']]]
    for key, _, options, chosen, _ in context['filters']:
        if key in ('metric', 'year') and len(chosen) == 1:
            caption.append(str(dict(options)[chosen[0]]))
    headers = [' · '.join(caption)] + [h['name'] for h in context['headings']]
    rows = []
    for heading, cells in context['table']:
        row = [('    ' if heading.get('child') else '') + heading['name']]
        for cell in cells:
            if cell and cell['multiple']:
                row.append(f"Наблюдений — {cell['count']}")
            else:
                row.append(cell['value'] if cell else None)
        rows.append(row)
    if fmt == 'csv':
        return to_csv(headers, rows), 'Сводная.csv', 'text/csv; charset=utf-8'
    return to_xlsx(headers, rows, False), 'Сводная.xlsx', XLSX_TYPE
