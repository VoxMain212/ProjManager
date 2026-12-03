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
