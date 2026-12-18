from datetime import datetime, time
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .backup_schedule import BackupWorker, latest_due, set_worker


class DailyBackupTests(SimpleTestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 18, 12, tzinfo=ZoneInfo('Asia/Yekaterinburg'))

    def test_schedule_before_at_and_after_cutoff(self):
        at = time(3)
        self.assertEqual(latest_due(self.now.replace(hour=1), at), self.now.replace(day=17, hour=3))
        self.assertEqual(latest_due(self.now.replace(hour=3), at), self.now.replace(hour=3))
        self.assertEqual(latest_due(self.now, at), self.now.replace(hour=3))

    @patch('catalog.backup_schedule.create_backup')
    @patch('catalog.backup_schedule.backup_archives', return_value=[])
    def test_due_passes_cutoff_to_backup_under_lock(self, listed, create):
        worker = BackupWorker()
        worker.run_once(self.now, 0)
        create.assert_called_once_with(worker.database, worker.media, worker.destination,
                                       worker.keep, not_before=self.now.replace(hour=3).timestamp())

    @patch('catalog.backup_schedule.create_backup')
    @patch('catalog.backup_schedule.backup_archives')
    def test_recent_copy_skips_schedule(self, listed, create):
        from types import SimpleNamespace
        from unittest.mock import Mock
        listed.return_value = [Mock(stat=Mock(return_value=SimpleNamespace(st_mtime=self.now.timestamp())))]
        BackupWorker().run_once(self.now, 0)
        create.assert_not_called()

    @override_settings(BACKUP_ENABLED=False)
    @patch('catalog.backup_schedule.create_backup', return_value=Path('backup-test.zip'))
    def test_disabled_schedule_does_not_disable_manual(self, create):
        worker = BackupWorker()
        worker.run_once(self.now, 0)
        create.assert_not_called()
        self.assertTrue(worker.request_backup())
        self.assertFalse(worker.request_backup())
        worker.run_once(self.now, 0)
        create.assert_called_once_with(worker.database, worker.media, worker.destination, worker.keep, not_before=None)
        self.assertFalse(worker.busy)
        worker.stop()
        self.assertFalse(worker.request_backup())
        self.assertFalse(worker.run_once(self.now, 1))

    @patch('catalog.backup_schedule.backup_archives', return_value=[])
    @patch('catalog.backup_schedule.create_backup', side_effect=OSError('synthetic disk failure'))
    def test_failure_logs_and_retries_without_busy_loop(self, create, listed):
        worker = BackupWorker()
        with self.assertLogs('waitress.backup', level='ERROR'):
            worker.run_once(self.now, 0)
            worker.run_once(self.now, 30)
            self.assertEqual(create.call_count, 1)
            worker.run_once(self.now, 900)
            self.assertEqual(create.call_count, 2)


class BackupPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()
        cls.staff = User.objects.create_user('backups-admin', is_staff=True)
        cls.user = User.objects.create_user('backups-regular')

    def test_manual_backup_requires_staff_and_csrf(self):
        from tempfile import TemporaryDirectory
        self.addCleanup(set_worker, None)
        with TemporaryDirectory() as tmp, patch('catalog.views.backup_dir', return_value=Path(tmp)):
            url = reverse('backup_status')
            worker = BackupWorker()
            set_worker(worker)
            client = Client(enforce_csrf_checks=True)
            self.assertEqual(client.post(url).status_code, 403)
            client.force_login(self.user)
            self.assertEqual(client.get(url).status_code, 302)
            client.force_login(self.staff)
            self.assertContains(client.get(url), 'Создать копию сейчас')
            self.assertEqual(client.post(url).status_code, 403)
            token = client.cookies['csrftoken'].value
            self.assertRedirects(client.post(url, {'csrfmiddlewaretoken': token}), url)
            self.assertTrue(worker.busy)
            self.assertContains(client.get(url), 'Копирование в очереди')
