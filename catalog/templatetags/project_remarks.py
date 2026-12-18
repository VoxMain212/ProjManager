from django import template


register = template.Library()


@register.inclusion_tag('catalog/project_remarks.html', takes_context=True)
def project_remarks(context, project):
    return {
        'project': project,
        'remarks': project.remarks.select_related('document'),
        'csrf_token': context.get('csrf_token'),
    }
