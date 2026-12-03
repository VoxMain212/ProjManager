from django import forms
from .models import Customer, Project


class CustomerForm(forms.ModelForm):
    class Meta:
        model = Customer
        fields = ['name', 'notes']


class ProjectForm(forms.ModelForm):
    class Meta:
        model = Project
        fields = ['customer', 'name', 'code', 'address', 'status', 'folder_path', 'description']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['customer'].queryset = Customer.objects.filter(archived=False)

    def clean_customer(self):
        customer = self.cleaned_data['customer']
        if self.instance.pk and customer.pk != self.instance.customer_id and (self.instance.documents.exists() or self.instance.invoices.exists()):
            raise forms.ValidationError('Нельзя сменить заказчика проекта, пока к нему привязаны документы или счета.')
        return customer

from decimal import Decimal
from .models import Document, Invoice, Payment, Tag


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ['customer', 'project', 'title', 'number', 'date', 'description', 'tags']
        widgets = {'date': forms.DateInput(attrs={'type': 'date'}), 'tags': forms.CheckboxSelectMultiple}

    def clean(self):
        data = super().clean()
        customer, project = data.get('customer'), data.get('project')
        if customer and project and project.customer_id != customer.pk:
            self.add_error('project', 'Проект должен принадлежать выбранному заказчику.')
        return data


class MoneyFormMixin:
    amount = forms.DecimalField(label='Сумма, ₽', required=False, min_value=Decimal('0'), max_digits=14, decimal_places=2)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.amount_kopecks is not None:
            self.initial['amount'] = Decimal(self.instance.amount_kopecks) / 100

    def save(self, commit=True):
        instance = super().save(commit=False)
        value = self.cleaned_data['amount']
        instance.amount_kopecks = None if value is None else int(value * 100)
        if commit:
            instance.save()
            self.save_m2m()
        return instance


class InvoiceForm(MoneyFormMixin, forms.ModelForm):
    amount = MoneyFormMixin.amount

    class Meta:
        model = Invoice
        fields = ['customer', 'project', 'number', 'date', 'amount', 'notes']
        widgets = {'date': forms.DateInput(attrs={'type': 'date'})}

    def clean(self):
        data = super().clean()
        if data.get('customer') and data.get('project') and data['project'].customer_id != data['customer'].pk:
            self.add_error('project', 'Проект должен принадлежать выбранному заказчику.')
        if self.instance.pk and data.get('customer') and self.instance.customer_id != data['customer'].pk and self.instance.payments.exists():
            self.add_error('customer', 'Нельзя сменить заказчика счёта, пока к нему привязаны оплаты.')
        return data


class PaymentForm(MoneyFormMixin, forms.ModelForm):
    amount = MoneyFormMixin.amount

    class Meta:
        model = Payment
        fields = ['customer', 'invoice', 'date', 'amount', 'notes']
        widgets = {'date': forms.DateInput(attrs={'type': 'date'})}

    def clean(self):
        data = super().clean()
        if data.get('customer') and data.get('invoice') and data['invoice'].customer_id != data['customer'].pk:
            self.add_error('invoice', 'Счёт должен принадлежать выбранному заказчику.')
        return data


class AttachmentForm(forms.Form):
    file = forms.FileField(label='Файл')

    def clean_file(self):
        from pathlib import Path
        value = self.cleaned_data['file']
        if Path(value.name).suffix.lower() not in {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.png', '.jpg', '.jpeg', '.txt'}:
            raise forms.ValidationError('Допустимы PDF, Word, Excel, изображения и текстовые файлы.')
        if value.size > 50 * 1024 * 1024:
            raise forms.ValidationError('Размер файла не должен превышать 50 МБ.')
        return value


class TagForm(forms.ModelForm):
    class Meta:
        model = Tag
        fields = ['name']

    def clean_name(self):
        name = self.cleaned_data['name'].strip()
        if Tag.objects.filter(name__iexact=name).exists() or any(tag.name.casefold() == name.casefold() for tag in Tag.objects.all()):
            raise forms.ValidationError('Такой тег уже существует.')
        return name


from .models import ProjectLink


class ProjectLinkForm(forms.ModelForm):
    class Meta:
        model = ProjectLink
        fields = ['title', 'path']
