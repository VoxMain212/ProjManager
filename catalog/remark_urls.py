from django.urls import path

from . import remark_views


urlpatterns = [
    path('projects/<int:pk>/remarks/new/', remark_views.project_remark_form, name='project_remark_add'),
    path('projects/<int:pk>/remarks/<int:remark_pk>/edit/', remark_views.project_remark_form, name='project_remark_edit'),
    path('projects/<int:pk>/remarks/<int:remark_pk>/close/', remark_views.project_remark_close, name='project_remark_close'),
]
