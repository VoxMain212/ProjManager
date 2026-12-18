"""Production entry point for Waitress. Never creates a database or migrates it."""
import argparse
import filecmp
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
LOG = logging.getLogger("waitress.startup")


def setup_logs(data):
    directory = data / "logs"
    directory.mkdir(exist_ok=True)
    file_handler = RotatingFileHandler(
        directory / "server.log", maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    logger = logging.getLogger("waitress")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    for handler in (file_handler, logging.StreamHandler()):
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)


def checked_application():
    from config.wsgi import application
    from django.conf import settings
    from django.core.management import call_command
    from django.db import connections

    if not Path(settings.DATABASES["default"]["NAME"]).is_file():
        raise RuntimeError("База не найдена. Проверьте каталог данных и установку.")
    # A previous release may have app.css but not the new folder-picker assets.
    for asset in ("app.css", "app.js", "folder-picker.css", "folder-picker.js"):
        source = ROOT / "static" / asset
        target = settings.STATIC_ROOT / asset
        if not source.is_file():
            raise RuntimeError(f"Неполная установка: нет static/{asset}.")
        if not target.is_file() or not filecmp.cmp(source, target, shallow=False):
            raise RuntimeError(f"Обновите {asset}: manage.py collectstatic --noinput.")
    try:
        call_command("migrate", "--check", "--noinput", skip_checks=False, verbosity=0)
    except SystemExit as exc:
        raise RuntimeError("Есть неприменённые миграции. Сначала сделайте копию и обновите базу.") from exc
    finally:
        connections.close_all()
    return application


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listen", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--check", action="store_true", help="Check installation without binding a socket")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    os.environ["PROJMANAGER_REQUIRE_PRODUCTION"] = "1"
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    data = Path(os.environ.get("PROJMANAGER_DATA_DIR", ROOT / "data"))
    if not data.is_dir():
        parser.error("Каталог данных не найден. Проверьте PROJMANAGER_DATA_DIR и установку.")
    setup_logs(data)
    try:
        from django.conf import settings
        from waitress import create_server
        from catalog.backup_schedule import BackupWorker, set_worker

        app = checked_application()
        secure = settings.SESSION_COOKIE_SECURE
        if secure and args.listen not in {"127.0.0.1", "::1", "[::1]"}:
            raise RuntimeError("Для HTTPS установите локальный TLS-прокси и укажите -Listen 127.0.0.1.")
        if args.check:
            LOG.info("Проверка установки пройдена. Сервер не запущен.")
            return 0
        server = create_server(
            app,
            listen=f"{args.listen}:{args.port}",
            max_request_body_size=64 * 1024 * 1024,
            url_scheme="https" if secure else "http",
        )
        worker = BackupWorker()
        try:
            worker.start()
            set_worker(worker)
            server.run()
        finally:
            set_worker(None)
            worker.stop()
            server.close()
    except Exception:
        LOG.exception("Ошибка запуска или работы ProjManager")
        return 1
    LOG.info("Сервер остановлен.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
