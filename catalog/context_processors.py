from django.db.models import Prefetch
from .models import Customer, Project


def navigation(request):
    if not request.user.is_authenticated:
        return {}
    return {'navigation_customers': Customer.objects.filter(archived=False).prefetch_related(Prefetch('projects', queryset=Project.objects.filter(archived=False)))}
