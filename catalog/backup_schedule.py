"""Daily backups owned by the serving process, never by Django startup hooks."""
import logging
from datetime import datetime, time, timedelta
from threading import Event, Lock, Thread
from time import monotonic
from zoneinfo import ZoneInfo

from django.conf import settings

from .backup import backup_archives, backup_dir, create_backup

LOG = logging.getLogger('waitress.backup')
_worker = None


def set_worker(worker):
    global _worker
    _worker = worker


def get_worker():
    return _worker


def latest_due(now, at):
    due = datetime.combine(now.date(), at, now.tzinfo)
    if due > now:
        due = datetime.combine(now.date() - timedelta(days=1), at, now.tzinfo)
    return due


class BackupWorker:
    def __init__(self):
        self.tz = ZoneInfo(settings.TIME_ZONE)
        self.at = time.fromisoformat(settings.BACKUP_TIME)
        self.enabled = settings.BACKUP_ENABLED
        self.keep = settings.BACKUP_KEEP
        self.destination = backup_dir()
        self.database = settings.DATABASES['default']['NAME']
        self.media = settings.MEDIA_ROOT
        self._wake = Event()
        self._lock = Lock()
        self._queued = self._busy = self._stopping = False
        self._retry_after = 0
        self._thread = Thread(target=self._run, name='projmanager-backup', daemon=True)

    @property
    def busy(self):
        with self._lock:
            return self._queued or self._busy

    def request_backup(self):
        with self._lock:
            if self._stopping or self._queued or self._busy:
                return False
            self._queued = True
        self._wake.set()
        return True

    def start(self):
        self._thread.start()

    def stop(self):
        with self._lock:
            self._stopping = True
        self._wake.set()

    def _run(self):
        while self.run_once(datetime.now(self.tz), monotonic()):
            self._wake.wait(timeout=30)
            self._wake.clear()

    def run_once(self, now, clock):
        with self._lock:
            if self._stopping:
                return False
            manual, self._queued = self._queued, False
            if not manual and (not self.enabled or clock < self._retry_after):
                return True
            self._busy = True
        try:
            threshold = None if manual else latest_due(now, self.at).timestamp()
            # Avoid a write lock every 30 seconds; create_backup rechecks under lock
            # when a copy is due. Rotation can remove a listed archive concurrently.
            if threshold is not None:
                for p in backup_archives(self.destination):
                    try:
                        if p.stat().st_mtime >= threshold:
                            return True
                    except FileNotFoundError:
                        continue
            archive = create_backup(
                self.database, self.media, self.destination, self.keep, not_before=threshold,
            )
            if archive is not None:
                LOG.info('Создана резервная копия: %s', archive.name)
            self._retry_after = 0
        except Exception:
            self._retry_after = clock + 15 * 60
            LOG.exception('Сбой резервного копирования ProjManager')
        finally:
            with self._lock:
                self._busy = False
        return True
