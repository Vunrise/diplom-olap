"""Страницы приложения и обработка загрузки файлов."""
from collections import Counter
from hashlib import sha256
from urllib.parse import quote

import psycopg
from django.core import signing
from django.core.paginator import Paginator
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, QueryDict
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from . import analysis, exporting, storage
from .db import ROOT, connection
from .forms import AnnualForm, DatasetForm
from .importing import HEADERS, InputError, METRICS, normalize_chain, normalize_facts, read_table
from .templatetags.display import LABELS

PAGES = {'overview': ('Обзор', 'home'), 'facts': ('Данные', 'data'), 'pivot': ('Анализ', 'analysis'),
         'heatmap': ('Тепловая карта', 'map'), 'import': ('Загрузка', 'upload')}
TITLES = {'overview': 'Обзор данных', 'facts': 'Исходные данные', 'pivot': 'Многомерный анализ',
          'heatmap': 'Тепловая карта', 'import': 'Загрузка данных'}


def context_for(conn, request):
    page = request.resolver_match.url_name
    datasets = conn.execute('SELECT * FROM dataset ORDER BY id').fetchall()
    if not datasets:
        raise InputError('Нет наборов данных. Выполните команду prepare.')
    key = request.GET.get('dataset', str(datasets[0]['id']))
    dataset = next((d for d in datasets if str(d['id']) == key), None)
    if not dataset:
        raise InputError('Набор не найден. Вернитесь к обзору.')
    params = QueryDict(mutable=True)
    params['dataset'] = key
    elements = storage.elements(conn, dataset['id'])
    files = conn.execute('SELECT * FROM import_batch WHERE dataset_id = %s ORDER BY year',
                         (dataset['id'],)).fetchall()
    labels = {'stage': {e['stage_id']: e['stage_name'] for e in elements},
              'item': {e['id']: e['element_name'] for e in elements},
              'parent': {e['id']: e['stage_id'] for e in elements},
              'year': {f['year']: f['year'] for f in files}, 'metric': LABELS}
    return {'page': page, 'pages': PAGES, 'title': TITLES[page], 'params': params,
            'datasets': datasets, 'dataset': dataset, 'elements': elements, 'files': files, 'labels': labels}


def filters(request, context):
    page, params, labels = context['page'], context['params'], context['labels']
    fields, selection = [], {}
    for key in analysis.FIELDS:
        options = labels[key]
        selected = set(request.GET.getlist(key)) - {''}
        if not selected and options:
            if key == 'metric' and page != 'facts':
                selected = {next(iter(options))}
            if key == 'year' and page == 'heatmap':
                selected = {str(max(options))}
        values = [v for v in options if not selected or str(v) in selected]
        if selected and len(values) != len(selected):
            raise InputError('Фильтр содержит недоступные значения. Вернитесь к обзору и заново выберите набор.')
        single = page == 'heatmap' and key in ('metric', 'year')
        if single and options and len(values) != 1:
            raise InputError('Для карты выберите один показатель и один год.')
        selection[key] = values
        if selected and (key == 'metric' or single or len(values) < len(options)):
            params.setlist(key, [str(v) for v in values] or [''])
        fields.append((key, analysis.AXES[key], options.items(), values, single))
    context.update(filters=fields, filtered=any(k in request.GET for k in analysis.FIELDS))
    return selection


def overview(conn, context):
    groups = conn.execute('''
        SELECT year, metric_name, COUNT(value) AS available, COUNT(*) AS expected
        FROM v_cube WHERE dataset_id = %s GROUP BY year, metric_name ORDER BY year, metric_name
    ''', (context['dataset']['id'],)).fetchall()
    counts = Counter(e['stage_id'] for e in context['elements'])
    stages = [{'name': name, 'count': counts[key]} for key, name in context['labels']['stage'].items()]
    context.update(groups=groups, stages=stages, total=sum(g['available'] for g in groups),
                   years_label=', '.join(map(str, context['labels']['year'])) or 'Не заданы')


def attachment(data, name, mime):
    return HttpResponse(data, content_type=mime,
                        headers={'Content-Disposition': "attachment; filename*=UTF-8''" + quote(name)})


def facts(conn, request, context, selection):
    records = analysis.observations(conn, context['dataset']['id'], selection)
    if 'download' in request.GET:
        fmt = request.GET['download']
        if fmt not in ('xlsx', 'csv'):
            raise Http404
        items, stages = set(selection['item']), set(selection['stage'])
        elements = [e for e in context['elements'] if e['id'] in items and e['stage_id'] in stages]
        return attachment(*exporting.export_data(elements, records, selection['year'], fmt))
    context['annual'] = len(selection['year']) == 1
    context['result'] = Paginator(records, 100).get_page(request.GET.get('p'))


def pivot(conn, request, context, selection):
    params = context['params']
    for key, default, choices in [('rows', 'stage', analysis.AXES), ('columns', 'year', analysis.AXES),
                                  ('operation', 'minimum', analysis.OPERATIONS)]:
        value = request.GET.get(key, default)
        if value not in choices:
            raise InputError('Проверьте параметры сводной таблицы.')
        params[key] = value
    if 'swap' in request.GET:
        params['rows'], params['columns'] = params['columns'], params['rows']
    for key in ('expand', 'cell', 'chart_item', 'chart_metric'):
        if key in request.GET:
            params[key] = request.GET[key]
    context.update(axes=analysis.AXES, operations=analysis.OPERATIONS)
    try:
        analysis.pivot(conn, context, selection)
    except InputError as exc:
        context['pivot_error'] = str(exc)

    if 'download' in request.GET:
        if not context.get('table'):
            raise InputError('Нет сводной таблицы для выгрузки.')
        return attachment(*exporting.export_pivot(context, request.GET['download']))

    # График показывает все годы, даже когда таблица ограничена одним годом.
    items = context['labels']['item']
    item = next((i for i in items if str(i) == params.get('chart_item')), next(iter(items)))
    code = params.get('chart_metric', 'threat_change')
    if code not in LABELS:
        raise InputError('Неизвестный показатель графика.')
    chart = conn.execute('''
        SELECT year, display_value FROM v_cube
        WHERE dataset_id = %s AND element_id = %s AND metric_code = %s ORDER BY year
    ''', (context['dataset']['id'], item, code)).fetchall()
    context.update(chart=chart, chart_item=item, chart_metric=code)


# --- Создание набора и загрузка годового файла ---

def create_dataset(conn, request):
    form = DatasetForm(request.POST, request.FILES)
    if not form.is_valid():
        raise InputError(' '.join(form.errors.get('file', [])) or 'Заполните все поля набора.')
    data = form.cleaned_data
    chain = None
    if data['setup'] == 'file':
        file = data['file']
        if not file:
            raise InputError('Выберите файл с этапами и элементами.')
        chain = normalize_chain(read_table(file.read(), file.name))
    key = storage.create_dataset(conn, data['name'], data['industry'], data['process'], chain)
    return redirect(f'/import/?dataset={key}&created=1')


def annual_file(conn, request, context):
    form = AnnualForm(request.POST, request.FILES)
    if not form.is_valid():
        raise InputError(' '.join(form.errors.get('file', [])) or 'Проверьте год и источник данных.')
    dataset = context['dataset']['id']
    data = form.cleaned_data
    file, year, source = data['file'], data['year'], data['source']
    raw = file.read()
    values, rows = normalize_facts(read_table(raw, file.name), context['elements'], year)
    saving = request.POST.get('action') == 'save'
    if saving:
        conn.execute('SELECT id FROM dataset WHERE id = %s FOR UPDATE', (dataset,))
    current = conn.execute('SELECT id FROM import_batch WHERE dataset_id = %s AND year = %s',
                           (dataset, year)).fetchone()
    # Сохранить можно только проверенный файл, пока данные этого года не изменились.
    check = [dataset, year, source, file.name, sha256(raw).hexdigest(), current]
    if saving:
        try:
            checked = signing.loads(request.POST.get('token', ''), max_age=3600)
        except signing.BadSignature:
            checked = None
        if checked != check:
            raise InputError('Файл, параметры или данные в базе изменились. Повторите проверку.')
        if current and request.POST.get('confirm') != 'on':
            raise InputError('Подтвердите замену данных за выбранный год.')
        storage.save_year(conn, dataset, year, file.name, source, values)
        return redirect(f'/import/?dataset={dataset}&saved={year}')

    previous = conn.execute('SELECT element_id, metric_code FROM fact_threat WHERE dataset_id = %s AND year = %s',
                            (dataset, year)).fetchall()
    removed = sum((r['element_id'], r['metric_code']) not in values for r in previous)
    return render(request, 'preview.html', {
        'year': year, 'filename': file.name, 'headers': HEADERS, 'rows': rows[:25], 'count': len(rows),
        'total': len(values), 'missing': len(context['elements']) * len(METRICS) - len(values),
        'removed': removed, 'current': current, 'token': signing.dumps(check),
    })


@require_http_methods(['GET', 'POST'])
def page(request):
    context = {}
    try:
        with connection() as conn:
            if request.method == 'GET':
                conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
            context = context_for(conn, request)
            name = context['page']
            if request.method == 'POST':
                if name != 'import':
                    raise Http404
                if request.POST.get('action') == 'create':
                    return create_dataset(conn, request)
                if request.POST.get('action') not in ('preview', 'save'):
                    raise InputError('Выберите действие загрузки.')
                return annual_file(conn, request, context)
            if name == 'overview':
                overview(conn, context)
            elif name != 'import':
                selection = filters(request, context)
                if name in ('facts', 'pivot'):
                    view = facts if name == 'facts' else pivot
                    result = view(conn, request, context, selection)
                    if result is not None:
                        return result
                elif context['files']:
                    try:
                        context['map_data'] = analysis.heatmap(conn, context['dataset']['id'], selection)
                    except InputError as exc:
                        context['map_error'] = str(exc)
    except InputError as exc:
        if request.POST.get('action') == 'preview':
            return HttpResponse(str(exc), content_type='text/plain', status=422)
        if context.get('page') == 'import':
            context['error'] = str(exc)
        else:
            return render(request, 'error.html', {'message': str(exc)}, status=422)
    except (psycopg.Error, RuntimeError):
        return render(request, 'error.html', {'message': 'Проверьте подключение и структуру базы.'}, status=503)
    return render(request, name + '.html', context, status=422 if context.get('error') else 200)


def health(request):
    try:
        with connection() as conn:
            conn.execute('SELECT 1 FROM v_cube LIMIT 1')
    except (psycopg.Error, RuntimeError):
        return JsonResponse({'status': 'error'}, status=503)
    return JsonResponse({'status': 'ok', 'edition': 'olap-django-simple', 'database': 'available'})


def demo_file(request, name):
    if name not in ('Угрозы_2025.xlsx', 'Начальная_цепочка.csv'):
        raise Http404
    return FileResponse((ROOT / 'demo' / name).open('rb'), as_attachment=True, filename=name)
