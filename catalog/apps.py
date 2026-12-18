from django.apps import AppConfig
from django.core import checks
from django.core.exceptions import ImproperlyConfigured

from .network_paths import configured_roots


class CatalogConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'catalog'


@checks.register()
def check_project_folders(app_configs, **kwargs):
    try:
        configured_roots()
    except ImproperlyConfigured as exc:
        return [checks.Error(str(exc), id='catalog.E001')]
    return []
