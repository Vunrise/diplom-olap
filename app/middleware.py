from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.deprecation import MiddlewareMixin


def csrf_error(request, reason=''):
    return render(request, 'error.html', {'message': 'Обновите страницу и повторите отправку формы.'}, status=403)


class RequestLimits(MiddlewareMixin):
    def process_request(self, request):
        length = request.META.get('CONTENT_LENGTH')
        if length and length.isdecimal() and int(length) > settings.DATA_UPLOAD_MAX_MEMORY_SIZE:
            return HttpResponse('Размер файла превышает допустимый.', status=413, content_type='text/plain')
