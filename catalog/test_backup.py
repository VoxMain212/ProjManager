import sqlite3
import tempfile
import zipfile
from contextlib import closing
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
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('CREATE TABLE catalog_attachment (file TEXT)')
            db.execute("INSERT INTO catalog_attachment VALUES ('a.pdf')")
        self.destination = self.root / 'backups'

    def test_backup_restore_and_retention(self):
        self.destination.mkdir()
        unrelated = self.destination / 'backup-2024.zip'
        unrelated.write_bytes(b'other application')
        for _ in range(4):
            latest = create_backup(self.database, self.media, self.destination, keep=3)
        self.assertEqual(unrelated.read_bytes(), b'other application')
        self.assertEqual(len(set(self.destination.glob('backup-*.zip')) - {unrelated}), 3)
        restored = restore_to_empty_directory(latest, self.root / 'restored')
        self.assertEqual((restored / 'uploads/a.pdf').read_bytes(), b'PDF sample')
        with closing(sqlite3.connect(restored / 'db.sqlite3')) as db:
            self.assertEqual(db.execute('SELECT file FROM catalog_attachment').fetchone()[0], 'a.pdf')

    def test_existing_copy_since_cutoff_blocks_redundant_scheduled_backup(self):
        first = create_backup(self.database, self.media, self.destination)
        cutoff = first.stat().st_mtime
        self.assertIsNone(create_backup(self.database, self.media, self.destination, not_before=cutoff))
        self.assertEqual(list(self.destination.glob('backup-*.zip')), [first])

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

    def test_connections_closed_and_empty_directory_supported(self):
        connect = sqlite3.connect
        handles = []

        def track(*args, **kwargs):
            handles.append(connect(*args, **kwargs))
            return handles[-1]

        output = self.root / 'проверка'
        output.mkdir()
        with patch('catalog.backup.sqlite3.connect', side_effect=track):
            result = create_backup(self.database, self.media, self.destination)
            restore_to_empty_directory(result, output)
        self.assertEqual((output / 'uploads/a.pdf').read_bytes(), b'PDF sample')
        for handle in handles:
            with self.assertRaises(sqlite3.ProgrammingError):
                handle.execute('SELECT 1')

    def test_incomplete_legacy_archive_does_not_publish_partial_data(self):
        archive = self.root / 'old.zip'
        output = self.root / 'output'
        output.mkdir()
        with zipfile.ZipFile(archive, 'w') as z:
            z.write(self.database, 'db.sqlite3')
        with self.assertRaises(ValueError):
            restore_to_empty_directory(archive, output)
        self.assertEqual(list(output.iterdir()), [])
        self.assertFalse(list(self.root.glob('projmanager-restore-*')))
        with zipfile.ZipFile(archive, 'a') as z:
            z.write(self.media / 'a.pdf', 'uploads/a.pdf')
        restore_to_empty_directory(archive, output)
        with self.assertRaises(ValueError):
            restore_to_empty_directory(archive, output)
        self.assertEqual((output / 'uploads/a.pdf').read_bytes(), b'PDF sample')

    def test_windows_names_checked_before_extraction(self):
        for name in ('NUL.pdf', 'draft.', 'A.pdf', 'note:1.txt'):
            with self.subTest(name=name):
                archive = self.root / 'unportable.zip'
                with zipfile.ZipFile(archive, 'w') as z:
                    z.write(self.database, 'db.sqlite3')
                    z.writestr('uploads/a.pdf', b'PDF sample')
                    z.writestr('uploads/' + name, b'other')
                with patch('catalog.backup._extract') as extract, self.assertRaises(ValueError):
                    restore_to_empty_directory(archive, self.root / 'output')
                extract.assert_not_called()

    def test_foreign_key_error_does_not_rotate_out_good_copy(self):
        previous = create_backup(self.database, self.media, self.destination, keep=1)
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute('PRAGMA foreign_keys = OFF')
            db.execute('CREATE TABLE parent (id INTEGER PRIMARY KEY)')
            db.execute('CREATE TABLE child (parent_id INTEGER REFERENCES parent(id))')
            db.execute('INSERT INTO child VALUES (1)')
        with self.assertRaises(ValueError):
            create_backup(self.database, self.media, self.destination, keep=1)
        self.assertTrue(previous.exists())
