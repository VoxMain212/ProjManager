from django.urls import path
from . import views
from .folder_views import folder_choices
from .dashboard import director_dashboard
from .file_search import network_file_search
from .network_folder_settings import network_folder_settings
from .remark_urls import urlpatterns as remark_urlpatterns

urlpatterns = [
    path('dashboard/', director_dashboard, name='director_dashboard'),
    path('projects/folders/', folder_choices, name='folder_choices'),
    path('', views.CustomerList.as_view(), name='customer_list'),
    path('customers/new/', views.CustomerCreate.as_view(), name='customer_create'),
    path('customers/<int:pk>/', views.CustomerDetail.as_view(), name='customer_detail'),
    path('customers/<int:pk>/edit/', views.CustomerUpdate.as_view(), name='customer_edit'),
    path('projects/new/', views.ProjectCreate.as_view(), name='project_create'),
    path('projects/<int:pk>/', views.ProjectDetail.as_view(), name='project_detail'),
    path('projects/<int:pk>/edit/', views.ProjectUpdate.as_view(), name='project_edit'),
    path('archive/<str:kind>/<int:pk>/', views.archive, name='archive'),
]

urlpatterns += [
    path('documents/', views.DocumentList.as_view(), name='document_list'),
    path('documents/new/', views.DocumentCreate.as_view(), name='document_create'),
    path('documents/<int:pk>/', views.DocumentDetail.as_view(), name='document_detail'),
    path('documents/<int:pk>/edit/', views.DocumentUpdate.as_view(), name='document_edit'),
    path('documents/<int:pk>/files/', views.attachment_add, name='attachment_add'),
    path('files/<int:pk>/', views.attachment_open, name='attachment_open'),
    path('files/<int:pk>/delete/', views.attachment_delete, name='attachment_delete'),
    path('files/<int:pk>/replace/', views.attachment_replace, name='attachment_replace'),
    path('tags/new/', views.TagCreate.as_view(), name='tag_create'),
    path('invoices/', views.InvoiceList.as_view(), name='invoice_list'),
    path('invoices/new/', views.InvoiceCreate.as_view(), name='invoice_create'),
    path('invoices/<int:pk>/', views.InvoiceDetail.as_view(), name='invoice_detail'),
    path('invoices/<int:pk>/edit/', views.InvoiceUpdate.as_view(), name='invoice_edit'),
    path('payments/', views.PaymentList.as_view(), name='payment_list'),
    path('payments/new/', views.PaymentCreate.as_view(), name='payment_create'),
    path('payments/<int:pk>/', views.PaymentDetail.as_view(), name='payment_detail'),
    path('payments/<int:pk>/edit/', views.PaymentUpdate.as_view(), name='payment_edit'),
    path('search/files/', network_file_search, name='network_file_search'),
    path('search/', views.search, name='search'),
    path('projects/<int:pk>/links/new/', views.project_link_add, name='project_link_add'),
    path('links/<int:pk>/delete/', views.project_link_delete, name='project_link_delete'),
    path('documents/<int:pk>/delete/', views.document_delete, name='document_delete'),
    path('settings/backups/', views.backup_status, name='backup_status'),
    path('settings/network-folders/', network_folder_settings, name='network_folder_settings'),
    path('finance/<str:kind>/<int:pk>/files/', views.finance_attachment_add, name='finance_attachment_add'),
    path('finance/<str:kind>/<int:pk>/delete/', views.finance_delete, name='finance_delete'),
]

urlpatterns += remark_urlpatterns
