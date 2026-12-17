from django import forms
from django.conf import settings


class UploadForm(forms.Form):
    file = forms.FileField()

    def clean_file(self):
        file = self.cleaned_data['file']
        if file and file.size > settings.MAX_UPLOAD_MB * 1024 * 1024:
            raise forms.ValidationError(f'Размер файла превышает {settings.MAX_UPLOAD_MB} МБ.')
        return file


class DatasetForm(UploadForm):
    name = forms.CharField(max_length=250)
    industry = forms.CharField(max_length=500)
    process = forms.CharField(max_length=1000)
    setup = forms.ChoiceField(choices=[('bis', 'Готовая цепочка'), ('file', 'Своя цепочка')])
    file = forms.FileField(required=False)


class AnnualForm(UploadForm):
    year = forms.IntegerField(min_value=1, max_value=9999)
    source = forms.CharField(max_length=2000)
