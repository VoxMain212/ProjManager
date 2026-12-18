"""These tests never open a real network share."""
import stat
import time
from pathlib import PureWindowsPath
from types import SimpleNamespace
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .apps import check_project_folders
from .folder_views import FolderBrowsingUnavailable, _children
from .models import Customer, Project
from .network_paths import configured_roots, normalize_path, roots

ROOT = r'\\nas\Стройка'
FOLDERS = [{'name': 'Общие проекты', 'path': ROOT, 'drive': 'P:'}]


@override_settings(PROJECT_FOLDERS=FOLDERS)
class PathTests(TestCase):
    def test_explorer_and_uris(self):
        for value in (r'  "\\nas\Стройка\Дом 1\" ', '//nas/Стройка/Дом 1',
                      'file://nas/Стройка/Дом%201', 'smb://nas/Стройка/Дом%201',
                      r'\\?\UNC\nas\Стройка\Дом 1', r'p:\Дом 1', 'file:///P:/Дом%201'):
            with self.subTest(value=value):
                self.assertEqual(normalize_path(value), ROOT + r'\Дом 1')
        self.assertEqual(normalize_path(''), '')
        self.assertEqual(normalize_path(r'\\nas\100%20'), r'\\nas\100%20')

    def test_invalid_inputs(self):
        for value in (r'Z:\Неизвестный', r'P:относительный', r'\\nas', r'\\.\C:\folder',
                      r'\\nas\..\секрет', r'\\nas\share\NUL.txt', r'\\nas\share\a:stream',
                      r'\\nas\share\..\project', r'\\nas\share\подпапка.', r'\\nas\share\*',
                      'smb://user:pass@nas/share', 'file://nas/share/%2E%2E/sub',
                      'file:///etc/passwd', 'javascript:alert(1)', 'https://example.org',
                      'smb:/P:/Дом', 'smb:///P:/Дом', r'smb:\nas\share',
                      'file://nas/share/%ZZ', 'file://nas/share/100%',
                      'smb:P:/Дом', 'smb://nas%2Fshare/folder',
                      'file://nas/share/a%2Fb', 'file://nas/share/a%5Cb'):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                normalize_path(value)

    def test_configuration_check_is_registered(self):
        from django.core.checks import run_checks

        with self.settings(PROJECT_FOLDERS=[{'path': 'C:'}]):
            self.assertIn('catalog.E001', {error.id for error in run_checks()})

    def test_invalid_configuration(self):
        for config in (['not an object'], [{'path': r'C:\private'}], FOLDERS * 2):
            with self.subTest(config=config), self.settings(PROJECT_FOLDERS=config):
                self.assertTrue(check_project_folders(None))

    @patch('catalog.folder_views.os')
    def test_list_one_level_only(self, filesystem):
        def entry(name, mode=stat.S_IFDIR, attrs=0):
            info = SimpleNamespace(st_mode=mode, st_file_attributes=attrs)
            return SimpleNamespace(name=name, stat=lambda follow_symlinks: info)
        filesystem.name = 'nt'
        filesystem.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0)
        filesystem.path.realpath.return_value = ROOT
        filesystem.scandir.return_value.__enter__.return_value = [
            entry('Чертежи'), entry('secret.txt', stat.S_IFREG), entry('..'),
            entry('junction', attrs=stat.FILE_ATTRIBUTE_REPARSE_POINT),
            entry('hidden', attrs=stat.FILE_ATTRIBUTE_HIDDEN),
        ]
        self.assertEqual(_children(ROOT, []), (['Чертежи'], False))
        filesystem.scandir.assert_called_once_with(PureWindowsPath(ROOT))

    @patch('catalog.folder_views.os')
    def test_do_not_follow_redirects(self, filesystem):
        filesystem.name = 'nt'
        filesystem.lstat.return_value = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0)
        filesystem.path.realpath.return_value = r'\\other\private'
        with self.assertRaises(OSError):
            _children(ROOT, ['А'])
        filesystem.lstat.return_value.st_file_attributes = stat.FILE_ATTRIBUTE_REPARSE_POINT
        filesystem.path.realpath.return_value = ROOT
        with self.assertRaisesRegex(OSError, "Not a plain directory"):
            _children(ROOT, [])
        filesystem.scandir.assert_not_called()


@override_settings(PROJECT_FOLDERS=FOLDERS)
class FolderFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('folder-user')
        cls.customer = Customer.objects.create(name='Заказчик')

    def setUp(self):
        self.client.force_login(self.user)
        self.url = reverse('folder_choices')
        self.new = reverse('project_create')
        self.data = {'customer': self.customer.pk, 'name': 'Дом'}

    def test_login_csrf_and_method(self):
        self.assertEqual(Client().post(self.url).status_code, 302)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.user)
        self.assertEqual(browser.post(self.url).status_code, 403)
        browser.get(self.new)
        token = browser.cookies['csrftoken'].value
        self.assertEqual(browser.post(self.url, {'csrfmiddlewaretoken': token}).status_code, 200)

    @patch('catalog.folder_views._children')
    def test_choose_save_and_copy(self, children):
        children.side_effect = [(['Дом 1'], False), ([], False)]
        response = self.client.get(self.new)
        self.assertContains(response, 'Выбрать папку')
        self.assertContains(response, self.url)
        self.assertContains(response, 'folder-picker.js')
        self.assertContains(response, 'folder-picker.css')
        root = self.client.post(self.url).json()['roots'][0]
        children.assert_not_called()
        first = self.client.post(self.url, {'token': root['token']}).json()
        selected = self.client.post(self.url, {'token': first['folders'][0]['token']}).json()
        self.assertEqual(selected['path'], ROOT + r'\Дом 1')
        children.assert_called_with(ROOT, ['Дом 1'])
        response = self.client.post(self.new, {**self.data, 'folder_path': selected['path']}, follow=True)
        self.assertContains(response, ROOT + r'\Дом 1')
        self.assertContains(response, 'Копировать путь')
        project = Project.objects.get()
        edit = reverse('project_edit', args=[project.pk])
        self.assertContains(self.client.get(edit), 'Выбрать папку')
        self.client.post(edit, {**self.data, 'folder_path': r'"P:\Проект"'})
        project.refresh_from_db()
        self.assertEqual(project.folder_path, ROOT + r'\Проект')
        link = reverse('project_link_add', args=[project.pk])
        self.assertContains(self.client.get(link), 'Выбрать папку')
        self.client.post(link, {'title': 'Документы', 'path': 'smb://nas/Стройка/Документы'})
        self.assertEqual(project.links.get().path, ROOT + r'\Документы')
        self.client.post(link, {'title': 'Сайт', 'path': 'https://example.org/test'})
        self.assertEqual(project.links.get(title='Сайт').path, 'https://example.org/test')

    @patch('catalog.folder_views._children')
    def test_tampered_expired_or_removed_root(self, children):
        key = self.client.post(self.url).json()['roots'][0]['token']
        for token in ('../../secret', key + '!', r'\\elsewhere\private', ''):
            self.assertEqual(self.client.post(self.url, {'token': token}).status_code, 400)
        with patch('django.core.signing.time') as clock:
            clock.time.return_value = time.time() + 1800
            self.assertEqual(self.client.post(self.url, {'token': key}).status_code, 400)
        with self.settings(PROJECT_FOLDERS=[]):
            self.assertEqual(self.client.post(self.url, {'token': key}).status_code, 400)
        self.client.force_login(get_user_model().objects.create_user('other'))
        self.assertEqual(self.client.post(self.url, {'token': key}).status_code, 400)
        children.assert_not_called()

    @override_settings(PROJECT_FOLDERS=[])
    @patch('catalog.folder_views._children')
    def test_no_config_stores_text_only(self, children):
        invalid = self.client.post(self.new, {**self.data, 'folder_path': r'P:\Тест'})
        self.assertContains(invalid, 'Неизвестно')
        self.assertFalse(Project.objects.exists())
        self.client.post(self.new, {**self.data, 'folder_path': ROOT})
        self.assertEqual(self.client.post(self.url).json(), {'roots': [], 'recent': [ROOT]})
        self.assertEqual(self.client.post(self.url, {'token': ROOT}).status_code, 400)
        children.assert_not_called()

    @patch('catalog.folder_views._children', side_effect=PermissionError('private-diagnostic'))
    def test_unavailable_directory(self, children):
        key = self.client.post(self.url).json()['roots'][0]['token']
        response = self.client.post(self.url, {'token': key})
        self.assertEqual(response.status_code, 503)
        self.assertIn('права учётной записи', response.json()['error'])
        self.assertNotIn('private-diagnostic', response.json()['error'])

    @patch('catalog.folder_views._children')
    def test_folder_message_identifies_reason_without_internal_details(self, children):
        key = self.client.post(self.url).json()['roots'][0]['token']
        bad_share = FileNotFoundError('private-diagnostic')
        bad_share.winerror = 53
        for exc, expected in (
            (FolderBrowsingUnavailable('private-diagnostic'), 'сервере Windows'),
            (bad_share, 'Сетевой ресурс не найден'),
            (FileNotFoundError('private-diagnostic'), 'Папка не найдена'),
        ):
            with self.subTest(exc=type(exc).__name__):
                children.side_effect = exc
                response = self.client.post(self.url, {'token': key})
                self.assertEqual(response.status_code, 503)
                self.assertIn(expected, response.json()['error'])
                self.assertNotIn('private-diagnostic', response.json()['error'])

    @patch('catalog.folder_views._children')
    def test_managed_roots_override_legacy_even_when_empty(self, children):
        from .network_folder_models import NetworkFolder, NetworkFolderState

        key = self.client.post(self.url).json()['roots'][0]['token']
        self.assertEqual(configured_roots()[0].path, ROOT)
        NetworkFolderState.objects.create(pk=1)
        self.assertEqual(roots(), [])
        self.assertEqual(self.client.post(self.url, {'token': key}).status_code, 400)
        self.assertEqual(self.client.post(self.url).json()['roots'], [])
        with self.assertRaises(ValidationError):
            normalize_path(r'P:\Test')
        managed = r'\\managed\synthetic'
        NetworkFolder.objects.create(name='Managed', path=managed, drive='P:', search_enabled=True)
        self.assertEqual(normalize_path(r'P:\Test'), managed + r'\Test')
        self.assertEqual(self.client.post(self.url).json()['roots'][0]['path'], managed)
        self.assertTrue(roots()[0].search_enabled)
        children.assert_not_called()
