"""Regression coverage for production configuration and data safety."""
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from .forms import DocumentForm, InvoiceForm, PaymentForm
from .models import Attachment, Customer, Document, Invoice, Payment, Project


class ProductionSettingsTests(SimpleTestCase):
    def load_settings(self, config, **environ):
        with TemporaryDirectory() as tmp:
            Path(tmp, 'config.json').write_text(json.dumps(config), encoding='utf-8')
            env = {k: v for k, v in os.environ.items() if not k.startswith('PROJMANAGER_')}
            env.update(PROJMANAGER_DATA_DIR=tmp, PYTHONDONTWRITEBYTECODE='1', **environ)
            return subprocess.run(
                [sys.executable, '-c', 'from config import settings; print(settings.DEBUG, settings.SESSION_COOKIE_SECURE, settings.CSRF_COOKIE_SECURE)'],
                cwd=settings.BASE_DIR, env=env, text=True, capture_output=True, timeout=15,
            )

    def test_explicit_debug_is_rejected_when_serving_production(self):
        result = self.load_settings({'debug': True}, PROJMANAGER_REQUIRE_PRODUCTION='1')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('PROJMANAGER_DEBUG=0', result.stderr)

    def test_secure_cookies_only_when_https_is_configured(self):
        config = {'secret_key': 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'}
        for secure in (False, True):
            with self.subTest(secure=secure):
                result = self.load_settings({**config, 'https': secure}, PROJMANAGER_REQUIRE_PRODUCTION='1')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), f'False {secure} {secure}')

    def test_wildcard_host_is_rejected_in_production(self):
        result = self.load_settings({'secret_key': 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'allowed_hosts': ['*']})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('ImproperlyConfigured', result.stderr)


class ReleaseDataTests(TestCase):
    def setUp(self):
        self.data = TemporaryDirectory()
        self.addCleanup(self.data.cleanup)
        data = Path(self.data.name)
        env = override_settings(MEDIA_ROOT=data / 'uploads', DATA_DIR=data)
        env.enable()
        self.addCleanup(env.disable)
        self.user = get_user_model().objects.create_superuser('release-audit')
        self.client.force_login(self.user)
        self.client_customer = Customer.objects.create(name='Заказчик')
        self.other_customer = Customer.objects.create(name='Другой заказчик')
        self.project = Project.objects.create(customer=self.client_customer, name='Проект')
        self.document = Document.objects.create(customer=self.client_customer, project=self.project, title='Акт')
        self.attachment = Attachment.objects.create(
            document=self.document, file=SimpleUploadedFile('old.txt', b'old'), original_name='old.txt',
        )

    def test_internal_responses_are_not_cached(self):
        for url in (self.project.get_absolute_url(), reverse('attachment_open', args=[self.attachment.pk])):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertIn('private', response.headers['Cache-Control'])
                self.assertIn('no-store', response.headers['Cache-Control'])
                response.close()

    def test_failed_replace_keeps_old_file_and_cleans_new_upload(self):
        original_save = Attachment.save

        def write_and_fail(instance, *args, **kwargs):
            original_save(instance, *args, **kwargs)
            raise IntegrityError('simulated rollback')

        with patch.object(Attachment, 'save', write_and_fail):
            with self.assertRaises(IntegrityError):
                self.client.post(reverse('attachment_replace', args=[self.attachment.pk]), {
                    'file': SimpleUploadedFile('new.txt', b'new'),
                })
        self.attachment.refresh_from_db()
        self.assertEqual(self.attachment.original_name, 'old.txt')
        files = [p for p in (Path(self.data.name) / 'uploads').rglob('*') if p.is_file()]
        self.assertEqual([p.read_bytes() for p in files], [b'old'])

    def test_replace_does_not_restore_item_deleted_while_waiting_for_lock(self):
        pk = self.attachment.pk

        @contextmanager
        def lock_after_other_request():
            Attachment.objects.filter(pk=pk).delete()
            yield

        with patch('catalog.views.mutation_lock', lock_after_other_request):
            response = self.client.post(reverse('attachment_replace', args=[pk]), {
                'file': SimpleUploadedFile('new.txt', b'new'),
            })
        self.assertEqual(response.status_code, 404)
        self.assertFalse(Attachment.objects.filter(pk=pk).exists())

    def test_admin_cannot_reassign_project_with_linked_documents(self):
        url = reverse('admin:catalog_project_change', args=[self.project.pk])
        response = self.client.post(url, {'customer': self.other_customer.pk, 'name': self.project.name, '_save': 'Save'})
        self.assertEqual(response.status_code, 302)
        self.project.refresh_from_db()
        self.assertEqual(self.project.customer_id, self.client_customer.pk)

    def test_dates_are_rendered_in_html_date_format(self):
        day = date(2026, 12, 14)
        instances = (
            (DocumentForm, Document(customer=self.client_customer, date=day)),
            (InvoiceForm, Invoice(customer=self.client_customer, date=day)),
            (PaymentForm, Payment(customer=self.client_customer, date=day)),
        )
        for form, instance in instances:
            with self.subTest(form=form):
                self.assertIn('value="2026-12-14"', str(form(instance=instance)['date']))


    def test_bad_optional_ids_do_not_break_forms_or_filters(self):
        for route, field in (
            ('document_list', 'customer'),
            ('document_list', 'tag'),
            ('document_create', 'project'),
            ('invoice_create', 'project'),
            ('payment_create', 'invoice'),
        ):
            for bad in ('²', '9223372036854775808'):
                with self.subTest(route=route, field=field, bad=bad):
                    self.assertEqual(self.client.get(reverse(route), {field: bad}).status_code, 200)

    def test_archive_requires_explicit_action(self):
        response = self.client.post(reverse('archive', args=['project', self.project.pk]), {})
        self.assertEqual(response.status_code, 400)
        self.project.refresh_from_db()
        self.assertFalse(self.project.archived)
