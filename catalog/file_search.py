"""Authenticated, opt-in UNC filename search; never opens or serves file content."""
import os
import stat
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import PureWindowsPath
from threading import BoundedSemaphore
from time import monotonic

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .network_paths import MAX_PATH, roots, valid_part

MAX_ROOTS = 4
MAX_ENTRIES = 6000
MAX_DEPTH = 12
MAX_RESULTS = 80
MAX_QUERY = 120
WALK_SECONDS = 4
WAIT_SECONDS = 5
WINDOWS = os.name == 'nt'
_slots = BoundedSemaphore(2)
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='network-file-search')

_BLOCKED = (
    stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_HIDDEN
    | stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_OFFLINE
)


def _plain(info, kind):
    return kind(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & _BLOCKED


def _validate_windows_path(target):
    # The UNC anchor is the server/share, not a local drive or a browser input.
    for folder in (*reversed(target.parents), target):
        if not _plain(os.lstat(folder), stat.S_ISDIR):
            raise OSError('Non-plain directory')
    if PureWindowsPath(os.path.realpath(target, strict=True)) != target:
        raise OSError('Redirected directory')


def _walk(root_paths, query, *, validate=_validate_windows_path):
    """Scan only approved roots, with one shared time/entry budget."""
    deadline = monotonic() + WALK_SECONDS
    matches, used = [], 0
    partial = len(root_paths) > MAX_ROOTS
    pending = [(path, 0) for path in reversed(root_paths[:MAX_ROOTS])]
    while pending:
        if monotonic() >= deadline:
            return matches, True
        target, depth = pending.pop()
        try:
            validate(target)
            with os.scandir(target) as entries:
                # Reject redirects detected while opening the enumeration.
                validate(target)
                for entry in entries:
                    if used >= MAX_ENTRIES or monotonic() >= deadline:
                        return matches, True
                    used += 1
                    if not valid_part(entry.name):
                        continue
                    child = target / entry.name
                    if len(str(child)) > MAX_PATH:
                        partial = True
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        partial = True
                        continue
                    if _plain(info, stat.S_ISDIR):
                        if depth < MAX_DEPTH:
                            pending.append((child, depth + 1))
                        else:
                            partial = True
                    elif _plain(info, stat.S_ISREG) and query in entry.name.casefold():
                        matches.append((entry.name, str(child)))
                        if len(matches) >= MAX_RESULTS:
                            return matches, True
        except OSError:
            partial = True
    return matches, partial


def _bounded_search(root_paths, query):
    if not _slots.acquire(blocking=False):
        raise TimeoutError
    try:
        job = _pool.submit(_walk, root_paths, query)
    except Exception:
        _slots.release()
        raise
    job.add_done_callback(lambda future: _slots.release())
    return job.result(timeout=WAIT_SECONDS)


@login_required
@require_http_methods(['GET', 'POST'])
@never_cache
def network_file_search(request):
    configured = [
        PureWindowsPath(root.path)
        for root, item in zip(roots(), settings.PROJECT_FOLDERS)
        if item.get('search_enabled') is True
    ]
    configured = list(dict.fromkeys(configured))
    ready = bool(configured) and WINDOWS
    context = {'ready': ready}
    if not configured:
        context['notice'] = 'Поиск по сетевым папкам не включён в настройках.'
    elif not ready:
        context['notice'] = 'Поиск по сетевым папкам доступен на сервере Windows.'
    if ready and request.method == 'POST':
        query = request.POST.get('q', '').strip()
        context['query'] = query[:MAX_QUERY]
        if not 3 <= len(query) <= MAX_QUERY or any(ord(char) < 32 for char in query):
            context['notice'] = 'Введите от 3 до 120 символов имени файла.'
            return render(request, 'catalog/network_file_search.html', context, status=400)
        try:
            rows, partial = _bounded_search(configured, query.casefold())
        except TimeoutError:
            context['notice'] = 'Сеть занята или не отвечает. Повторите попытку позже.'
            return render(request, 'catalog/network_file_search.html', context, status=503)
        context.update(searched=True, matches=sorted(rows, key=lambda row: (row[0].casefold(), row[1].casefold())), partial=partial)
    return render(request, 'catalog/network_file_search.html', context)
