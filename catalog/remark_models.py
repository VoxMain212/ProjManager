"""Operational remarks within a project (not a document register)."""

from django.db import models
from django.utils import timezone


class ProjectRemark(models.Model):
    project = models.ForeignKey('Project', on_delete=models.CASCADE, related_name='remarks')
    document = models.ForeignKey(
        'Document', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='project_remarks', verbose_name='Документ',
    )
    text = models.TextField('Замечание', max_length=4000)
    owner = models.CharField('Ответственный', max_length=160)
    due_date = models.DateField('Срок')
    closed_at = models.DateTimeField('Закрыто', null=True, blank=True, editable=False)

    class Meta:
        ordering = [models.F('closed_at').asc(nulls_first=True), 'due_date', 'pk']
        verbose_name = 'замечание к проекту'
        verbose_name_plural = 'замечания к проектам'

    @property
    def overdue(self):
        return self.closed_at is None and self.due_date < timezone.localdate()

    @property
    def current_document(self):
        """Don't show a link to a document moved away from this project."""
        document = self.document
        return document if document and document.project_id == self.project_id else None
