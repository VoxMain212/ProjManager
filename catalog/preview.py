"""Best-effort local conversion for document preview; original files stay untouched."""
import io
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.http import FileResponse
from django.shortcuts import render


def office_preview(request, attachment):
    configured = os.environ.get('PROJMANAGER_SOFFICE', '')
    executable = configured or shutil.which('soffice') or shutil.which('libreoffice')
    if not executable and os.name == 'nt':
        candidate = Path(os.environ.get('PROGRAMFILES', r'C:\Program Files')) / 'LibreOffice/program/soffice.exe'
        if candidate.is_file():
            executable = str(candidate)
    if not executable:
        return render(request, 'catalog/preview_unavailable.html', {'attachment': attachment, 'reason': 'Для просмотра Word и Excel установите LibreOffice на сервере.'})
    suffix = Path(attachment.original_name).suffix.lower()
    try:
        with tempfile.TemporaryDirectory(prefix='projmanager-preview-') as tmp:
            directory = Path(tmp)
            source = directory / ('document' + suffix)
            with attachment.file.open('rb') as uploaded, source.open('wb') as output:
                shutil.copyfileobj(uploaded, output)
            profile = (directory / 'profile').as_uri()
            subprocess.run([executable, '-env:UserInstallation=' + profile, '--headless', '--convert-to', 'pdf', '--outdir', str(directory), str(source)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=True)
            pdf = directory / 'document.pdf'
            if not pdf.is_file() or pdf.stat().st_size > 100 * 1024 * 1024:
                raise ValueError('Конвертация не создала подходящий PDF')
            content = pdf.read_bytes()
    except (OSError, ValueError, subprocess.SubprocessError):
        return render(request, 'catalog/preview_unavailable.html', {'attachment': attachment, 'reason': 'Не удалось подготовить просмотр этого файла.'})
    response = FileResponse(io.BytesIO(content), content_type='application/pdf', filename='preview.pdf')
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return response
