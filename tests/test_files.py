# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""File functions and camt documents without database (working paper S03,
T2, T-W); only in temporary directories"""
import datetime
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from trytond.modules.account_banking_folder.camt import documents
from trytond.modules.account_banking_folder.core import files
from trytond.modules.account_banking_folder.tests import camt_data

try:
    import fcntl
except ImportError:
    fcntl = None


def write(path, data, age=None):
    with open(path, 'wb') as file_:
        file_.write(data)
    if age is not None:
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
    return path


class FilesTestCase(unittest.TestCase):
    "Test the file functions"

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = self.tempdir.name
        self.addCleanup(self.tempdir.cleanup)

    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def test_list_files(self):
        "Pattern without case, not recursive, without hidden files"
        for name in ['a.xml', 'B.XML', '.hidden.xml', 'c.txt']:
            write(self.path(name), b'x')
        os.mkdir(self.path('sub.xml'))
        write(self.path('sub.xml', 'd.xml'), b'x')
        self.assertEqual(
            files.list_files(self.root, files.patterns('*.xml')),
            ['B.XML', 'a.xml'])
        self.assertEqual(
            files.list_files(self.root, files.patterns('*.xml *.TXT')),
            ['B.XML', 'a.xml', 'c.txt'])
        self.assertEqual(files.list_files(self.root, []), [])

    def test_readiness(self):
        "T2: missing, empty, too young, ready, changing between measurements"
        path = self.path('a.xml')
        self.assertEqual(files.measure(path), files.MISSING)
        self.assertEqual(
            files.first_check(files.measure(path), 0), files.MISSING)
        write(path, b'')
        self.assertEqual(files.first_check(files.measure(path), 0),
            files.EMPTY)
        write(path, b'<a/>')
        self.assertEqual(files.first_check(files.measure(path), 30),
            files.TOO_YOUNG)
        write(path, b'<a/>', age=60)
        first = files.measure(path)
        self.assertEqual(files.first_check(first, 30), files.READY)
        self.assertEqual(
            files.second_check(first, files.measure(path)), files.READY)
        # growing: size and time differ at the second measurement
        with open(path, 'ab') as file_:
            file_.write(b'more')
        self.assertEqual(
            files.second_check(first, files.measure(path)), files.CHANGING)
        os.remove(path)
        self.assertEqual(
            files.second_check(first, files.measure(path)), files.MISSING)
        os.mkdir(path)
        self.assertEqual(files.measure(path), files.NOT_FILE)

    @unittest.skipIf(fcntl is None, "flock only on POSIX")
    def test_read_exclusive(self):
        "T2: a file opened with a lock by another process is not read"
        path = write(self.path('a.xml'), b'<a/>')
        self.assertEqual(files.read_exclusive(path), b'<a/>')
        with open(path, 'rb') as other:
            fcntl.flock(other.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(files.FileLocked):
                files.read_exclusive(path)
        self.assertEqual(files.read_exclusive(path), b'<a/>')
        with self.assertRaises(FileNotFoundError):
            files.read_exclusive(self.path('missing.xml'))

    def test_unique_name(self):
        "F-CAMT-17: counter suffix, reserved names, without case"
        self.assertEqual(files.unique_name(self.root, 'a.xml'), 'a.xml')
        write(self.path('a.xml'), b'x')
        self.assertEqual(files.unique_name(self.root, 'a.xml'), 'a_1.xml')
        self.assertEqual(
            files.unique_name(self.root, 'a.xml', ['A_1.XML']), 'a_2.xml')

    def folders(self):
        source = self.path('IN_CAMT')
        target = self.path('archive')
        os.mkdir(source)
        os.mkdir(target)
        return source, target

    def test_move_verified(self):
        "D6 (3): verified copy, rename, original removed"
        source, target = self.folders()
        path = write(os.path.join(source, 'a.xml'), b'<a/>')
        checksum = files.sha256(b'<a/>')
        result = files.move_verified(path, target, 'a.xml', 7, checksum)
        self.assertEqual(result, (files.MOVED, checksum))
        self.assertFalse(os.path.exists(path))
        self.assertEqual(os.listdir(target), ['a.xml'])
        with open(os.path.join(target, 'a.xml'), 'rb') as file_:
            self.assertEqual(file_.read(), b'<a/>')

    def test_move_never_overwrites(self):
        "N-02: an existing target with other content is not overwritten"
        source, target = self.folders()
        path = write(os.path.join(source, 'a.xml'), b'<a/>')
        write(os.path.join(target, 'a.xml'), b'<other/>')
        result, _ = files.move_verified(path, target, 'a.xml', 7)
        self.assertEqual(result, files.TARGET_EXISTS)
        self.assertTrue(os.path.exists(path))
        with open(os.path.join(target, 'a.xml'), 'rb') as file_:
            self.assertEqual(file_.read(), b'<other/>')

    def test_move_source_changed(self):
        "Imported file changed afterwards: nothing copied, nothing removed"
        source, target = self.folders()
        path = write(os.path.join(source, 'a.xml'), b'<changed/>')
        result, _ = files.move_verified(
            path, target, 'a.xml', 7, files.sha256(b'<a/>'))
        self.assertEqual(result, files.SOURCE_CHANGED)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(os.listdir(target), [])

    def test_move_original_changed(self):
        "The original changes between copy and removal: it stays (warning)"
        source, target = self.folders()
        path = write(os.path.join(source, 'a.xml'), b'<a/>')
        original = files.read
        calls = []

        def read(name):
            data = original(name)
            if name == path:
                calls.append(name)
                if len(calls) == 2:
                    return b'<changed/>'
            return data
        with patch.object(files, 'read', read):
            result, _ = files.move_verified(path, target, 'a.xml', 7)
        self.assertEqual(result, files.ORIGINAL_KEPT)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(os.listdir(target), ['a.xml'])

    def test_move_restart(self):
        """T-W: an own temporary copy of an aborted run is replaced; a
        finished copy with the same content counts, the original is
        removed; a missing source with a finished copy is done"""
        source, target = self.folders()
        path = write(os.path.join(source, 'a.xml'), b'<a/>')
        checksum = files.sha256(b'<a/>')
        temp = os.path.join(target, files.temp_name('a.xml', 7))
        write(temp, b'<a')
        self.assertEqual(
            files.move_verified(path, target, 'a.xml', 7, checksum)[0],
            files.MOVED)
        self.assertEqual(os.listdir(target), ['a.xml'])
        # copy finished, original still present
        path = write(os.path.join(source, 'a.xml'), b'<a/>')
        self.assertEqual(
            files.move_verified(path, target, 'a.xml', 7, checksum)[0],
            files.MOVED)
        self.assertFalse(os.path.exists(path))
        # copy finished, original removed, database not yet updated
        self.assertEqual(
            files.move_verified(path, target, 'a.xml', 7, checksum)[0],
            files.MOVED)
        # neither source nor copy
        self.assertEqual(
            files.move_verified(path, target, 'b.xml', 7, checksum)[0],
            files.SOURCE_MISSING)

    def test_move_copy_mismatch(self):
        "A copy that differs is removed, the original stays"
        source, target = self.folders()
        path = write(os.path.join(source, 'a.xml'), b'<a/>')
        original = files.read

        def read(name):
            if name.endswith('.tmp'):
                return b'<broken'
            return original(name)
        with patch.object(files, 'read', read):
            with self.assertRaises(files.CopyMismatch):
                files.move_verified(path, target, 'a.xml', 7)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(os.listdir(target), [])


class DocumentsTestCase(unittest.TestCase):
    "Test the analysis of camt documents"

    def test_iban(self):
        "Invented IBANs have valid check digits"
        self.assertEqual(camt_data.iban(4711), 'DE14123456780000004711')
        account = camt_data.new_iban()
        number = int(''.join(
                str(int(c, 36)) for c in account[4:] + account[:4]))
        self.assertEqual(number % 97, 1)

    def test_analyse_053(self):
        "Format, MsgId, statement features"
        account = camt_data.iban(4711)
        data = camt_data.camt_xml([
                camt_data.statement(
                    account, 'S1', '17', datetime.date(2026, 11, 30), 2),
                camt_data.statement(account, 'S2', None, None, 0),
                ], message_id='M1')
        doc, = documents.analyse_file(data, 'a.xml')
        self.assertEqual(doc['format'], 'camt_053_001')
        self.assertEqual(doc['message_id'], 'M1')
        first, second = doc['statements']
        self.assertEqual(first, {
                'id': 'S1', 'account_number': account, 'currency': 'EUR',
                'sequence': '17', 'to_date': datetime.date(2026, 11, 30),
                'entries': 2})
        self.assertEqual(
            (second['sequence'], second['to_date'], second['entries']),
            (None, None, 0))

    def test_analyse_formats(self):
        "camt.052 and camt.054, other versions; unknown namespace"
        account = camt_data.iban(4711)
        for kind, version in [('052', '08'), ('054', '08'), ('053', '02')]:
            data = camt_data.camt_xml(
                [camt_data.statement(account)], kind=kind, version=version)
            doc, = documents.analyse_file(data, 'a.xml')
            self.assertEqual(doc['format'], 'camt_%s_001' % kind)
            self.assertEqual(len(doc['statements']), 1)
        data = (b'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:'
            b'pain.001.001.09"/>')
        with self.assertRaises(documents.DocumentError) as cm:
            documents.analyse_file(data, 'a.xml')
        self.assertEqual(cm.exception.code, documents.UNKNOWN_FORMAT)

    def test_malformed(self):
        "Not well-formed XML; no entity expansion"
        with self.assertRaises(documents.DocumentError) as cm:
            documents.analyse_file(b'<Document><Stmt>', 'a.xml')
        self.assertEqual(cm.exception.code, documents.MALFORMED)

    def test_zip(self):
        """S11 (F8, D18): a ZIP file is recognized by its first bytes and
        not opened; analyse does not read ZIP members"""
        account = camt_data.iban(4711)
        data = camt_data.zip_file({
                'a.xml': camt_data.camt_xml([camt_data.statement(account)]),
                })
        self.assertTrue(documents.is_zip(data))
        self.assertFalse(documents.is_zip(
                camt_data.camt_xml([camt_data.statement(account)])))
        self.assertFalse(documents.is_zip(b''))
        self.assertFalse(hasattr(documents, 'split'))
        self.assertFalse(hasattr(documents, 'zipfile'))
        with self.assertRaises(documents.DocumentError) as cm:
            documents.analyse_file(data, 'f.zip')
        self.assertEqual(cm.exception.code, documents.MALFORMED)
