"""Consistent local SQLite and attachment backups."""
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from filelock import FileLock


def mutation_lock():
    return FileLock(str(settings.DATA_DIR / 'attachments.lock'), timeout=120)


def backup_dir():
    return Path(os.environ.get('PROJMANAGER_BACKUP_DIR', settings.BASE_DIR / 'backups'))


def _status(directory, state, message):
    temp = directory / '.status.tmp'
    temp.write_text(json.dumps({'state': state, 'message': message, 'time': datetime.now().astimezone().isoformat()}, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, directory / 'status.json')


_BACKUP_NAME = re.compile(r'backup-[0-9]{8}-[0-9]{6}-[0-9]{6}\.zip')
_WINDOWS_DEVICE = re.compile(r'(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])', re.I)


def _checked_parts(name):
    """Only portable relative paths, including when inspecting on Linux for Windows."""
    if not isinstance(name, str):
        raise ValueError('Недопустимый путь к вложению')
    parts = name.split('/')
    for part in parts:
        if (not part or part.endswith((' ', '.'))
                or any(c in '\\:*?"<>|' or ord(c) < 32 for c in part)
                or _WINDOWS_DEVICE.fullmatch(part.split('.')[0].rstrip(' '))):
            raise ValueError('Недопустимый путь к вложению')
    return parts


def _snapshot_files(connection):
    if (connection.execute('PRAGMA integrity_check').fetchone() != ('ok',)
            or connection.execute('PRAGMA foreign_key_check').fetchone() is not None):
        raise ValueError('Проверка базы данных завершилась ошибкой')
    files = {}
    seen = set()
    for (name,) in connection.execute('SELECT file FROM catalog_attachment'):
        parts = _checked_parts(name)
        if name.casefold() in seen and name not in files:
            raise ValueError('Конфликт имён вложений')
        seen.add(name.casefold())
        files[name] = parts
    return files


def backup_archives(directory):
    return sorted(
        (p for p in directory.glob('backup-*.zip')
         if _BACKUP_NAME.fullmatch(p.name) and not p.is_symlink() and p.is_file()),
        reverse=True,
    )


def create_backup(database, media_root, destination, keep=3, *, not_before=None):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with FileLock(str(destination / '.backup.lock'), timeout=120):
        # The freshness check shares the CLI/manual lock: two live processes
        # cannot both create the same scheduled copy.
        if not_before is not None and any(
            p.stat().st_mtime >= not_before for p in backup_archives(destination)
        ):
            return None
        return _create_backup(database, media_root, destination, keep)


def _create_backup(database, media_root, destination, keep):
    database, media_root, destination = Path(database), Path(media_root), Path(destination)
    if keep < 1:
        raise ValueError('Необходимо хранить хотя бы одну копию')
    destination.mkdir(parents=True, exist_ok=True)
    temporary_archive = destination / ('.backup-' + uuid4().hex + '.tmp')
    try:
        if not database.is_file():
            raise FileNotFoundError('Файл базы данных не найден')
        with mutation_lock(), tempfile.TemporaryDirectory(prefix='projmanager-backup-', dir=destination) as tmp:
            snapshot = Path(tmp) / 'db.sqlite3'
            # sqlite3.Connection.__exit__ commits but does not close file handles on Windows.
            with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
                filenames = _snapshot_files(target)
            with zipfile.ZipFile(temporary_archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
                archive.write(snapshot, 'db.sqlite3')
                for name, parts in sorted(filenames.items()):
                    source_path = media_root.joinpath(*parts).resolve()
                    if not source_path.is_relative_to(media_root.resolve()) or not source_path.is_file():
                        raise FileNotFoundError(f'Вложение недоступно: {name}')
                    archive.write(source_path, 'uploads/' + name)
        with zipfile.ZipFile(temporary_archive) as archive:
            if archive.testzip() is not None:
                raise ValueError('Проверка архива завершилась ошибкой')
        filename = 'backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.zip'
        final = destination / filename
        os.replace(temporary_archive, final)
        previous = sorted(
            (p for p in destination.glob('backup-*.zip')
             if p != final and _BACKUP_NAME.fullmatch(p.name) and not p.is_symlink() and p.is_file()),
            reverse=True,
        )
        for old in previous[keep - 1:]:
            old.unlink()
        _status(destination, 'ok', f'Создана копия {final.name}')
        return final
    except Exception as exc:
        temporary_archive.unlink(missing_ok=True)
        try:
            _status(destination, 'error', str(exc))
        except OSError:
            pass
        raise


def _archive_members(archive):
    members, seen = {}, set()
    for info in archive.infolist():
        name = info.filename.removesuffix('/')
        parts = _checked_parts(name)
        if info.orig_filename != info.filename or name.casefold() in seen:
            raise ValueError('Некорректное или повторяющееся имя в архиве')
        seen.add(name.casefold())
        if parts[0] == 'uploads' and (info.is_dir() or len(parts) > 1):
            if info.is_dir():
                continue
        elif info.filename != 'db.sqlite3':
            raise ValueError('Недопустимый путь в архиве')
        members[name] = info
    if 'db.sqlite3' not in members:
        raise ValueError('В архиве отсутствует база данных')
    return members


def _extract(archive, info, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    # Reading to EOF also verifies ZIP CRC. Never overwrite another entry.
    with archive.open(info) as source, target.open('xb') as output:
        shutil.copyfileobj(source, output)


def _check_destination(destination):
    if (destination.is_symlink() or getattr(destination, 'is_junction', lambda: False)()
            or (destination.exists() and (not destination.is_dir() or any(destination.iterdir())))):
        raise ValueError('Каталог назначения должен быть пустым')


def restore_to_empty_directory(archive_path, destination):
    """Validate in a sibling temporary directory, then publish the complete snapshot."""
    destination = Path(destination)
    _check_destination(destination)
    with zipfile.ZipFile(archive_path) as archive:
        members = _archive_members(archive)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='projmanager-restore-', dir=destination.parent) as tmp:
            stage = Path(tmp) / 'data'
            stage.mkdir(mode=0o700)
            snapshot = stage / 'db.sqlite3'
            _extract(archive, members.pop('db.sqlite3'), snapshot)
            with closing(sqlite3.connect(snapshot)) as connection:
                files = _snapshot_files(connection)
            if set(members) != {'uploads/' + name for name in files}:
                raise ValueError('Состав вложений в архиве не соответствует базе данных')
            for name, parts in files.items():
                _extract(archive, members['uploads/' + name], stage.joinpath('uploads', *parts))
            _check_destination(destination)
            # Windows cannot rename over an existing directory, even an empty one.
            existing = destination.exists()
            if existing:
                destination.rmdir()
            try:
                stage.rename(destination)
            except OSError:
                if existing and not destination.exists():
                    destination.mkdir()
                raise
    return destination
