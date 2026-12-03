from django.urls import path
from . import views

urlpatterns = [
    path('', views.CustomerList.as_view(), name='customer_list'),
    path('customers/new/', views.CustomerCreate.as_view(), name='customer_create'),
    path('customers/<int:pk>/', views.CustomerDetail.as_view(), name='customer_detail'),
    path('customers/<int:pk>/edit/', views.CustomerUpdate.as_view(), name='customer_edit'),
    path('projects/new/', views.ProjectCreate.as_view(), name='project_create'),
    path('projects/<int:pk>/', views.ProjectDetail.as_view(), name='project_detail'),
    path('projects/<int:pk>/edit/', views.ProjectUpdate.as_view(), name='project_edit'),
    path('archive/<str:kind>/<int:pk>/', views.archive, name='archive'),
]
