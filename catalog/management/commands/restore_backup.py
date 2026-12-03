from django.core.management.base import BaseCommand, CommandError
from catalog.backup import restore_to_empty_directory


class Command(BaseCommand):
    help = 'Verify and extract a backup into an empty directory without changing live data.'

    def add_arguments(self, parser):
        parser.add_argument('archive')
        parser.add_argument('destination')

    def handle(self, *args, **options):
        try:
            directory = restore_to_empty_directory(options['archive'], options['destination'])
        except Exception as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f'Проверенные данные распакованы в {directory}'))
