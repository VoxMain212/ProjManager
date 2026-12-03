"""Consistent local SQLite and attachment backups."""
import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath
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


def create_backup(database, media_root, destination, keep=3):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with FileLock(str(destination / '.backup.lock'), timeout=120):
        return _create_backup(database, media_root, destination, keep)


def _create_backup(database, media_root, destination, keep):
    database, media_root, destination = Path(database), Path(media_root), Path(destination)
    if keep < 1:
        raise ValueError('Необходимо хранить хотя бы одну копию')
    destination.mkdir(parents=True, exist_ok=True)
    if not database.is_file():
        raise FileNotFoundError('Файл базы данных не найден')
    temporary_archive = destination / ('.backup-' + uuid4().hex + '.tmp')
    try:
        with mutation_lock(), tempfile.TemporaryDirectory(prefix='projmanager-backup-', dir=destination) as tmp:
            snapshot = Path(tmp) / 'db.sqlite3'
            with sqlite3.connect(str(database)) as source, sqlite3.connect(str(snapshot)) as target:
                source.backup(target)
                if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Проверка базы данных завершилась ошибкой')
                filenames = [row[0] for row in target.execute('SELECT file FROM catalog_attachment')]
            with zipfile.ZipFile(temporary_archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
                archive.write(snapshot, 'db.sqlite3')
                for name in sorted(set(filenames)):
                    relative = PurePosixPath(name)
                    if relative.is_absolute() or '..' in relative.parts or '\\' in name:
                        raise ValueError('Недопустимый путь к вложению')
                    source_path = (media_root / Path(*relative.parts)).resolve()
                    if not source_path.is_relative_to(media_root.resolve()) or not source_path.is_file():
                        raise FileNotFoundError(f'Вложение недоступно: {name}')
                    archive.write(source_path, 'uploads/' + relative.as_posix())
        with zipfile.ZipFile(temporary_archive) as archive:
            if archive.testzip() is not None:
                raise ValueError('Проверка архива завершилась ошибкой')
        filename = 'backup-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.zip'
        final = destination / filename
        os.replace(temporary_archive, final)
        backups = sorted(destination.glob('backup-*.zip'), key=lambda p: p.name, reverse=True)
        for old in backups[keep:]:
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


def restore_to_empty_directory(archive_path, destination):
    """Extract to a new empty directory; never replace live data."""
    destination = Path(destination)
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError('Каталог назначения должен быть пустым')
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        if archive.testzip() is not None:
            raise ValueError('Архив повреждён')
        names = archive.namelist()
        if len(names) != len(set(names)) or 'db.sqlite3' not in names:
            raise ValueError('Некорректный архив')
        for info in archive.infolist():
            path = PurePosixPath(info.filename)
            if path.is_absolute() or '..' in path.parts or '\\' in info.filename or not (info.filename == 'db.sqlite3' or info.filename.startswith('uploads/')):
                raise ValueError('Недопустимый путь в архиве')
            if info.is_dir():
                continue
            target = destination.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open('wb') as output:
                shutil.copyfileobj(source, output)
    with sqlite3.connect(str(destination / 'db.sqlite3')) as connection:
        if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('База в архиве повреждена')
        for (name,) in connection.execute('SELECT file FROM catalog_attachment'):
            relative = PurePosixPath(name)
            if relative.is_absolute() or '..' in relative.parts or '\\' in name or not (destination / 'uploads' / Path(*relative.parts)).is_file():
                raise ValueError(f'В архиве отсутствует файл: {name}')
    return destination
