"""Наборы данных, структура цепочки и замена годового файла."""
from collections import Counter

from .db import ROOT
from .importing import normalize_chain, normalize_name, read_table


def create_dataset(conn, name, industry, process, chain=None):
    if chain is None:
        template = ROOT / 'demo/Начальная_цепочка.csv'
        chain = normalize_chain(read_table(template.read_bytes(), template.name))
    dataset = conn.execute('INSERT INTO dataset(name, industry, process) VALUES (%s,%s,%s) RETURNING id',
                           (name, industry, process)).fetchone()['id']
    stages, positions = {}, Counter()
    for row in chain:
        key = normalize_name(row['stage_name'])
        if key not in stages:
            stages[key] = conn.execute('''
                INSERT INTO dim_stage(dataset_id, name, sort_order) VALUES (%s,%s,%s) RETURNING id
            ''', (dataset, row['stage_name'], len(stages) + 1)).fetchone()['id']
        positions[key] += 1
        element = row['element_name']
        conn.execute('''
            INSERT INTO dim_element(dataset_id, stage_id, name, name_key, sort_order)
            VALUES (%s,%s,%s,%s,%s)
        ''', (dataset, stages[key], element, normalize_name(element), positions[key]))
    return dataset


def elements(conn, dataset):
    return conn.execute('''
        SELECT e.id, e.name AS element_name, e.name_key, e.stage_id, s.name AS stage_name
        FROM dim_element e JOIN dim_stage s ON e.stage_id = s.id
        WHERE e.dataset_id = %s ORDER BY s.sort_order, e.sort_order
    ''', (dataset,)).fetchall()


def save_year(conn, dataset, year, filename, source, values):
    """При ошибке записи вся транзакция откатится вместе с удалением старого файла."""
    conn.execute('INSERT INTO dim_time VALUES (%s) ON CONFLICT DO NOTHING', (year,))
    conn.execute('DELETE FROM import_batch WHERE dataset_id = %s AND year = %s', (dataset, year))
    conn.execute('INSERT INTO import_batch(dataset_id, year, file_name, source_title) VALUES (%s,%s,%s,%s)',
                 (dataset, year, filename, source))
    with conn.cursor() as cursor:
        cursor.executemany('''
            INSERT INTO fact_threat(dataset_id, year, element_id, metric_code, value) VALUES (%s,%s,%s,%s,%s)
        ''', [(dataset, year, element, code, value) for (element, code), value in values.items()])
