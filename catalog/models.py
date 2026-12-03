from django.db import models
from django.urls import reverse


class Customer(models.Model):
    name = models.CharField('Название', max_length=255)
    notes = models.TextField('Примечание', blank=True)
    archived = models.BooleanField('В архиве', default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name', 'pk']
        verbose_name = 'заказчик'
        verbose_name_plural = 'заказчики'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('customer_detail', args=[self.pk])


class Project(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='projects', verbose_name='Заказчик')
    name = models.CharField('Название', max_length=255)
    code = models.CharField('Код', max_length=100, blank=True)
    address = models.CharField('Адрес объекта', max_length=500, blank=True)
    description = models.TextField('Описание', blank=True)
    status = models.CharField('Статус', max_length=100, blank=True)
    folder_path = models.CharField('Путь к папке', max_length=1000, blank=True, help_text='Например, сетевой путь к папке проекта')
    archived = models.BooleanField('В архиве', default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name', 'pk']
        verbose_name = 'проект'
        verbose_name_plural = 'проекты'

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse('project_detail', args=[self.pk])
