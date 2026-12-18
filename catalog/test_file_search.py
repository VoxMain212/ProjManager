from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import include, path, reverse

from . import file_search as search

urlpatterns = [
    path('search/files/', search.network_file_search, name='test_network_search'),
    path('', include('config.urls')),
]

TEST_FOLDERS = [
    {'name': 'Enabled', 'path': r'\\example.invalid\approved', 'search_enabled': True},
    {'name': 'Picker only', 'path': r'\\example.invalid\picker'},
    {'name': 'Not explicit', 'path': r'\\example.invalid\text', 'search_enabled': 'true'},
]


class FilenameWalkTests(SimpleTestCase):
    def test_only_regular_names_in_approved_root(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            approved = base / 'approved'
            nested = approved / 'stage'
            nested.mkdir(parents=True)
            selected = nested / 'План.DWG'
            selected.write_text('irrelevant')
            (nested / 'report.txt').write_text('План.DWG')
            (approved / 'План.dwg.folder').mkdir()
            (base / 'План.dwg.outside').touch()
            if not search.WINDOWS:
                (approved / 'План.dwg.link').symlink_to(base / 'План.dwg.outside')
                (approved / 'redirect').symlink_to(base, target_is_directory=True)
            rows, incomplete = search._walk([approved], 'план.dwg', validate=lambda path: None)
            self.assertEqual(rows, [(selected.name, str(selected))])
            self.assertFalse(incomplete)

    def test_result_entry_depth_and_time_budgets_are_visible(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            branch = root / 'branch'
            branch.mkdir()
            (branch / 'drawing1.dwg').touch()
            (branch / 'drawing2.dwg').touch()
            for settings in [{'MAX_RESULTS': 1}, {'MAX_ENTRIES': 1}, {'MAX_DEPTH': 0}, {'WALK_SECONDS': 0}]:
                with self.subTest(settings=settings), patch.multiple(search, **settings):
                    _, incomplete = search._walk([root], 'drawing', validate=lambda path: None)
                    self.assertTrue(incomplete)

    def test_unavailable_directory_is_partial(self):
        rows, partial = search._walk(
            [PureWindowsPath(r'\\example.invalid\approved')],
            'drawing',
            validate=lambda target: (_ for _ in ()).throw(PermissionError())
        )
        self.assertEqual(rows, [])
        self.assertTrue(partial)


@override_settings(ROOT_URLCONF=__name__, PROJECT_FOLDERS=TEST_FOLDERS)
class NetworkSearchViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username='tester')

    def test_login_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        url = reverse('test_network_search')
        self.assertEqual(client.get(url).status_code, 302)
        client.force_login(self.user)
        self.assertEqual(client.post(url, {'q': 'plan'}).status_code, 403)

    @patch.object(search, 'WINDOWS', True)
    @patch.object(search, '_bounded_search')
    def test_explicit_post_searches_opt_in_roots_only(self, walk):
        self.client.force_login(self.user)
        url = reverse('test_network_search')
        self.assertEqual(self.client.get(url, {'q': 'plan'}).status_code, 200)
        self.assertEqual(self.client.post(url, {'q': 'pl'}).status_code, 400)
        walk.assert_not_called()
        walk.return_value = ([('Plan.dwg', r'\\example.invalid\approved\Plan.dwg')], True)
        response = self.client.post(url, {'q': '  PLAN  ', 'root': r'\\outside\arbitrary'})
        walk.assert_called_once_with([PureWindowsPath(TEST_FOLDERS[0]['path'])], 'plan')
        self.assertContains(response, 'Plan.dwg')
        self.assertContains(response, 'Поиск неполный')
        self.assertNotContains(response, 'href="file:')
        self.assertIn('no-store', response.headers['Cache-Control'])

    @patch.object(search, 'WINDOWS', False)
    @patch.object(search, '_bounded_search')
    def test_unsupported_host_does_not_scan(self, walk):
        self.client.force_login(self.user)
        response = self.client.post(reverse('test_network_search'), {'q': 'plan'})
        self.assertContains(response, 'доступен на сервере Windows')
        walk.assert_not_called()

    @patch.object(search, 'WINDOWS', True)
    @patch.object(search, '_bounded_search')
    def test_only_managed_opt_in_roots_when_activated(self, walk):
        from .network_folder_models import NetworkFolder, NetworkFolderState

        self.client.force_login(self.user)
        url = reverse('test_network_search')
        NetworkFolderState.objects.create(pk=1)
        self.assertContains(self.client.post(url, {'q': 'plan'}), 'не включён')
        walk.assert_not_called()
        target = r'\\managed\synthetic'
        NetworkFolder.objects.create(name='Managed', path=target, search_enabled=True)
        NetworkFolder.objects.create(name='Picker only', path=r'\\managed\picker')
        walk.return_value = ([], False)
        self.assertEqual(self.client.post(url, {'q': 'plan'}).status_code, 200)
        walk.assert_called_once_with([PureWindowsPath(target)], 'plan')
