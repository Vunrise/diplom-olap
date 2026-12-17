"""Подготовка пустой базы. Прежнюю схему с версиями автоматически не меняем."""
import psycopg
from django.core.management.base import BaseCommand, CommandError

from app.db import ROOT, connection, lock
from app.storage import create_dataset


class Command(BaseCommand):
    def handle(self, *args, **options):
        try:
            with connection() as conn:
                lock(conn)
                if not conn.execute('SELECT current_schema AS name').fetchone()['name']:
                    raise CommandError('Проверьте имя схемы в .env.')
                if not conn.execute('SELECT 1 FROM pg_tables WHERE schemaname = current_schema').fetchone():
                    conn.execute((ROOT / 'schema.sql').read_text('utf-8'))
                elif not conn.execute("SELECT to_regclass('v_cube') AS view").fetchone()['view']:
                    raise CommandError('Другая структура базы. Используйте отдельную пустую базу или схему.')
                conn.execute('SELECT stage_id, element_id, metric_code, year, display_value FROM v_cube LIMIT 0')
                if not conn.execute('SELECT id FROM dataset LIMIT 1').fetchone():
                    create_dataset(conn, 'БИС К5016ВК01 · контрольный пример',
                                   'Микроэлектроника', 'Производство БИС К5016ВК01')
        except (psycopg.Error, RuntimeError) as exc:
            raise CommandError('Проверьте подключение к PostgreSQL, права и структуру базы.') from exc
        self.stdout.write('База данных готова.')
