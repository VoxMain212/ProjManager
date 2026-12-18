from datetime import date
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from .models import Customer, Invoice, Payment, Project


class DirectorDashboardTests(TestCase):
    def setUp(self):
        self.today = date(2026, 12, 16)  # Wednesday
        self.customer = Customer.objects.create(name='Заказчик')
        self.url = reverse('director_dashboard')

    def login(self):
        self.client.force_login(get_user_model().objects.create_user('employee'))

    def project(self, name, due_date=None, **extra):
        extra.setdefault('customer', self.customer)
        return Project.objects.create(name=name, due_date=due_date, **extra)

    def visit(self, section='week', **query):
        with patch('catalog.dashboard.timezone.localdate', return_value=self.today):
            return self.client.get(self.url, {'section': section, **query})

    def test_existing_auth_enforced_and_read_only(self):
        anonymous = self.client.get(self.url)
        self.assertRedirects(anonymous, reverse('login') + '?next=' + self.url, fetch_redirect_response=False)
        self.login()
        response = self.visit()
        self.assertContains(response, 'Сводка руководителя')
        self.assertIn('no-store', response.headers['Cache-Control'])
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_period_overdue_completed_archived_and_blocked(self):
        self.login()
        last_week = self.project('Предыдущая неделя', date(2026, 12, 13))
        monday = self.project('Понедельник', date(2026, 12, 14), blocker='Нужна подоснова')
        today = self.project('Сегодня', self.today)
        sunday = self.project('Воскресенье', date(2026, 12, 20))
        self.project('Следующая неделя', date(2026, 12, 21))
        no_deadline = self.project('Без срока', blocker='Ожидаем ответ')
        self.project('Завершён', self.today, stage=Project.Stage.COMPLETE, blocker='Не показывать')
        self.project('Архивный проект', self.today, archived=True, blocker='Не показывать')
        archive = Customer.objects.create(name='Архив', archived=True)
        self.project('Архив заказчика', self.today, customer=archive, blocker='Не показывать')
        response = self.visit()
        self.assertEqual(list(response.context['page_obj']), [monday, today, sunday])
        self.assertContains(response, monday.get_absolute_url())
        self.assertContains(response, "<strong>Просрочено</strong>", count=1)
        self.assertEqual(list(self.visit('overdue').context['page_obj']), [last_week, monday])
        self.assertEqual(list(self.visit('blockers').context['page_obj']), [monday, no_deadline])

    def test_week_explains_deadline_without_named_deliverable(self):
        self.login()
        self.project("Without deliverable", self.today)
        self.assertContains(self.visit(), "Выдача не указана")

    def test_incomplete_finance_details_and_linked_payments(self):
        self.login()
        p = self.project('Активный проект')
        outstanding = Invoice.objects.create(customer=self.customer, project=p, amount_kopecks=100_000)
        unknown = Invoice.objects.create(customer=self.customer, amount_kopecks=None)
        settled = Invoice.objects.create(customer=self.customer, amount_kopecks=200_000)
        needs_review = Invoice.objects.create(customer=self.customer, amount_kopecks=1_000)
        no_payments = Invoice.objects.create(customer=self.customer, amount_kopecks=5_000)
        for invoice, amount in [(outstanding, 10_000), (outstanding, 23_333), (settled, 200_001),
                                (None, 500_000), (needs_review, 1_000), (needs_review, None)]:
            Payment.objects.create(customer=self.customer, invoice=invoice, date=self.today, amount_kopecks=amount)
        response = self.visit('finance')
        rows = {r['invoice'].pk: r for r in response.context['finance_rows']}
        self.assertEqual(set(rows), {outstanding.pk, unknown.pk, needs_review.pk, no_payments.pk})
        self.assertEqual(rows[outstanding.pk]['paid'], Decimal('333.33'))
        self.assertEqual(rows[outstanding.pk]['remaining'], Decimal('666.67'))
        self.assertIsNone(rows[unknown.pk]['remaining'])
        self.assertContains(response, 'Есть платежи без суммы')
        self.assertContains(response, outstanding.get_absolute_url())
        self.assertContains(response, p.get_absolute_url())

    def test_pagination_and_unknown_section(self):
        self.login()
        for index in range(26):
            self.project(f'Проект {index:02d}', self.today)
        response = self.visit('bad-selector')
        self.assertEqual(response.context['selected'], 'week')
        self.assertEqual(len(response.context['page_obj']), 25)
        self.assertContains(response, 'page=2')
        self.assertEqual(len(self.visit(page='2').context['page_obj']), 1)
