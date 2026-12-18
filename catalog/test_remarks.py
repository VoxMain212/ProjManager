from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Customer, Document, Project, ProjectRemark


class ProjectRemarkTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('synthetic-staff')
        cls.customer = Customer.objects.create(name='Учебный заказчик')
        cls.project = Project.objects.create(customer=cls.customer, name='Учебный проект')
        cls.other = Project.objects.create(customer=cls.customer, name='Соседний проект')
        cls.doc = Document.objects.create(customer=cls.customer, project=cls.project, title='Схема')
        cls.foreign_doc = Document.objects.create(customer=cls.customer, project=cls.other, title='Другая схема')

    def setUp(self):
        self.client.force_login(self.user)
        self.add = reverse('project_remark_add', args=[self.project.pk])
        self.detail = self.project.get_absolute_url()
        self.today = timezone.localdate()
        self.data = {'text': 'Уточнить отметку', 'owner': 'Иван', 'due_date': self.today.isoformat()}

    def test_create_link_edit_and_close(self):
        data = dict(self.data, due_date=(self.today - timedelta(days=1)).isoformat(), document=self.doc.pk)
        self.assertRedirects(self.client.post(self.add, data), self.detail + '#project-remarks')
        remark = ProjectRemark.objects.get()
        self.assertEqual(remark.document, self.doc)
        page = self.client.get(self.detail)
        self.assertContains(page, 'Уточнить отметку')
        self.assertContains(page, 'Иван')
        self.assertContains(page, 'Просрочено')
        self.assertContains(page, self.doc.get_absolute_url())
        edit = reverse('project_remark_edit', args=[self.project.pk, remark.pk])
        self.assertRedirects(self.client.post(edit, dict(data, owner='Анна')), self.detail + '#project-remarks')
        remark.refresh_from_db()
        self.assertEqual(remark.owner, 'Анна')
        close = reverse('project_remark_close', args=[self.project.pk, remark.pk])
        self.assertEqual(self.client.get(close).status_code, 405)
        self.assertRedirects(self.client.post(close), self.detail + '#project-remarks')
        remark.refresh_from_db()
        closed_at = remark.closed_at
        self.assertIsNotNone(closed_at)
        self.assertNotContains(self.client.get(self.detail), 'Просрочено')
        self.assertContains(self.client.get(self.detail), 'Закрыто')
        self.assertEqual(self.client.post(edit, data).status_code, 404)
        self.client.post(close)
        remark.refresh_from_db()
        self.assertEqual(remark.closed_at, closed_at)

    def test_project_local_document_and_remark_ids(self):
        self.assertNotContains(self.client.get(self.add), self.foreign_doc.title)
        result = self.client.post(self.add, dict(self.data, document=self.foreign_doc.pk))
        self.assertIn('document', result.context['form'].errors)
        self.assertFalse(ProjectRemark.objects.exists())
        self.client.post(self.add, self.data)
        remark = ProjectRemark.objects.get()
        self.assertIsNone(remark.document)
        self.assertFalse(remark.overdue)
        for endpoint in ['project_remark_edit', 'project_remark_close']:
            route = reverse(endpoint, args=[self.other.pk, remark.pk])
            self.assertEqual(self.client.post(route, self.data).status_code, 404)

    def test_moved_document_hidden_and_deletion_keeps_remark(self):
        self.client.post(self.add, dict(self.data, document=self.doc.pk))
        remark = ProjectRemark.objects.get()
        self.doc.project = self.other
        self.doc.save(update_fields=['project'])
        self.assertNotContains(self.client.get(self.detail), self.doc.get_absolute_url())
        self.doc.delete()
        remark.refresh_from_db()
        self.assertIsNone(remark.document)

    def test_login_csrf_validation_and_escaping(self):
        self.assertEqual(Client().post(self.add, self.data).status_code, 302)
        strict_client = Client(enforce_csrf_checks=True)
        strict_client.force_login(self.user)
        self.assertEqual(strict_client.post(self.add, self.data).status_code, 403)
        invalid = self.client.post(self.add, {'text': '  ', 'owner': '', 'due_date': 'invalid'})
        self.assertEqual(set(invalid.context['form'].errors), {'text', 'owner', 'due_date'})
        self.assertFalse(ProjectRemark.objects.exists())
        self.client.post(self.add, dict(self.data, text='<script>no</script>'))
        self.assertContains(self.client.get(self.detail), '&lt;script&gt;no&lt;/script&gt;')
        page = strict_client.get(self.detail)
        remark = ProjectRemark.objects.get()
        close = reverse('project_remark_close', args=[self.project.pk, remark.pk])
        self.assertEqual(strict_client.post(close).status_code, 403)
        self.assertContains(page, 'csrfmiddlewaretoken')
        token = strict_client.cookies['csrftoken'].value
        self.assertRedirects(strict_client.post(close, {'csrfmiddlewaretoken': token}), self.detail + '#project-remarks')
