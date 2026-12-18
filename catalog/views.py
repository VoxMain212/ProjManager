from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_http_methods, require_POST
from django.contrib.auth.decorators import login_required
from django.urls import reverse_lazy
from django.views.generic import CreateView, DetailView, ListView, UpdateView
from .forms import CustomerForm, ProjectForm
from .models import Customer, Project


def _optional_id(value):
    """Treat malformed optional filter values as absent."""
    if not value.isascii() or not value.isdecimal() or len(value) > 19:
        return None
    numeric = int(value)
    return numeric if 0 < numeric <= (1 << 63) - 1 else None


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

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            **kwargs, project_events=self.object.events.all()[:50],
        )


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

    def form_valid(self, form):
        with mutation_lock(), transaction.atomic():
            response = super().form_valid(form)
            record_deadline(self.object, None, self.request.user)
        return response


class ProjectUpdate(LoginRequiredMixin, UpdateView):
    model = Project
    form_class = ProjectForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Изменить проект'}

    def form_valid(self, form):
        with mutation_lock(), transaction.atomic():
            previous = Project.objects.select_for_update().values_list('due_date', flat=True).get(pk=self.object.pk)
            response = super().form_valid(form)
            record_deadline(self.object, previous, self.request.user)
        return response


@login_required
@require_POST
def archive(request, kind, pk):
    model = {'customer': Customer, 'project': Project}.get(kind)
    if model is None:
        from django.http import Http404
        raise Http404
    action = request.POST.get('action')
    if action not in {'archive', 'restore'}:
        return HttpResponseBadRequest('Выберите действие с архивом.')
    obj = get_object_or_404(model, pk=pk)
    obj.archived = action == 'archive'
    obj.save(update_fields=['archived', 'updated_at'])
    messages.success(request, 'Запись восстановлена.' if not obj.archived else 'Запись перемещена в архив.')
    return redirect(obj.get_absolute_url() if not obj.archived else reverse_lazy('customer_list'))

from pathlib import Path
from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, HttpResponseBadRequest
from django.db import transaction
from .forms import AttachmentForm, DocumentForm, InvoiceForm, PaymentForm, TagForm
from .models import Attachment, Document, Invoice, Payment, Tag
from .backup import mutation_lock, backup_dir, backup_archives
from .backup_schedule import get_worker
from .project_journal import ProjectEvent, record_deadline, record_file


class DocumentList(LoginRequiredMixin, ListView):
    model = Document
    template_name = 'catalog/document_list.html'
    context_object_name = 'documents'

    def get_queryset(self):
        qs = Document.objects.select_related('customer', 'project').prefetch_related('tags').filter(customer__archived=False).exclude(project__archived=True)
        for key, lookup in (('project', 'project_id'), ('tag', 'tags__pk'), ('customer', 'customer_id')):
            value = _optional_id(self.request.GET.get(key, ''))
            if value is not None:
                qs = qs.filter(**{lookup: value})
        date_from = self.request.GET.get('date_from', '')
        date_to = self.request.GET.get('date_to', '')
        from datetime import date
        for value, lookup in ((date_from, 'date__gte'), (date_to, 'date__lte')):
            try:
                if value:
                    qs = qs.filter(**{lookup: date.fromisoformat(value)})
            except ValueError:
                pass
        return qs

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs, tags=Tag.objects.all(), customers=Customer.objects.filter(archived=False), projects=Project.objects.filter(archived=False, customer__archived=False))


class DocumentDetail(LoginRequiredMixin, DetailView):
    model = Document
    template_name = 'catalog/document_detail.html'

    def get_context_data(self, **kwargs):
        return super().get_context_data(**kwargs, attachment_form=AttachmentForm())


class DocumentCreate(LoginRequiredMixin, CreateView):
    model = Document
    form_class = DocumentForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Новый документ'}

    def get_initial(self):
        initial = {}
        project_id = _optional_id(self.request.GET.get('project', ''))
        project = Project.objects.filter(pk=project_id).first() if project_id else None
        if project:
            initial.update(customer=project.customer_id, project=project.pk)
        return initial


class DocumentUpdate(LoginRequiredMixin, UpdateView):
    model = Document
    form_class = DocumentForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Изменить документ'}


def _save_attachment(attachment, old_name=None, *, user, previous_original_name=""):
    """Clean up a new upload if the database rejects its record."""
    try:
        with transaction.atomic():
            if old_name is None:
                attachment.save(force_insert=True)
            else:
                attachment.save(update_fields=['file', 'original_name'])
                new_name = attachment.file.name
                if old_name and new_name != old_name:
                    transaction.on_commit(lambda: default_storage.delete(old_name), robust=True)
            record_file(
                attachment.owner, user,
                ProjectEvent.Kind.FILE_ADDED if old_name is None else ProjectEvent.Kind.FILE_REPLACED,
                before=previous_original_name, after=attachment.original_name,
            )
    except Exception:
        if attachment.file._committed and attachment.file.name != old_name:
            try:
                default_storage.delete(attachment.file.name)
            except OSError:
                import logging
                logging.getLogger(__name__).exception('Could not clean up an uncommitted attachment')
        raise


@login_required
@require_POST
def attachment_add(request, pk):
    form = AttachmentForm(request.POST, request.FILES)
    if form.is_valid():
        f = form.cleaned_data['file']
        with mutation_lock():
            document = get_object_or_404(Document, pk=pk)
            _save_attachment(Attachment(document=document, file=f, original_name=Path(f.name).name[:255]), user=request.user)
        messages.success(request, 'Файл загружен.')
    else:
        document = get_object_or_404(Document, pk=pk)
        messages.error(request, 'Не удалось загрузить файл: ' + '; '.join(form.errors.get('file', [])))
    return redirect(document)


@login_required
def attachment_open(request, pk):
    attachment = get_object_or_404(Attachment, pk=pk)
    suffix = Path(attachment.original_name).suffix.lower()
    if request.GET.get('view') == '1' and suffix in {'.doc', '.docx', '.xls', '.xlsx'}:
        from .preview import office_preview
        return office_preview(request, attachment)
    inline_types = {'.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.txt': 'text/plain; charset=utf-8'}
    inline = request.GET.get('view') == '1' and suffix in inline_types
    try:
        response = FileResponse(attachment.file.open('rb'), as_attachment=not inline, filename=attachment.original_name, content_type=inline_types.get(suffix, 'application/octet-stream') if inline else 'application/octet-stream')
    except FileNotFoundError:
        raise Http404('Файл недоступен')
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return response


@login_required
@require_POST
def attachment_delete(request, pk):
    with mutation_lock(), transaction.atomic():
        attachment = get_object_or_404(Attachment, pk=pk)
        document = attachment.owner
        name = attachment.file.name
        record_file(document, request.user, ProjectEvent.Kind.FILE_REMOVED, before=attachment.original_name)
        attachment.delete()
        transaction.on_commit(lambda: default_storage.delete(name), robust=True)
    messages.success(request, 'Файл удалён.')
    return redirect(document)


@login_required
@require_POST
def attachment_replace(request, pk):
    form = AttachmentForm(request.POST, request.FILES)
    if not form.is_valid():
        attachment = get_object_or_404(Attachment, pk=pk)
        messages.error(request, 'Не удалось заменить файл: ' + '; '.join(form.errors.get('file', [])))
        return redirect(attachment.owner)
    uploaded = form.cleaned_data['file']
    with mutation_lock():
        attachment = get_object_or_404(Attachment, pk=pk)
        old_name = attachment.file.name
        previous_original_name = attachment.original_name
        attachment.file = uploaded
        attachment.original_name = Path(uploaded.name).name[:255]
        _save_attachment(attachment, old_name, user=request.user, previous_original_name=previous_original_name)
    messages.success(request, 'Файл заменён.')
    return redirect(attachment.owner)


class InvoiceList(LoginRequiredMixin, ListView):
    model = Invoice
    template_name = 'catalog/finance_list.html'
    context_object_name = 'items'
    extra_context = {'kind': 'invoices', 'heading': 'Счета'}


class PaymentList(LoginRequiredMixin, ListView):
    model = Payment
    template_name = 'catalog/finance_list.html'
    context_object_name = 'items'
    extra_context = {'kind': 'payments', 'heading': 'Оплаты'}


class InvoiceCreate(LoginRequiredMixin, CreateView):
    model = Invoice
    form_class = InvoiceForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Новый счёт'}

    def get_initial(self):
        project_id = _optional_id(self.request.GET.get('project', ''))
        project = Project.objects.filter(pk=project_id).first() if project_id else None
        return {'project': project.pk, 'customer': project.customer_id} if project else {}


class PaymentCreate(LoginRequiredMixin, CreateView):
    model = Payment
    form_class = PaymentForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Новая оплата'}

    def get_initial(self):
        invoice_id = _optional_id(self.request.GET.get('invoice', ''))
        invoice = Invoice.objects.filter(pk=invoice_id).first() if invoice_id else None
        return {'invoice': invoice.pk, 'customer': invoice.customer_id} if invoice else {}


class InvoiceDetail(LoginRequiredMixin, DetailView):
    model = Invoice
    template_name = 'catalog/invoice_detail.html'


class PaymentDetail(LoginRequiredMixin, DetailView):
    model = Payment
    template_name = 'catalog/payment_detail.html'


class InvoiceUpdate(LoginRequiredMixin, UpdateView):
    model = Invoice
    form_class = InvoiceForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Изменить счёт'}


class PaymentUpdate(LoginRequiredMixin, UpdateView):
    model = Payment
    form_class = PaymentForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Изменить оплату'}


class TagCreate(LoginRequiredMixin, CreateView):
    model = Tag
    form_class = TagForm
    template_name = 'catalog/form.html'
    extra_context = {'heading': 'Новый тег'}
    success_url = reverse_lazy('document_list')


@login_required
def search(request):
    query = request.GET.get('q', '').strip()[:250]
    words = query.casefold().replace('ё', 'е').split()
    def matches(*values):
        text = ' '.join(str(v or '') for v in values).casefold().replace('ё', 'е')
        return bool(words) and all(word in text for word in words)
    results = []
    if words:
        for c in Customer.objects.filter(archived=False):
            if matches(c.name, c.notes): results.append(('Заказчик', c.name, '', c.get_absolute_url()))
        for p in Project.objects.filter(archived=False, customer__archived=False).select_related('customer').prefetch_related('links').iterator(chunk_size=200):
            link_text = ' '.join(f'{link.title} {link.path}' for link in p.links.all())
            if matches(p.name, p.code, p.address, p.description, p.folder_path, link_text): results.append(('Проект', p.name, p.customer.name, p.get_absolute_url()))
        for d in Document.objects.filter(customer__archived=False).exclude(project__archived=True).select_related('customer', 'project').prefetch_related('tags', 'attachments').iterator(chunk_size=200):
            if matches(d.title, d.number, d.description, ' '.join(t.name for t in d.tags.all())):
                results.append(('Документ', d.title, str(d.customer), d.get_absolute_url()))
            for f in d.attachments.all():
                if matches(f.original_name): results.append(('Файл', f.original_name, d.title, d.get_absolute_url()))
        for f in Attachment.objects.filter(document__isnull=True).select_related('invoice', 'payment'):
            if matches(f.original_name): results.append(('Файл', f.original_name, str(f.owner), f.owner.get_absolute_url()))
        for i in Invoice.objects.select_related('customer'):
            if matches(i.number, i.notes): results.append(('Счёт', str(i), str(i.customer), i.get_absolute_url()))
        for p in Payment.objects.select_related('customer'):
            if matches(p.notes): results.append(('Оплата', str(p), str(p.customer), p.get_absolute_url()))
    selected_type = request.GET.get('type', '')
    if selected_type:
        results = [result for result in results if result[0] == selected_type]
    from django.shortcuts import render
    return render(request, 'catalog/search.html', {'query': query, 'results': results, 'selected_type': selected_type})


@login_required
@require_POST
def finance_attachment_add(request, kind, pk):
    model = {'invoice': Invoice, 'payment': Payment}.get(kind)
    if model is None:
        raise Http404
    form = AttachmentForm(request.POST, request.FILES)
    if form.is_valid():
        uploaded = form.cleaned_data['file']
        with mutation_lock():
            owner = get_object_or_404(model, pk=pk)
            _save_attachment(Attachment(**{kind: owner}, file=uploaded, original_name=Path(uploaded.name).name[:255]), user=request.user)
        messages.success(request, 'Файл загружен.')
    else:
        owner = get_object_or_404(model, pk=pk)
        messages.error(request, 'Не удалось загрузить файл: ' + '; '.join(form.errors.get('file', [])))
    return redirect(owner)


from django.contrib.admin.views.decorators import staff_member_required


@staff_member_required
@require_http_methods(["GET", "POST"])
def backup_status(request):
    import json
    import shutil
    from django.shortcuts import render
    directory = backup_dir()
    status = None
    worker = get_worker()
    if request.method == 'POST':
        if worker is None:
            messages.error(request, 'Сервер запущен без фонового резервирования. Используйте штатный запуск.')
        elif worker.request_backup():
            messages.success(request, 'Создание копии поставлено в очередь. Через некоторое время обновите страницу.')
        else:
            messages.info(request, 'Копирование уже в очереди или выполняется.')
        return redirect('backup_status')
    try:
        try:
            status = json.loads((directory / 'status.json').read_text(encoding='utf-8'))
            if not isinstance(status, dict):
                raise ValueError
        except FileNotFoundError:
            pass
        except ValueError:
            status = {'state': 'error', 'message': 'Не удалось прочитать состояние резервирования.'}
        copies, total = [], 0
        for path in backup_archives(directory):
            try:
                total += path.stat().st_size
            except FileNotFoundError:  # The worker may rotate files during this request.
                continue
            copies.append(path)
        free = shutil.disk_usage(directory if directory.is_dir() else settings.BASE_DIR).free
    except OSError:
        status = {'state': 'error', 'message': 'Каталог резервных копий недоступен.'}
        copies, total, free = [], 0, None
    return render(request, 'catalog/backup_status.html', {
        'status': status, 'copies': copies, 'total_size': total, 'free_space': free,
        'worker_available': worker is not None, 'busy': worker.busy if worker else False,
        'schedule_enabled': settings.BACKUP_ENABLED, 'schedule_time': settings.BACKUP_TIME,
        'schedule_timezone': settings.TIME_ZONE, 'keep': settings.BACKUP_KEEP,
    })


from .forms import ProjectLinkForm
from .models import ProjectLink


@login_required
def project_link_add(request, pk):
    from django.shortcuts import render
    project = get_object_or_404(Project, pk=pk)
    form = ProjectLinkForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        link = form.save(commit=False)
        link.project = project
        link.save()
        messages.success(request, 'Ссылка добавлена.')
        return redirect(project)
    return render(request, 'catalog/form.html', {'form': form, 'heading': 'Новая ссылка', 'cancel_url': project.get_absolute_url()})


@login_required
@require_POST
def project_link_delete(request, pk):
    link = get_object_or_404(ProjectLink, pk=pk)
    project = link.project
    link.delete()
    messages.success(request, 'Ссылка удалена. Файлы в папке не изменены.')
    return redirect(project)


@login_required
@require_POST
def document_delete(request, pk):
    with mutation_lock(), transaction.atomic():
        document = get_object_or_404(Document, pk=pk)
        names = []
        for name, original in document.attachments.values_list('file', 'original_name'):
            names.append(name)
            record_file(document, request.user, ProjectEvent.Kind.FILE_REMOVED, before=original)
        document.delete()
        for name in names:
            transaction.on_commit(lambda name=name: default_storage.delete(name), robust=True)
    messages.success(request, 'Документ и его загруженные файлы удалены.')
    return redirect('document_list')


@login_required
@require_POST
def finance_delete(request, kind, pk):
    model = {'invoice': Invoice, 'payment': Payment}.get(kind)
    if model is None:
        raise Http404
    with mutation_lock(), transaction.atomic():
        item = get_object_or_404(model, pk=pk)
        if kind == 'invoice' and item.payments.exists():
            messages.error(request, 'Сначала отвяжите или удалите связанные оплаты.')
            return redirect(item)
        names = []
        for name, original in item.attachments.values_list('file', 'original_name'):
            names.append(name)
            record_file(item, request.user, ProjectEvent.Kind.FILE_REMOVED, before=original)
        item.delete()
        for name in names:
            transaction.on_commit(lambda name=name: default_storage.delete(name), robust=True)
    messages.success(request, 'Запись и её файлы удалены.')
    return redirect('invoice_list' if kind == 'invoice' else 'payment_list')
