from django.db import models


class NetworkFolderState(models.Model):
    """The presence of pk=1 makes the database authoritative, even when empty."""


class NetworkFolder(models.Model):
    name = models.CharField('Название', max_length=1000)
    path = models.CharField('UNC-путь', max_length=1000)
    drive = models.CharField('Буква диска', max_length=2, blank=True)
    search_enabled = models.BooleanField('Искать по именам файлов', default=False)

    class Meta:
        ordering = ['pk']
