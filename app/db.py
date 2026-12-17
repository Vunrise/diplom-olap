from contextlib import contextmanager
import os
from pathlib import Path
import re

from dotenv import load_dotenv
import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')

LOCK_ID = 706501601


@contextmanager
def connection():
    """Соединение с базой. При выходе без ошибки транзакция фиксируется, при ошибке откатывается."""
    url = os.getenv('DATABASE_URL')
    if not url:
        raise RuntimeError('DATABASE_URL не задан. Создайте .env по инструкции запуска.')
    schema = os.getenv('DATABASE_SCHEMA', 'public')
    if not re.fullmatch('[a-z][a-z0-9_]*', schema):
        raise RuntimeError('Некорректное имя схемы DATABASE_SCHEMA.')
    with psycopg.connect(url, row_factory=dict_row, connect_timeout=5,
                         options=f'-c search_path={schema}') as conn:
        yield conn


def lock(conn):
    conn.execute('SELECT pg_advisory_xact_lock(%s)', (LOCK_ID,))
