"""Parse text only. Never resolve a user-supplied path on the web server."""
import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.validators import URLValidator

UNC_HINT = r'Укажите сетевой путь вида \\сервер\общая папка\проект.'
MAX_PATH = 1000


def valid_part(part):
    # Exclude device names and names Windows would trim or reinterpret.
    return (0 < len(part) <= 255 and not part.endswith(('.', ' '))
            and not re.search(r'[<>:"/\\|?*\x00-\x1f]', part)
            and not re.fullmatch(r'(?i:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³]) *', part.split('.')[0]))


def unc(value):
    if not value.startswith('\\\\'):
        raise ValidationError(UNC_HINT)
    parts = value[2:].rstrip('\\').split('\\')
    if len(parts) < 2 or not all(map(valid_part, parts)) or '@' in parts[0] or ' ' in parts[0]:
        raise ValidationError(UNC_HINT)
    path = '\\\\' + '\\'.join(parts)
    if len(path) > MAX_PATH:
        raise ValidationError('Сетевой путь длиннее 1000 символов.')
    return path


@dataclass(frozen=True)
class Root:
    name: str
    path: str
    drive: str
    search_enabled: bool = False


def configured_roots():
    """Read legacy configuration without touching the application database."""
    return _parse_roots(settings.PROJECT_FOLDERS)


def roots():
    """Use managed roots once activated, even if the administrator deletes them all."""
    from .network_folder_models import NetworkFolder, NetworkFolderState

    if NetworkFolderState.objects.filter(pk=1).exists():
        rows = list(NetworkFolder.objects.order_by('pk').values('name', 'path', 'drive', 'search_enabled'))
        return _parse_roots(rows)
    return configured_roots()


def _parse_roots(config):
    if not isinstance(config, list):
        raise ImproperlyConfigured('project_folders: нужен список сетевых папок.')
    result = []
    for i, item in enumerate(config):
        try:
            path = unc(item['path'])
            drive = item.get('drive', '').upper()
            name = item.get('name', path)
            if not isinstance(name, str) or not name.strip():
                raise ValueError
            if drive and (not re.fullmatch('[A-Z]:', drive) or any(root.drive == drive for root in result)):
                raise ValueError
        except (AttributeError, KeyError, TypeError, ValidationError, ValueError) as exc:
            raise ImproperlyConfigured(
                f'project_folders[{i}]: проверь имя, UNC-путь и уникальность буквы диска (например P:).'
            ) from exc
        result.append(Root(name, path, drive, item.get('search_enabled') is True))
    return result


def normalize_path(value, *, allow_web=False):
    text = value.strip()
    if not text:
        return ''
    if len(text) >= 2 and text[0] in ('"', "'") and text[-1] == text[0]:
        text = text[1:-1]
    if re.search(r'[\x00-\x1f]', text):
        raise ValidationError(UNC_HINT)
    if allow_web and re.match('https?://', text, re.I):
        URLValidator(schemes=['http', 'https'])(text)
        return text
    if re.match(r'(file|smb):', text, re.I):
        try:
            uri = urlsplit(text)
            if uri.query or uri.fragment or any(char in uri.netloc for char in ('@', '%', chr(92))):
                raise ValueError
            if re.search(r'%(?![0-9A-Fa-f]{2})|%(?:2f|5c)', uri.path, re.I):
                raise ValueError
            if uri.scheme == 'smb' and not uri.netloc:
                raise ValueError
            if not uri.netloc and not re.match(r'^/[a-zA-Z]:/', uri.path):
                raise ValueError
            text = ('//' + uri.netloc if uri.netloc else '') + unquote(uri.path, errors='strict')
        except ValueError as exc:
            raise ValidationError(UNC_HINT) from exc
        if uri.scheme == 'file' and re.match('^/[a-zA-Z]:/', text):
            text = text[1:]
    text = text.replace('/', '\\')
    if text.lower().startswith('\\\\?\\unc\\'):
        text = '\\\\' + text[8:]
    if re.match(r'^[a-zA-Z]:\\', text):
        for root in roots():
            if root.drive == text[:2].upper():
                return unc(root.path + text[2:])
        raise ValidationError(
            'Неизвестно, какой общей папке соответствует диск %(drive)s. '
            'Выберите папку из списка или вставьте полный путь вида \\\\сервер\\папка.',
            params={'drive': text[:2]},
        )
    return unc(text)
