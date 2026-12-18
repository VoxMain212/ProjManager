"""One directory per request; only signed children of administrator-defined shares."""
import os
import stat
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import PureWindowsPath
from threading import BoundedSemaphore

from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .models import Project, ProjectLink
from .network_paths import MAX_PATH, roots, unc, valid_part

# Slow or disconnected SMB shares must not exhaust the web server's worker pool.
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='project-folders')
_slots = BoundedSemaphore(2)


def _recent():
    # Saved paths are text suggestions, NEVER additional filesystem roots.
    projects = Project.objects.filter(archived=False, customer__archived=False).exclude(folder_path='')
    links = ProjectLink.objects.filter(project__archived=False, project__customer__archived=False)
    result = {}
    for qs, field in ((projects, 'folder_path'), (links, 'path')):
        for value in qs.order_by('-pk').values_list(field, flat=True)[:20]:
            try:
                path = unc(value)
            except ValidationError:
                continue
            result.setdefault(path.casefold(), path)
    return list(result.values())


def _plain_directory(info):
    blocked = stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_HIDDEN
    return stat.S_ISDIR(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & blocked


class FolderBrowsingUnavailable(OSError):
    pass


def _children(root, parts):
    if os.name != 'nt':
        raise FolderBrowsingUnavailable('Windows required')
    target = PureWindowsPath(root, *parts)
    # Check every component again on navigation, not just at listing time.
    for folder in (*reversed(target.parents), target):
        info = os.lstat(folder)
        if not stat.S_ISDIR(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise OSError('Not a plain directory')
    if PureWindowsPath(os.path.realpath(target, strict=True)) != target:
        raise OSError('Redirected folder')
    names = []
    skipped = False
    with os.scandir(target) as entries:
        for index, entry in enumerate(entries):
            if index >= 2000 or len(names) >= 300:
                skipped = True
                break
            if not valid_part(entry.name):
                continue
            try:
                if not _plain_directory(entry.stat(follow_symlinks=False)):
                    continue
            except OSError:
                skipped = True
                continue
            if len(str(target / entry.name)) > MAX_PATH or len(parts) >= 40:
                skipped = True
                continue
            names.append(entry.name)
    return sorted(names, key=str.casefold), skipped


def _bounded_children(root, parts):
    if not _slots.acquire(blocking=False):
        raise TimeoutError
    try:
        job = _pool.submit(_children, root, parts)
    except Exception:
        _slots.release()
        raise
    job.add_done_callback(lambda future: _slots.release())
    return job.result(timeout=5)


@login_required
@require_POST
@never_cache
def folder_choices(request):
    configured = roots()
    salt = f'catalog.project-folder.{request.user.pk}'

    def token(path, parts):
        return signing.dumps([path, parts], salt=salt)

    key = request.POST.get('token')
    if key is None:
        return JsonResponse({
            'roots': [{'name': r.name, 'path': r.path, 'token': token(r.path, [])} for r in configured],
            'recent': _recent(),
        })
    try:
        if len(key) > 18000:
            raise signing.BadSignature
        path, parts = signing.loads(key, salt=salt, max_age=900)
        if not any(r.path == path for r in configured) or not all(map(valid_part, parts)):
            raise signing.BadSignature
    except signing.BadSignature:
        return JsonResponse({'error': 'Список устарел. Откройте выбор папки заново.'}, status=400)
    try:
        names, skipped = _bounded_children(path, parts)
    except TimeoutError:
        return JsonResponse({'error': 'Сеть занята или не отвечает. Повторите попытку позже.'}, status=503)
    except FolderBrowsingUnavailable:
        return JsonResponse({'error': 'Просмотр сетевых папок доступен на сервере Windows. Вставьте полный путь вручную.'}, status=503)
    except OSError as exc:
        code = getattr(exc, 'winerror', None)
        if isinstance(exc, PermissionError) or code == 5:
            error = 'Нет доступа. Проверьте права учётной записи, под которой работает сервер.'
        elif code in (53, 67):
            error = 'Сетевой ресурс не найден. Проверьте имя сервера и общей папки.'
        elif isinstance(exc, FileNotFoundError):
            error = 'Папка не найдена. Возможно, её перенесли или переименовали.'
        else:
            error = 'Не удалось открыть папку. Проверьте доступ сервера к сетевому ресурсу.'
        return JsonResponse({'error': error}, status=503)
    return JsonResponse({
        'path': '\\'.join([path, *parts]),
        'folders': [{'name': n, 'token': token(path, parts + [n])} for n in names],
        'skipped': skipped,
    })
