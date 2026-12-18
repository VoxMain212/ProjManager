from django.db import models


class ProjectEvent(models.Model):
    class Kind(models.TextChoices):
        DEADLINE = 'deadline', 'Изменён срок'
        FILE_ADDED = 'file_added', 'Файл добавлен'
        FILE_REPLACED = 'file_replaced', 'Файл заменён'
        FILE_REMOVED = 'file_removed', 'Файл удалён'

    project = models.ForeignKey('Project', on_delete=models.CASCADE, related_name='events')
    actor = models.CharField(max_length=150)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    before = models.CharField(max_length=255, blank=True)
    after = models.CharField(max_length=255, blank=True)
    subject = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [models.Index(fields=['project', '-created_at', '-id'], name='project_event_recent')]


def record_deadline(project, previous, user):
    if project.due_date != previous:
        ProjectEvent.objects.create(
            project=project, actor=user.get_username(), kind=ProjectEvent.Kind.DEADLINE,
            before=previous.isoformat() if previous else '',
            after=project.due_date.isoformat() if project.due_date else '',
        )


def record_file(owner, user, kind, before='', after=''):
    # Payments inherit the project from their current invoice.
    if hasattr(owner, 'project_id'):
        project_id = owner.project_id
    else:
        project_id = owner.invoice.project_id if owner.invoice_id else None
    if project_id:
        ProjectEvent.objects.create(
            project_id=project_id, actor=user.get_username(), kind=kind,
            before=before, after=after, subject=str(owner)[:255],
        )
