import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from .backup import create_backup, restore_to_empty_directory
from .models import Customer, Project, ProjectLink
from .network_folder_models import NetworkFolder, NetworkFolderState
from .network_paths import normalize_path, roots


LEGACY = [
    dict(name='Legacy one', path=r'\\old-server\shared', drive='P:', search_enabled=True),
    dict(name='Legacy nested', path=r'\\old-server\shared\nested', drive='Q:'),
]
TARGET = r'\\new-server\approved'


@override_settings(PROJECT_FOLDERS=LEGACY)
class NetworkFolderSettingsTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user('staff', is_staff=True)
        self.worker = get_user_model().objects.create_user('worker')
        temp = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(DATA_DIR=Path(temp)))
        self.url = reverse('network_folder_settings')

    def test_staff_login_and_csrf_policy(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.get(self.url).status_code, 302)
        client.force_login(self.worker)
        self.assertEqual(client.get(self.url).status_code, 302)
        self.assertNotContains(client.get(reverse('customer_list')), self.url)
        worker_token = client.cookies['csrftoken'].value
        self.assertEqual(client.post(self.url, {'action': 'activate', 'csrfmiddlewaretoken': worker_token}).status_code, 302)
        self.assertFalse(NetworkFolderState.objects.exists())
        client.force_login(self.staff)
        self.assertContains(client.get(self.url), 'Включить управление')
        self.assertEqual(client.post(self.url, {'action': 'activate'}).status_code, 403)
        token = client.cookies['csrftoken'].value
        self.assertEqual(client.post(self.url, {'action': 'activate', 'csrfmiddlewaretoken': token}).status_code, 302)

    def test_import_add_edit_delete_and_existing_links(self):
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(self.url), 'Legacy nested')
        self.assertEqual(normalize_path(r'Q:\saved'), LEGACY[1]['path'] + r'\saved')
        legacy_path = LEGACY[0]['path'] + r'\original'
        project = Project.objects.create(customer=Customer.objects.create(name='Synthetic customer'), name='Synthetic', folder_path=legacy_path)
        link = ProjectLink.objects.create(project=project, path=legacy_path, title='Saved link')
        with patch('catalog.folder_views._bounded_children') as browse, patch('catalog.file_search._bounded_search') as scan:
            for _ in range(2):
                self.assertRedirects(self.client.post(self.url, {'action': 'activate'}), self.url)
            self.assertEqual([(r.path, r.drive, r.search_enabled) for r in roots()], [
                (LEGACY[0]['path'], 'P:', True), (LEGACY[1]['path'], 'Q:', False),
            ])
            self.assertRedirects(self.client.post(self.url, {'action': 'save', 'name': 'New approved', 'path': TARGET, 'drive': 'r'}), self.url)
            new = NetworkFolder.objects.get(path=TARGET)
            self.assertFalse(new.search_enabled)
            self.assertEqual(normalize_path(r'R:\drawing'), TARGET + r'\drawing')
            self.assertContains(self.client.get(self.url, {'edit': new.pk}), TARGET)
            self.assertRedirects(self.client.post(self.url, {
                'action': 'save', 'id': new.pk, 'name': 'Renamed', 'path': TARGET, 'drive': 'R:', 'search_enabled': 'on',
            }), self.url)
            self.assertEqual((roots()[-1].name, roots()[-1].search_enabled), ('Renamed', True))
            for folder in NetworkFolder.objects.all():
                self.assertRedirects(self.client.post(self.url, {'action': 'delete', 'id': folder.pk}), self.url)
            self.assertEqual(roots(), [])
            project.refresh_from_db()
            link.refresh_from_db()
            self.assertEqual((project.folder_path, link.path), (legacy_path, legacy_path))
            browse.assert_not_called()
            scan.assert_not_called()

    def test_rejects_bad_unc_duplicate_drive_and_path_overlap(self):
        self.client.force_login(self.staff)
        self.client.post(self.url, {'action': 'activate'})
        cases = [
            (r'C:\local', '', 'сетевой путь'),
            (r'\\?\UNC\server\share', '', 'сетевой путь'),
            (r'\\server\share\..\elsewhere', '', 'сетевой путь'),
            (r'\\bad_host\share', '', 'имя сервера'),
            (r'\\OLD-SERVER\SHARED', '', 'пересекается'),
            (r'\\old-server\shared\new-child', '', 'пересекается'),
            (r'\\new-server\valid', 'p:', 'уже используется'),
        ]
        for path, drive, error in cases:
            with self.subTest(path=path, drive=drive):
                response = self.client.post(self.url, {'action': 'save', 'name': 'Synthetic', 'path': path, 'drive': drive})
                self.assertContains(response, error)
                self.assertEqual(NetworkFolder.objects.count(), 2)


class NetworkFolderBackupTests(TransactionTestCase):
    def test_managed_roots_and_explicit_empty_state_survive_zip_restore(self):
        NetworkFolderState.objects.create(pk=1)
        NetworkFolder.objects.create(name='Snapshot root', path=TARGET, drive='R:', search_enabled=True)
        with TemporaryDirectory() as temp, self.settings(DATA_DIR=Path(temp)):
            temp = Path(temp)
            source = temp / 'source.sqlite3'
            for label, expected in [('populated', [('Snapshot root', TARGET, 'R:', 1)]), ('empty', [])]:
                with closing(sqlite3.connect(source)) as disk:
                    connection.ensure_connection()
                    connection.connection.backup(disk)
                archive = create_backup(source, temp / 'uploads', temp / 'archives')
                restore = temp / label
                restore_to_empty_directory(archive, restore)
                self.assertFalse((restore / 'config.json').exists())
                with closing(sqlite3.connect(restore / 'db.sqlite3')) as disk:
                    self.assertEqual(disk.execute('SELECT id FROM catalog_networkfolderstate').fetchall(), [(1,)])
                    self.assertEqual(disk.execute('SELECT name, path, drive, search_enabled FROM catalog_networkfolder').fetchall(), expected)
                NetworkFolder.objects.all().delete()
