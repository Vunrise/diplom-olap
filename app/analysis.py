"""Срезы и сводная таблица по четырём измерениям представления v_cube."""
from statistics import median

from .importing import InputError

FIELDS = {'stage': 'stage_id', 'item': 'element_id', 'metric': 'metric_code', 'year': 'year'}
AXES = {'stage': 'Этапы', 'item': 'Элементы', 'year': 'Годы', 'metric': 'Показатели',
        'stage,item': 'Этапы и элементы', 'metric,year': 'Показатели и годы'}
OPERATIONS = {'minimum': 'Минимум', 'maximum': 'Максимум', 'count': 'Элементов с данными',
              'missing': 'Элементов без данных', 'source': 'Исходные значения'}


def conditions(dataset, selection):
    clauses, args = ['dataset_id = %s'], [dataset]
    for key, values in selection.items():
        clauses.append(FIELDS[key] + ' = ANY(%s)')
        args.append(values)
    return ' AND '.join(clauses), args


def observations(conn, dataset, selection, missing=False):
    where, args = conditions(dataset, selection)
    test = 'IS NULL' if missing else 'IS NOT NULL'
    return conn.execute(f'''
        SELECT * FROM v_cube WHERE {where} AND value {test}
        ORDER BY stage_order, element_order, metric_code, year
    ''', args).fetchall()


def aggregate(conn, dataset, selection, axes):
    """Каждая группа содержит один показатель одного года, включая ожидаемые строки без факта."""
    where, args = conditions(dataset, selection)
    columns = ', '.join(FIELDS[key] for key in axes)
    return conn.execute(f'''
        SELECT {columns}, COUNT(value) AS count, COUNT(*) - COUNT(value) AS missing,
               MIN(display_value) AS minimum, MAX(display_value) AS maximum, MIN(metric_code) AS code
        FROM v_cube WHERE {where}
        GROUP BY {columns}
        ORDER BY MIN(stage_order), MIN(element_order), MIN(metric_code), MIN(year)
    ''', args).fetchall()


def headings(keys, labels, selection, expanded):
    result = []
    for key in keys:
        title = ' / '.join(str(labels[k][value]) for k, value in key)
        stage = dict(key).get('stage') if len(key) == 1 else None
        result.append({'key': key, 'name': title, 'stage': stage})
        if stage and stage == expanded:
            for element in selection['item']:
                if labels['parent'][element] == stage:
                    result.append({'key': key + (('item', element),),
                                   'name': labels['item'][element], 'child': True})
    return result


def pivot(conn, context, selection):
    params, dataset = context['params'], context['dataset']['id']
    rows, columns = params['rows'].split(','), params['columns'].split(',')
    axes, operation = rows + columns, params['operation']
    if len(axes) != len(set(axes)):
        raise InputError('Выберите разные измерения для строк и столбцов.')
    if len(selection['metric']) > 1 and 'metric' not in axes:
        raise InputError('Выберите один показатель либо добавьте показатели на одну из осей.')
    if len(selection['year']) > 1 and 'year' not in axes:
        raise InputError('Выберите один год либо добавьте годы на одну из осей.')

    # Названия осей уже проверены по AXES. Ключ ячейки состоит из координат строки и столбца.
    can_expand = 'stage' in axes and 'item' not in axes
    expanded = next((s for s in selection['stage'] if str(s) == params.get('expand')), None) if can_expand else None
    labels = context['labels']
    row_keys, column_keys, cells = {}, {}, {}
    for group in aggregate(conn, dataset, selection, axes):
        r = tuple((k, group[FIELDS[k]]) for k in rows)
        c = tuple((k, group[FIELDS[k]]) for k in columns)
        row_keys[r] = column_keys[c] = True
        cells[r + c] = group

    if expanded:
        detail_axes = axes.copy()
        detail_axes.insert(axes.index('stage') + 1, 'item')
        for group in aggregate(conn, dataset, dict(selection, stage=[expanded]), detail_axes):
            cells[tuple((k, group[FIELDS[k]]) for k in detail_axes)] = group

    horizontal = headings(column_keys, labels, selection, expanded)
    vertical = headings(row_keys, labels, selection, expanded)
    if len(horizontal) * len(vertical) > 50000:
        raise InputError('Слишком большая таблица. Сузьте выборку по элементам или годам.')
    table = []
    for row in vertical:
        line = []
        for column in horizontal:
            key = row['key'] + column['key']
            group = cells.get(key)
            line.append(group)
            if not group:
                continue
            group['position'] = ','.join(f'{k}:{v}' for k, v in key)
            group['multiple'] = operation == 'source' and group['count'] > 1
            group['value'] = group['minimum'] if operation == 'source' else group[operation]
            if operation in ('count', 'missing'):
                group['code'] = None
            missing = operation == 'missing'
            group['linked'] = group['missing'] if missing else group['count']
            if group['linked'] and params.get('cell') == group['position']:
                detail = {**selection, **{k: [v] for k, v in key}}
                context['observations'] = observations(conn, dataset, detail, missing)
                context['detail_title'] = row['name'] + ' · ' + column['name']
        table.append((row, line))
    context.update(table=table, headings=horizontal, expanded=expanded, can_expand=can_expand)


def heatmap(conn, dataset, selection):
    code, year = selection['metric'][0], selection['year'][0]
    rows = conn.execute('''
        SELECT * FROM v_cube WHERE dataset_id = %s AND metric_code = %s AND year = %s
        ORDER BY stage_order, element_order
    ''', (dataset, code, year)).fetchall()
    # Шкала рассчитывается до фильтрации, чтобы цвет одного значения не менялся.
    values = [r['display_value'] for r in rows if r['value'] is not None]
    scale = [min(values), median(values), max(values)] if values else []
    stages, cells, positions = {}, {}, set()
    selected, items = set(selection['stage']), set(selection['item'])
    for r in rows:
        stage, position = r['stage_id'], r['element_order']
        if stage in selected and r['element_id'] in items:
            stages[stage] = r['stage_name']
            positions.add(position)
            cells[stage, position] = {'name': r['element_name'], 'value': r['display_value']}
    if len(stages) * len(positions) > 5000 or len(stages) > 80 or len(positions) > 200:
        raise InputError('Карта слишком велика. Уточните фильтр этапов или элементов.')
    matrix = [[cells.get((s, p)) for s in stages] for p in sorted(positions)]
    return {'stages': list(stages.values()), 'cells': matrix, 'scale': scale, 'metric': code,
            'file': rows[0]['file_name'] if rows else '', 'total': len(cells),
            'available': len(cells) - sum(c['value'] is None for c in cells.values())}
