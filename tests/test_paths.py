# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Path functions without database (working paper S02, T2); only in
temporary directories"""
import os
import tempfile
import unittest

from trytond.modules.account_banking_folder.core import paths


class PathsTestCase(unittest.TestCase):
    "Test the path functions"

    def test_clean(self):
        "Backslash to slash, without trailing separator"
        self.assertEqual(paths.clean('Ges1\\IN_CAMT'), 'Ges1/IN_CAMT')
        self.assertEqual(paths.clean('Ges1/IN_CAMT/'), 'Ges1/IN_CAMT')
        self.assertEqual(paths.clean('/'), '/')
        self.assertIsNone(paths.clean(''))
        self.assertIsNone(paths.clean(None))

    def test_check_relative_valid(self):
        "Relative paths are valid"
        for path, expected in [
                ('IN_CAMT', 'IN_CAMT'),
                ('Ges1/IN_CAMT', 'Ges1/IN_CAMT'),
                ('Ges1\\IN_CAMT', 'Ges1/IN_CAMT'),
                ('Ges 1/Archiv Kontoauszüge', 'Ges 1/Archiv Kontoauszüge'),
                ('a..b/c', 'a..b/c'),
                ]:
            with self.subTest(path=path):
                self.assertEqual(paths.check_relative(path), expected)

    def test_check_relative_invalid(self):
        "Absolute, drive, UNC, parent, current and empty parts are rejected"
        for path, code in [
                ('/mnt/IN_CAMT', paths.ABSOLUTE),
                ('\\IN_CAMT', paths.ABSOLUTE),
                ('C:\\IN_CAMT', paths.DRIVE),
                ('C:IN_CAMT', paths.DRIVE),
                ('c:/IN_CAMT', paths.DRIVE),
                ('\\\\server\\share\\IN_CAMT', paths.UNC),
                ('//server/share', paths.UNC),
                ('..', paths.PARENT),
                ('Ges1/../IN_CAMT', paths.PARENT),
                ('Ges1\\..\\IN_CAMT', paths.PARENT),
                ('Ges1/./IN_CAMT', paths.CURRENT),
                ('Ges1//IN_CAMT', paths.EMPTY_PART),
                ('', paths.EMPTY_PART),
                ]:
            with self.subTest(path=path):
                with self.assertRaises(paths.PathError) as cm:
                    paths.check_relative(path)
                self.assertEqual(cm.exception.code, code)

    def test_normalize_nested(self):
        "Normalised comparison: case, separator, trailing separator"
        self.assertEqual(paths.normalize('Ges1\\IN_CAMT/'), 'ges1/in_camt')
        for path, other, expected in [
                ('Ges1/IN_CAMT', 'ges1/in_camt', True),
                ('Ges1/IN_CAMT', 'Ges1\\IN_CAMT\\', True),
                ('Ges1/IN_CAMT', 'Ges1/IN_CAMT/Archiv', True),
                ('Ges1/IN_CAMT/Archiv', 'Ges1/IN_CAMT', True),
                ('Ges1', 'Ges1/OUT_PAIN', True),
                ('Ges1/IN_CAMT', 'Ges1/IN_CAMT_Archiv', False),
                ('Ges1/IN_CAMT', 'Ges2/IN_CAMT', False),
                ('Ges1/IN_CAMT', None, False),
                ]:
            with self.subTest(path=path, other=other):
                self.assertEqual(paths.nested(path, other), expected)

    def test_is_absolute_root(self):
        "Root: POSIX, drive or UNC"
        for root, expected in [
                ('/mnt/FiBu_Banking', True),
                ('C:\\FiBu_Banking', True),
                ('D:/FiBu_Banking', True),
                ('\\\\Server\\FiBu_Banking', True),
                ('//Server/FiBu_Banking', True),
                ('FiBu_Banking', False),
                ('C:FiBu_Banking', False),
                ('\\\\Server', False),
                ('', False),
                (None, False),
                ]:
            with self.subTest(root=root):
                self.assertEqual(paths.is_absolute_root(root), expected)

    def test_resolve(self):
        "Resolution below the root; symbolic link to outside is rejected"
        with tempfile.TemporaryDirectory() as root, \
                tempfile.TemporaryDirectory() as outside:
            os.mkdir(os.path.join(root, 'Ges1'))
            os.mkdir(os.path.join(root, 'Ges1', 'IN_CAMT'))
            real_root = os.path.realpath(root)
            self.assertEqual(
                paths.resolve(root, 'Ges1\\IN_CAMT'),
                os.path.join(real_root, 'Ges1', 'IN_CAMT'))
            # not existing folders are resolved as well (finding later)
            self.assertEqual(
                paths.resolve(root, 'Ges2/OUT_PAIN'),
                os.path.join(real_root, 'Ges2', 'OUT_PAIN'))

            os.symlink(outside, os.path.join(root, 'Ges1', 'link'))
            os.symlink(
                os.path.join(root, 'Ges1', 'IN_CAMT'),
                os.path.join(root, 'Ges1', 'inner'))
            self.assertEqual(
                paths.resolve(root, 'Ges1/inner'),
                os.path.join(real_root, 'Ges1', 'IN_CAMT'))
            os.symlink(root, os.path.join(root, 'Ges1', 'self'))
            for path, code in [
                    ('Ges1/link', paths.OUTSIDE_ROOT),
                    ('Ges1/link/IN_CAMT', paths.OUTSIDE_ROOT),
                    ('Ges1/self', paths.OUTSIDE_ROOT),
                    ('../IN_CAMT', paths.PARENT),
                    ('/etc', paths.ABSOLUTE),
                    ]:
                with self.subTest(path=path):
                    with self.assertRaises(paths.PathError) as cm:
                        paths.resolve(root, path)
                    self.assertEqual(cm.exception.code, code)

            for invalid_root in ['relative', '', None]:
                with self.subTest(root=invalid_root):
                    with self.assertRaises(paths.PathError) as cm:
                        paths.resolve(invalid_root, 'Ges1/IN_CAMT')
                    self.assertEqual(cm.exception.code, paths.ROOT_INVALID)

    def test_check_folder(self):
        "Findings of a folder without changing anything"
        with tempfile.TemporaryDirectory() as root:
            folder = os.path.join(root, 'IN_CAMT')
            os.mkdir(folder)
            file_ = os.path.join(root, 'file.xml')
            with open(file_, 'wb') as fp:
                fp.write(b'<Document/>')
            before = sorted(os.listdir(root))

            self.assertEqual(paths.check_folder(folder, read=True), [])
            self.assertEqual(
                paths.check_folder(os.path.join(root, 'missing')),
                [paths.MISSING])
            self.assertEqual(
                paths.check_folder(file_), [paths.NOT_DIRECTORY])

            os.chmod(folder, 0o500)
            try:
                if os.access(folder, os.W_OK):
                    self.skipTest("user has write access regardless of mode")
                self.assertEqual(
                    paths.check_folder(folder), [paths.NO_ACCESS])
            finally:
                os.chmod(folder, 0o700)
            os.chmod(folder, 0o300)
            try:
                self.assertEqual(paths.check_folder(folder), [])
                if not os.access(folder, os.R_OK):
                    self.assertEqual(
                        paths.check_folder(folder, read=True),
                        [paths.NO_ACCESS])
            finally:
                os.chmod(folder, 0o700)
            self.assertEqual(sorted(os.listdir(root)), before)
            self.assertEqual(os.listdir(folder), [])

    def test_same_device(self):
        "Folders of the same temporary directory are on the same device"
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, 'a'))
            os.mkdir(os.path.join(root, 'b'))
            self.assertTrue(paths.same_device(
                    os.path.join(root, 'a'), os.path.join(root, 'b')))
