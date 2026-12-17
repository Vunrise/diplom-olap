"""Однократный перенос актуальных годовых значений из прежней схемы."""
from itertools import groupby
import re

import psycopg
from django.core.management.base import BaseCommand, CommandError
from dotenv import dotenv_values
from psycopg.rows import dict_row

from app import storage
from app.db import ROOT, connection, lock
from app.importing import normalize_name


def transfer_dataset(old, new, dataset):
    chain = old.execute('''
        SELECT e.name AS element_name, s.name AS stage_name
        FROM dim_element e JOIN dim_stage s ON s.id = e.stage_id
        WHERE e.dataset_id = %s ORDER BY s.sort_order, e.sort_order
    ''', (dataset['id'],)).fetchall()
    if not chain or len({normalize_name(e['element_name']) for e in chain}) != len(chain):
        raise CommandError(f"В наборе «{dataset['name']}» нет элементов или повторяются названия.")
    key = storage.create_dataset(new, dataset['name'], dataset['industry'], dataset['process'], chain)
    ids = {e['name_key']: e['id'] for e in storage.elements(new, key)}
    records = old.execute('''
        SELECT year, element_name, metric_code, value, file_name, source_title
        FROM v_threat_data WHERE dataset_id = %s AND dataset_revision_id = %s
        ORDER BY year, import_batch_id
    ''', (dataset['id'], dataset['current_revision_id'])).fetchall()
    for year, group in groupby(records, lambda r: r['year']):
        if year is None:
            raise CommandError('Есть наблюдения без года. Перенос отменён. Загрузите файлы вручную.')
        rows = list(group)
        values = {(ids[normalize_name(r['element_name'])], r['metric_code']): r['value'] for r in rows}
        files = ', '.join(dict.fromkeys(r['file_name'] for r in rows))
        sources = ' / '.join(dict.fromkeys(r['source_title'] for r in rows))
        storage.save_year(new, key, year, files, sources, values)
    return len(records)


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument('old_env', help='Путь к .env прежней программы')

    def handle(self, *args, **options):
        config = dotenv_values(options['old_env'], interpolate=False, encoding='utf-8-sig')
        schema = config.get('DATABASE_SCHEMA', 'public')
        if not config.get('DATABASE_URL') or not re.fullmatch('[a-z][a-z0-9_]*', schema):
            raise CommandError('Проверьте путь к старому .env и параметры подключения.')
        try:
            params = f'-c search_path={schema} -c default_transaction_read_only=on'
            with psycopg.connect(config['DATABASE_URL'], row_factory=dict_row, connect_timeout=5,
                                 options=params) as old, connection() as new:
                old.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
                lock(new)
                if new.execute('SELECT 1 FROM pg_tables WHERE schemaname = current_schema').fetchone():
                    raise CommandError('Для переноса нужна пустая схема. Выполните его до первого запуска.')
                datasets = old.execute('SELECT * FROM dataset ORDER BY id').fetchall()
                new.execute((ROOT / 'schema.sql').read_text('utf-8'))
                total = sum(transfer_dataset(old, new, d) for d in datasets)
        except (psycopg.Error, RuntimeError) as exc:
            raise CommandError('Перенос отменён. Проверьте подключения, схему и данные.') from exc
        self.stdout.write(f'Перенесено наборов — {len(datasets)}, значений — {total}.')
