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
