"""Manage approved network roots by editing configuration text, never SMB."""
import re
from pathlib import PureWindowsPath

from django import forms
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from .backup import mutation_lock
from .network_folder_models import NetworkFolder, NetworkFolderState
from .network_paths import configured_roots, unc


_HOST_LABEL = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z')


class NetworkFolderForm(forms.ModelForm):
    drive = forms.CharField(label='Буква диска', required=False, max_length=2, help_text='Например P:. Можно оставить пустым.')

    class Meta:
        model = NetworkFolder
        fields = ['name', 'path', 'drive', 'search_enabled']
        help_texts = {'search_enabled': 'Включайте только для папок, имена файлов которых доступны всем пользователям каталога.'}

    def clean_path(self):
        path = unc(self.cleaned_data['path'])
        if self.instance.pk and path == self.instance.path:
            # Previously approved legacy roots may use names older validation allowed.
            return path
        host, *parts = path[2:].split('\\')
        if len(host) > 253 or not all(_HOST_LABEL.fullmatch(label) for label in host.split('.')) or any(p != p.lstrip() for p in parts):
            raise forms.ValidationError('Укажите обычное имя сервера или IPv4-адрес и общую папку без начальных пробелов.')
        new = PureWindowsPath(path)
        others = NetworkFolder.objects.exclude(pk=self.instance.pk).values_list('path', flat=True)
        for other in map(PureWindowsPath, others):
            if new == other or new in other.parents or other in new.parents:
                raise forms.ValidationError('Этот путь уже добавлен или пересекается с другим корнем.')
        return path

    def clean_drive(self):
        drive = self.cleaned_data['drive'].upper()
        if not drive:
            return ''
        if re.fullmatch('[A-Z]', drive):
            drive += ':'
        if not re.fullmatch('[A-Z]:', drive):
            raise forms.ValidationError('Введите латинскую букву диска, например P:.')
        if NetworkFolder.objects.exclude(pk=self.instance.pk).filter(drive__iexact=drive).exists():
            raise forms.ValidationError('Эта буква диска уже используется.')
        return drive


def _page(request, *, form=None, editing=None):
    managed = NetworkFolderState.objects.filter(pk=1).exists()
    folders = NetworkFolder.objects.all() if managed else configured_roots()
    return render(request, 'catalog/network_folder_settings.html', {
        'heading': 'Настройки сетевых папок',
        'managed': managed, 'folders': folders, 'form': form or NetworkFolderForm(),
        'editing': editing,
    })


@staff_member_required
@require_http_methods(['GET', 'POST'])
@csrf_protect
@never_cache
def network_folder_settings(request):
    if request.method == 'GET':
        edit_id = request.GET.get('edit')
        if edit_id is None:
            return _page(request)
        if not re.fullmatch('[1-9][0-9]{0,17}', edit_id) or not NetworkFolderState.objects.filter(pk=1).exists():
            return HttpResponseBadRequest('Невозможно открыть эту запись.')
        folder = get_object_or_404(NetworkFolder, pk=int(edit_id))
        return _page(request, form=NetworkFolderForm(instance=folder), editing=folder)
    action = request.POST.get('action')
    with mutation_lock(), transaction.atomic():
        managed = NetworkFolderState.objects.filter(pk=1).exists()
        if action == 'activate':
            if not managed:
                NetworkFolder.objects.bulk_create([
                    NetworkFolder(name=root.name, path=root.path, drive=root.drive, search_enabled=root.search_enabled)
                    for root in configured_roots()
                ])
                NetworkFolderState.objects.create(pk=1)
                messages.success(request, 'Управление папками включено. Прежние записи сохранены.')
        elif managed and action in {'save', 'delete'}:
            value = request.POST.get('id', '')
            if value and not re.fullmatch('[1-9][0-9]{0,17}', value):
                return HttpResponseBadRequest('Неверная запись.')
            if action == 'delete' and not value:
                return HttpResponseBadRequest('Выберите папку.')
            folder = get_object_or_404(NetworkFolder, pk=int(value)) if value else None
            if action == 'delete':
                folder.delete()
                messages.success(request, 'Корень исключён из списка. Сохранённые ссылки и файлы не изменены.')
            else:
                form = NetworkFolderForm(request.POST, instance=folder)
                if not form.is_valid():
                    return _page(request, form=form, editing=folder)
                form.save()
                messages.success(request, 'Сетевой корень сохранён. Перезапуск не нужен.')
        else:
            return HttpResponseBadRequest('Неизвестное действие или управление ещё не включено.')
    return redirect('network_folder_settings')
