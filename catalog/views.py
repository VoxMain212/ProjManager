from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, ListView, UpdateView
from .forms import CustomerForm, ProjectForm
from .models import Customer, Project


class CustomerList(LoginRequiredMixin, ListView):
    model = Customer
    template_name = 'catalog/customer_list.html'
    context_object_name = 'customers'

    def get_queryset(self):
        return Customer.objects.filter(archived=self.request.GET.get('archive') == '1')


class CustomerDetail(LoginRequiredMixin, DetailView):
    model = Customer
    template_name = 'catalog/customer_detail.html'


class ProjectDetail(LoginRequiredMixin, DetailView):
    model = Project
    queryset = Project.objects.select_related('customer')
    template_name = 'catalog/project_detail.html'


class CustomerCreate(LoginRequiredMixin, CreateView):
    model = Customer
    form_class = CustomerForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Новый заказчик'}


class CustomerUpdate(LoginRequiredMixin, UpdateView):
    model = Customer
    form_class = CustomerForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Изменить заказчика'}


class ProjectCreate(LoginRequiredMixin, CreateView):
    model = Project
    form_class = ProjectForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Новый проект'}

    def get_initial(self):
        return {'customer': self.request.GET.get('customer')}


class ProjectUpdate(LoginRequiredMixin, UpdateView):
    model = Project
    form_class = ProjectForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Изменить проект'}


@login_required
@require_POST
def archive(request, kind, pk):
    model = {'customer': Customer, 'project': Project}.get(kind)
    if model is None:
        from django.http import Http404
        raise Http404
    obj = get_object_or_404(model, pk=pk)
    obj.archived = request.POST.get('action') != 'restore'
    obj.save(update_fields=['archived', 'updated_at'])
    messages.success(request, 'Запись восстановлена.' if not obj.archived else 'Запись перемещена в архив.')
    return redirect(obj.get_absolute_url() if not obj.archived else reverse_lazy('customer_list'))
