from datetime import date
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .models import Customer, Document, Project, ProjectEvent


class ProjectJournalTests(TestCase):
    def setUp(self):
        media = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=media, DATA_DIR=Path(media)))
        self.client.force_login(get_user_model().objects.create_user(username='editor'))
        self.customer = Customer.objects.create(name='Synthetic customer')
        self.project = Project.objects.create(customer=self.customer, name='Synthetic project')
        self.document = Document.objects.create(customer=self.customer, project=self.project, title='Synthetic document')

    def test_deadline_changes_only(self):
        url = reverse('project_edit', args=[self.project.pk])
        payload = {'name': self.project.name, 'customer': self.customer.pk, 'due_date': '2026-12-24'}
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertEqual(self.client.post(url, {**payload, 'due_date': 'bad'}).status_code, 200)
        event = ProjectEvent.objects.get()
        self.assertEqual((event.before, event.after, event.actor), ('', '2026-12-24', 'editor'))
        self.project.refresh_from_db()
        self.assertEqual(self.project.due_date, date(2026, 12, 24))
        self.assertContains(self.client.get(self.project.get_absolute_url()), '2026-12-24')

    def test_file_add_replace_delete(self):
        def upload(path, name):
            return self.client.post(path, {'file': SimpleUploadedFile(name, b'synthetic')})
        self.assertEqual(upload(reverse('attachment_add', args=[self.document.pk]), 'old.pdf').status_code, 302)
        attachment = self.document.attachments.get()
        self.assertEqual(upload(reverse('attachment_replace', args=[attachment.pk]), 'new.pdf').status_code, 302)
        self.assertEqual(self.client.post(reverse('attachment_delete', args=[attachment.pk])).status_code, 302)
        self.assertEqual(list(self.project.events.order_by('pk').values_list('kind', 'before', 'after')), [
            ('file_added', '', 'old.pdf'), ('file_replaced', 'old.pdf', 'new.pdf'),
            ('file_removed', 'new.pdf', ''),
        ])

    def test_file_rollback_when_journal_unavailable(self):
        with patch('catalog.views.record_file', side_effect=RuntimeError('test rollback')):
            with self.assertRaises(RuntimeError):
                self.client.post(reverse('attachment_add', args=[self.document.pk]), {
                    'file': SimpleUploadedFile('new.pdf', b'synthetic'),
                })
        self.assertFalse(self.document.attachments.exists())
        self.assertFalse(self.project.events.exists())
        from django.conf import settings
        self.assertFalse(any((Path(settings.MEDIA_ROOT) / 'documents').glob('*')))
