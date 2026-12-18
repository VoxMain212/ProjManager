from django.db import models
from django.urls import reverse
from django.utils import timezone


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
    class Stage(models.TextChoices):
        PLANNED = 'planned', 'Подготовка'
        IN_PROGRESS = 'in_progress', 'В работе'
        REVIEW = 'review', 'На проверке'
        COMPLETE = 'complete', 'Завершён'

    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='projects', verbose_name='Заказчик')
    name = models.CharField('Название', max_length=255)
    code = models.CharField('Код', max_length=100, blank=True)
    address = models.CharField('Адрес объекта', max_length=500, blank=True)
    description = models.TextField('Описание', blank=True)
    status = models.CharField('Статус', max_length=100, blank=True)
    stage = models.CharField('Этап', max_length=20, choices=Stage.choices, blank=True)
    responsible = models.CharField('Ответственный', max_length=160, blank=True)
    next_deliverable = models.CharField('Ближайшая выдача', max_length=255, blank=True)
    due_date = models.DateField('Срок ближайшей выдачи', blank=True, null=True)
    blocker = models.TextField('Блокер', blank=True, max_length=2000)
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

    @property
    def is_overdue(self):
        return (
            self.due_date is not None
            and self.due_date < timezone.localdate()
            and self.stage != self.Stage.COMPLETE
            and not self.archived
            and not self.customer.archived
        )

    def get_absolute_url(self):
        return reverse('project_detail', args=[self.pk])


class Tag(models.Model):
    name = models.CharField('Название', max_length=80, unique=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'тег'
        verbose_name_plural = 'теги'

    def __str__(self):
        return self.name


class Document(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='documents', verbose_name='Заказчик')
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name='documents', verbose_name='Проект', blank=True, null=True)
    title = models.CharField('Название', max_length=255)
    number = models.CharField('Номер', max_length=100, blank=True)
    date = models.DateField('Дата', blank=True, null=True)
    description = models.TextField('Описание', blank=True)
    tags = models.ManyToManyField(Tag, blank=True, verbose_name='Теги')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-pk']
        verbose_name = 'документ'
        verbose_name_plural = 'документы'

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse('document_detail', args=[self.pk])


def attachment_path(instance, filename):
    from pathlib import Path
    from uuid import uuid4
    return f'documents/{uuid4().hex}{Path(filename).suffix.lower()}'


class Attachment(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='attachments', null=True, blank=True)
    invoice = models.ForeignKey('Invoice', on_delete=models.CASCADE, related_name='attachments', null=True, blank=True)
    payment = models.ForeignKey('Payment', on_delete=models.CASCADE, related_name='attachments', null=True, blank=True)
    file = models.FileField(upload_to=attachment_path, max_length=255)
    original_name = models.CharField('Имя файла', max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=(models.Q(document__isnull=False, invoice__isnull=True, payment__isnull=True) | models.Q(document__isnull=True, invoice__isnull=False, payment__isnull=True) | models.Q(document__isnull=True, invoice__isnull=True, payment__isnull=False)), name='attachment_exactly_one_owner')]

    @property
    def owner(self):
        return self.document or self.invoice or self.payment


class Invoice(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='invoices', verbose_name='Заказчик')
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name='invoices', verbose_name='Проект', blank=True, null=True)
    number = models.CharField('Номер', max_length=100, blank=True)
    date = models.DateField('Дата', blank=True, null=True)
    amount_kopecks = models.BigIntegerField('Сумма в копейках', blank=True, null=True)
    notes = models.TextField('Примечание', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def get_absolute_url(self):
        return reverse('invoice_detail', args=[self.pk])

    @property
    def amount_rubles(self):
        from decimal import Decimal
        return None if self.amount_kopecks is None else Decimal(self.amount_kopecks) / 100

    def __str__(self):
        return f'Счёт {self.number or "без номера"}'


class Payment(models.Model):
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='payments', verbose_name='Заказчик')
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='payments', verbose_name='Счёт', blank=True, null=True)
    date = models.DateField('Дата')
    amount_kopecks = models.BigIntegerField('Сумма в копейках', blank=True, null=True)
    notes = models.TextField('Примечание', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-pk']

    def get_absolute_url(self):
        return reverse('payment_detail', args=[self.pk])

    @property
    def amount_rubles(self):
        from decimal import Decimal
        return None if self.amount_kopecks is None else Decimal(self.amount_kopecks) / 100

    def __str__(self):
        return f'Оплата от {self.date:%d.%m.%Y}'


class ProjectLink(models.Model):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name='links')
    title = models.CharField('Название', max_length=160)
    path = models.CharField('Путь или адрес', max_length=1000)

    class Meta:
        ordering = ['title', 'pk']


from .project_journal import ProjectEvent  # noqa: E402,F401
from .remark_models import ProjectRemark  # noqa: E402,F401
from .network_folder_models import NetworkFolder, NetworkFolderState  # noqa: E402,F401
