from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Customer, Project


class ProjectWorkCardTests(TestCase):
    def setUp(self):
        self.customer = Customer.objects.create(name='Тестовый заказчик')
        self.project = Project.objects.create(customer=self.customer, name='Тестовый проект')
        self.client.force_login(get_user_model().objects.create_user('employee'))

    def test_edit_and_show_overdue_work_card(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        edit_url = reverse('project_edit', args=[self.project.pk])
        response = self.client.post(edit_url, {
            'customer': self.customer.pk,
            'name': self.project.name,
            'status': 'Старый статус',
            'stage': Project.Stage.IN_PROGRESS,
            'responsible': 'Анна Смирнова',
            'next_deliverable': 'Комплект КР',
            'due_date': yesterday.isoformat(),
            'blocker': 'Не получены исходные данные',
        })
        self.assertRedirects(response, self.project.get_absolute_url())
        self.project.refresh_from_db()
        self.assertEqual(self.project.due_date, yesterday)
        self.assertEqual(self.project.stage, Project.Stage.IN_PROGRESS)
        self.assertEqual(self.project.responsible, 'Анна Смирнова')
        self.assertEqual(self.project.next_deliverable, 'Комплект КР')
        self.assertEqual(self.project.blocker, 'Не получены исходные данные')
        self.assertEqual(self.project.status, 'Старый статус')
        response = self.client.get(self.project.get_absolute_url())
        for label in ('Просрочено', 'В работе', 'Анна Смирнова', 'Комплект КР',
                      'Не получены исходные данные', 'Старый статус'):
            self.assertContains(response, label)
        # Both the customer list of projects and the sidebar tree identify the same overdue project.
        self.assertContains(self.client.get(self.customer.get_absolute_url()), 'class="tag error">Просрочено', count=2)
        self.assertContains(self.client.get(edit_url), f'value="{yesterday.isoformat()}"')

    def test_overdue_boundaries(self):
        today = timezone.localdate()
        self.assertFalse(self.project.is_overdue)
        self.project.due_date = today
        self.assertFalse(self.project.is_overdue)
        self.project.due_date = today - timedelta(days=1)
        self.assertTrue(self.project.is_overdue)
        self.project.stage = Project.Stage.COMPLETE
        self.assertFalse(self.project.is_overdue)
        self.project.stage = Project.Stage.REVIEW
        self.project.archived = True
        self.assertFalse(self.project.is_overdue)
        self.project.archived = False
        self.customer.archived = True
        self.assertFalse(self.project.is_overdue)

    def test_card_edit_requires_login(self):
        self.client.logout()
        edit_url = reverse('project_edit', args=[self.project.pk])
        response = self.client.post(edit_url, {'responsible': 'Подмена'})
        self.assertRedirects(response, f"{reverse('login')}?next={edit_url}")
        self.project.refresh_from_db()
        self.assertEqual(self.project.responsible, '')
