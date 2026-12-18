from django.contrib import admin

from .models import Customer, Project


admin.site.register(Customer)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    def get_readonly_fields(self, request, obj=None):
        if obj and (obj.documents.exists() or obj.invoices.exists()):
            return (*super().get_readonly_fields(request, obj), 'customer')
        return super().get_readonly_fields(request, obj)
