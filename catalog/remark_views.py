"""Remark operations use the catalog's existing login requirement."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .models import Document, Project, ProjectRemark


class ProjectRemarkForm(forms.ModelForm):
    class Meta:
        model = ProjectRemark
        fields = ['text', 'owner', 'due_date', 'document']
        widgets = {
            'text': forms.Textarea(attrs={'rows': 4}),
            'due_date': forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}),
        }

    def __init__(self, *args, project, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['document'].queryset = Document.objects.filter(project=project)
        self.fields['document'].help_text = 'Необязательно. Только документы этого проекта.'


def _remarks_url(project):
    return f'{project.get_absolute_url()}#project-remarks'


@login_required
@require_http_methods(['GET', 'POST'])
def project_remark_form(request, pk, remark_pk=None):
    project = get_object_or_404(Project, pk=pk)
    remark = None
    if remark_pk is not None:
        remark = get_object_or_404(project.remarks, pk=remark_pk, closed_at__isnull=True)
    form = ProjectRemarkForm(
        request.POST if request.method == 'POST' else None, instance=remark, project=project,
    )
    if request.method == 'POST' and form.is_valid():
        values = {field: form.cleaned_data[field] for field in form.Meta.fields}
        if remark is None:
            ProjectRemark.objects.create(project=project, **values)
        else:
            changed = project.remarks.filter(pk=remark.pk, closed_at__isnull=True).update(**values)
            if not changed:
                messages.warning(request, 'Замечание уже закрыто. Изменения не сохранены.')
                return redirect(_remarks_url(project))
        messages.success(request, 'Замечание сохранено.')
        return redirect(_remarks_url(project))
    return render(request, 'catalog/form.html', {
        'form': form,
        'heading': 'Новое замечание' if remark is None else 'Изменить замечание',
        'cancel_url': _remarks_url(project),
    })


@login_required
@require_POST
def project_remark_close(request, pk, remark_pk):
    project = get_object_or_404(Project, pk=pk)
    remark = get_object_or_404(project.remarks, pk=remark_pk)
    if project.remarks.filter(pk=remark.pk, closed_at__isnull=True).update(closed_at=timezone.now()):
        messages.success(request, 'Замечание закрыто.')
    return redirect(_remarks_url(project))
