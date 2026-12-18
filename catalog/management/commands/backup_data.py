from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from catalog.backup import backup_dir, create_backup


class Command(BaseCommand):
    help = 'Create a consistent local backup of the database and uploaded files.'

    def add_arguments(self, parser):
        parser.add_argument('--keep', type=int, default=settings.BACKUP_KEEP)

    def handle(self, *args, **options):
        try:
            path = create_backup(settings.DATABASES['default']['NAME'], settings.MEDIA_ROOT, backup_dir(), options['keep'])
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f'Копия создана: {path}'))
