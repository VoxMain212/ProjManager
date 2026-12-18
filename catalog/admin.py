from django.contrib import admin

from .models import Customer, Project
from .project_journal import record_deadline


admin.site.register(Customer)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        if obj and (obj.documents.exists() or obj.invoices.exists()):
            return (*super().get_readonly_fields(request, obj), 'customer')
        return super().get_readonly_fields(request, obj)

    def save_model(self, request, obj, form, change):
        from .backup import mutation_lock
        with mutation_lock():
            previous = (
                Project.objects.select_for_update().values_list('due_date', flat=True).get(pk=obj.pk)
                if change else None
            )
            super().save_model(request, obj, form, change)
            record_deadline(obj, previous, request.user)
