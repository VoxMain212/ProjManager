"""Read-only management digest of existing projects and invoices."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import BigIntegerField, Count, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_safe

from .models import Invoice, Project


SECTIONS = (
    ('week', 'Выдачи на неделе'),
    ('overdue', 'Просрочки'),
    ('blockers', 'Блокировки'),
    ('finance', 'Неполные оплаты'),
)


def _payment_issues():
    # Keep open balances even if the underlying project has been archived:
    # archive is a catalog operation, not evidence that an invoice is settled.
    return Invoice.objects.select_related('customer', 'project').annotate(
        paid_kopecks=Coalesce(Sum('payments__amount_kopecks'), Value(0), output_field=BigIntegerField()),
        missing_amount_count=Count('payments', filter=Q(payments__amount_kopecks__isnull=True)),
    ).filter(
        Q(amount_kopecks__isnull=True)
        | Q(paid_kopecks__lt=F('amount_kopecks'))
        | Q(missing_amount_count__gt=0)
    ).order_by(F('date').asc(nulls_last=True), 'pk')


@login_required
@require_safe
def director_dashboard(request):
    today = timezone.localdate()
    monday = today - timedelta(days=today.weekday())
    sunday = monday + timedelta(days=6)
    active = Project.objects.filter(archived=False, customer__archived=False).exclude(
        stage=Project.Stage.COMPLETE,
    ).select_related('customer')
    ordered = active.order_by(F('due_date').asc(nulls_last=True), 'name', 'pk')
    datasets = {
        'week': ordered.filter(due_date__range=(monday, sunday)),
        'overdue': ordered.filter(due_date__lt=today),
        'blockers': ordered.exclude(blocker=''),
        'finance': _payment_issues(),
    }
    selected = request.GET.get('section', 'week')
    if selected not in datasets:
        selected = 'week'
    counters = {key: Paginator(qs, 25) for key, qs in datasets.items()}
    page_obj = counters[selected].get_page(request.GET.get('page'))
    finance_rows = []
    if selected == 'finance':
        for invoice in page_obj:
            amount = invoice.amount_kopecks
            # This is the known balance; missing amounts are shown separately
            # rather than making an unknown payment look like a confirmed zero.
            remaining = None if amount is None else Decimal(max(amount - invoice.paid_kopecks, 0)) / 100
            finance_rows.append({
                'invoice': invoice,
                'paid': Decimal(invoice.paid_kopecks) / 100,
                'remaining': remaining,
            })
    return render(request, 'catalog/director_dashboard.html', {
        'heading': 'Сводка руководителя',
        'monday': monday,
        'sunday': sunday,
        'today': today,
        'selected': selected,
        'sections': [(key, title, counters[key].count) for key, title in SECTIONS],
        'page_obj': page_obj,
        'finance_rows': finance_rows,
    })
