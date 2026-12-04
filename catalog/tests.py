from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import Customer, Project


class CatalogTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='worker', password='complex-test-password')
        self.customer = Customer.objects.create(name='СтройИнвест')

    def test_requires_login(self):
        self.assertRedirects(self.client.get(reverse('customer_list')), '/login/?next=/')

    def test_create_customer_and_project(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('customer_create'), {'name': 'Новый заказчик', 'notes': ''})
        self.assertEqual(response.status_code, 302)
        response = self.client.post(reverse('project_create'), {'customer': self.customer.pk, 'name': 'Школа', 'folder_path': r'\\server\share\school'})
        project = Project.objects.get(name='Школа')
        self.assertRedirects(response, project.get_absolute_url())
        self.assertContains(self.client.get(project.get_absolute_url()), r'\\server\share\school')

    def test_archiving_requires_post_and_restores(self):
        self.client.force_login(self.user)
        url = reverse('archive', args=['customer', self.customer.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url, {'action': 'archive'})
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.archived)
        self.assertNotContains(self.client.get(reverse('customer_list')), 'СтройИнвест')
        self.client.post(url, {'action': 'restore'})
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.archived)

    def test_project_cannot_be_assigned_to_archived_customer(self):
        self.customer.archived = True
        self.customer.save()
        self.client.force_login(self.user)
        self.client.post(reverse('project_create'), {'customer': self.customer.pk, 'name': 'Школа'})
        self.assertFalse(Project.objects.exists())


from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from tempfile import TemporaryDirectory
from .models import Attachment, Document, Invoice, Payment, Tag


class DocumentFinanceTests(TestCase):
    def setUp(self):
        self.storage = TemporaryDirectory()
        self.override = override_settings(MEDIA_ROOT=self.storage.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(self.storage.cleanup)
        self.user = get_user_model().objects.create_user(username='worker', password='complex-test-password')
        self.client.force_login(self.user)
        self.customer = Customer.objects.create(name='Заказчик')
        self.other = Customer.objects.create(name='Другой заказчик')
        self.project = Project.objects.create(customer=self.customer, name='Школа')
        self.document = Document.objects.create(customer=self.customer, project=self.project, title='Договор')

    def test_project_must_belong_to_customer(self):
        response = self.client.post(reverse('document_create'), {'customer': self.other.pk, 'project': self.project.pk, 'title': 'Акт'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Document.objects.filter(title='Акт').exists())

    def test_upload_download_replace_delete(self):
        url = reverse('attachment_add', args=[self.document.pk])
        self.client.post(url, {'file': SimpleUploadedFile('old.pdf', b'old')})
        attachment = Attachment.objects.get()
        response = self.client.get(reverse('attachment_open', args=[attachment.pk]))
        self.assertEqual(b''.join(response.streaming_content), b'old')
        old_path = attachment.file.path
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('attachment_replace', args=[attachment.pk]), {'file': SimpleUploadedFile('new.pdf', b'new')})
        attachment.refresh_from_db()
        self.assertEqual(attachment.original_name, 'new.pdf')
        self.assertFalse(__import__('os').path.exists(old_path))
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('attachment_delete', args=[attachment.pk]))
        self.assertFalse(Attachment.objects.exists())
        self.assertTrue(Document.objects.filter(pk=self.document.pk).exists())

    def test_arbitrary_file_is_downloaded_as_attachment(self):
        content = b'<script>example</script>'
        self.client.post(reverse('attachment_add', args=[self.document.pk]), {'file': SimpleUploadedFile('example.html', content)})
        attachment = Attachment.objects.get()
        response = self.client.get(reverse('attachment_open', args=[attachment.pk]) + '?view=1')
        self.assertEqual(b''.join(response.streaming_content), content)
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')

    def test_russian_search_case_and_yo(self):
        self.document.title = 'Отчёт по школе'
        self.document.save()
        response = self.client.get(reverse('search'), {'q': 'ОТЧЕТ ШКОЛЕ'})
        self.assertContains(response, 'Отчёт по школе')

    def test_finance_amount_and_customer_check(self):
        response = self.client.post(reverse('invoice_create'), {'customer': self.customer.pk, 'project': self.project.pk, 'number': '42', 'amount': '125.30'})
        self.assertEqual(response.status_code, 302)
        invoice = Invoice.objects.get()
        self.assertEqual(invoice.amount_kopecks, 12530)
        self.client.post(reverse('payment_create'), {'customer': self.other.pk, 'invoice': invoice.pk, 'date': '2026-12-01', 'amount': '10'})
        self.assertFalse(Payment.objects.exists())

    def test_file_requires_login(self):
        self.client.post(reverse('attachment_add', args=[self.document.pk]), {'file': SimpleUploadedFile('doc.pdf', b'test')})
        file_id = Attachment.objects.get().pk
        self.client.logout()
        self.assertEqual(self.client.get(reverse('attachment_open', args=[file_id])).status_code, 302)

    def test_project_customer_change_cannot_break_document_link(self):
        response = self.client.post(reverse('project_edit', args=[self.project.pk]), {'customer': self.other.pk, 'name': 'Школа'})
        self.assertEqual(response.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.customer_id, self.customer.pk)

    def test_invoice_customer_change_cannot_break_payment_link(self):
        invoice = Invoice.objects.create(customer=self.customer, number='42')
        Payment.objects.create(customer=self.customer, invoice=invoice, date='2026-12-01')
        response = self.client.post(reverse('invoice_edit', args=[invoice.pk]), {'customer': self.other.pk, 'number': '42'})
        self.assertEqual(response.status_code, 200)
        invoice.refresh_from_db()
        self.assertEqual(invoice.customer_id, self.customer.pk)

    def test_finance_attachment_can_be_added_and_replaced(self):
        invoice = Invoice.objects.create(customer=self.customer, number='42')
        self.client.post(reverse('finance_attachment_add', args=['invoice', invoice.pk]), {'file': SimpleUploadedFile('invoice.pdf', b'old')})
        attachment = invoice.attachments.get()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('attachment_replace', args=[attachment.pk]), {'file': SimpleUploadedFile('new.pdf', b'new')})
        self.assertRedirects(response, invoice.get_absolute_url())
        attachment.refresh_from_db()
        self.assertEqual(attachment.original_name, 'new.pdf')
        self.assertContains(self.client.get(reverse('search'), {'q': 'new.pdf'}), 'new.pdf')

    def test_backup_status_requires_staff(self):
        self.assertEqual(self.client.get(reverse('backup_status')).status_code, 302)
        self.user.is_staff = True
        self.user.save()
        self.assertEqual(self.client.get(reverse('backup_status')).status_code, 200)

    def test_office_preview_has_download_fallback(self):
        from unittest.mock import patch
        self.client.post(reverse('attachment_add', args=[self.document.pk]), {'file': SimpleUploadedFile('example.docx', b'dummy')})
        attachment = self.document.attachments.get()
        with patch('catalog.preview.shutil.which', return_value=None), patch.dict('os.environ', {'PROJMANAGER_SOFFICE': ''}):
            response = self.client.get(reverse('attachment_open', args=[attachment.pk]) + '?view=1')
        self.assertContains(response, 'Скачать файл')

    def test_project_link_and_document_delete(self):
        from .models import ProjectLink
        self.client.post(reverse('project_link_add', args=[self.project.pk]), {'title': 'Папка', 'path': r'\\server\project'})
        self.assertTrue(ProjectLink.objects.filter(project=self.project).exists())
        self.client.post(reverse('attachment_add', args=[self.document.pk]), {'file': SimpleUploadedFile('example.pdf', b'dummy')})
        attachment_path = self.document.attachments.get().file.path
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('document_delete', args=[self.document.pk]))
        self.assertFalse(Document.objects.filter(pk=self.document.pk).exists())
        self.assertFalse(__import__('os').path.exists(attachment_path))

    def test_invoice_deletion_is_blocked_by_linked_payment(self):
        invoice = Invoice.objects.create(customer=self.customer, number='42')
        payment = Payment.objects.create(customer=self.customer, invoice=invoice, date='2026-12-01')
        self.client.post(reverse('finance_delete', args=['invoice', invoice.pk]))
        self.assertTrue(Invoice.objects.filter(pk=invoice.pk).exists())
        self.client.post(reverse('finance_delete', args=['payment', payment.pk]))
        self.client.post(reverse('finance_delete', args=['invoice', invoice.pk]))
        self.assertFalse(Invoice.objects.filter(pk=invoice.pk).exists())

    def test_document_filter_by_customer_and_project(self):
        Document.objects.create(customer=self.other, title='Другой документ')
        response = self.client.get(reverse('document_list'), {'customer': self.customer.pk, 'project': self.project.pk})
        self.assertContains(response, self.document.title)
        self.assertNotContains(response, 'Другой документ')

    def test_search_finds_project_folder_links(self):
        from .models import ProjectLink
        ProjectLink.objects.create(project=self.project, title='Архив чертежей', path=r'\\server\drawings')
        self.assertContains(self.client.get(reverse('search'), {'q': 'ЧЕРТЕЖЕЙ'}), self.project.name)

    def test_office_preview_converts_when_available(self):
        from unittest.mock import patch
        from pathlib import Path
        self.client.post(reverse('attachment_add', args=[self.document.pk]), {'file': SimpleUploadedFile('example.docx', b'dummy')})
        attachment = self.document.attachments.get()
        def convert(command, **kwargs):
            Path(command[command.index('--outdir') + 1], 'document.pdf').write_bytes(b'%PDF-preview')
        with patch('catalog.preview.subprocess.run', side_effect=convert), patch.dict('os.environ', {'PROJMANAGER_SOFFICE': '/fake/soffice'}):
            response = self.client.get(reverse('attachment_open', args=[attachment.pk]) + '?view=1')
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertEqual(b''.join(response.streaming_content), b'%PDF-preview')
