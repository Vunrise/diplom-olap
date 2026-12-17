"""Подписи для таблиц и поля, которые сохраняют выбор при переходах."""
from decimal import Decimal

from django import template
from django.utils.html import format_html_join

from app.importing import HEADERS, METRICS

register = template.Library()
LABELS = dict(zip(METRICS, HEADERS[1:]))


@register.filter
def metric(code):
    return LABELS.get(code, code)


@register.filter
def number(value, code=None):
    if value is None or value == '':
        return 'Нет данных'
    text = format(Decimal(str(value)), 'f')
    if '.' in text:
        text = text.rstrip('0').rstrip('.')
    return text.replace('.', ',') + (' %' if code == 'threat_change' else '')


@register.simple_tag
def hidden_fields(params, exclude=''):
    skip = exclude.split()
    return format_html_join('', '<input type="hidden" name="{}" value="{}">',
                            ((key, value) for key, values in params.lists() if key not in skip for value in values))
