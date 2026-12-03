import sqlite3
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch
from django.test import SimpleTestCase, override_settings
from catalog.backup import create_backup, restore_to_empty_directory


class BackupTests(SimpleTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.override = override_settings(DATA_DIR=self.root)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.database = self.root / 'db.sqlite3'
        self.media = self.root / 'uploads'
        self.media.mkdir()
        (self.media / 'a.pdf').write_bytes(b'PDF sample')
        with sqlite3.connect(self.database) as db:
            db.execute('CREATE TABLE catalog_attachment (file TEXT)')
            db.execute("INSERT INTO catalog_attachment VALUES ('a.pdf')")
        self.destination = self.root / 'backups'

    def test_backup_restore_and_retention(self):
        for _ in range(4):
            latest = create_backup(self.database, self.media, self.destination, keep=3)
        self.assertEqual(len(list(self.destination.glob('backup-*.zip'))), 3)
        restored = restore_to_empty_directory(latest, self.root / 'restored')
        self.assertEqual((restored / 'uploads/a.pdf').read_bytes(), b'PDF sample')
        with sqlite3.connect(restored / 'db.sqlite3') as db:
            self.assertEqual(db.execute('SELECT file FROM catalog_attachment').fetchone()[0], 'a.pdf')

    def test_missing_file_does_not_remove_existing_backup(self):
        first = create_backup(self.database, self.media, self.destination)
        (self.media / 'a.pdf').unlink()
        with self.assertRaises(FileNotFoundError):
            create_backup(self.database, self.media, self.destination)
        self.assertTrue(first.exists())

    def test_restore_rejects_traversal(self):
        archive = self.root / 'bad.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr('db.sqlite3', b'fake')
            z.writestr('../outside', b'bad')
        with self.assertRaises(ValueError):
            restore_to_empty_directory(archive, self.root / 'output')
        self.assertFalse((self.root / 'outside').exists())
