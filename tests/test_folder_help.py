# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Value help of the folder fields (working paper S14, T4 and the wiring
of the standard mechanism); the folder tree only in temporary
directories. The functions without database are in test_paths.py.
Mixed into AccountBankingFolderTestCase."""
import os
import tempfile

from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction

#: S14 (F6): the folder fields with value help
FOLDER_FIELDS = [
    'camt_path', 'camt_archive_path', 'camt_error_path', 'pain_path',
    'pain_staging_path']


class FolderHelpTestMixin:
    "S14: value help of the folder fields"

    @with_transaction()
    def test_folder_help_fields(self):
        """F1, F6: the five folder fields have the value help of the
        standard (autocomplete in the definition, RPC method)"""
        Directory = Pool().get('banking.folder')
        definitions = Directory.fields_get(FOLDER_FIELDS)
        for name in FOLDER_FIELDS:
            with self.subTest(field=name):
                self.assertEqual(
                    definitions[name]['autocomplete'], [name])
                self.assertIn('autocomplete_%s' % name, Directory.__rpc__)

    @with_transaction()
    def test_folder_help(self):
        """T1 through the model, T4: suggestions for the administration;
        an empty list with exchange off, an invalid or missing root and
        for users without write access; no run, nothing created"""
        from .test_module import (
            ADMIN, as_user, banking_settings, create_user, unique)
        pool = Pool()
        Directory = pool.get('banking.folder')
        Run = pool.get('banking.run')
        company, = self.run_companies(1)
        admin = create_user(unique('help_admin'), [company], [ADMIN])
        statement = create_user(
            unique('help_statement'), [company],
            ['account.group_account', 'account_statement.group_statement'])
        runs = Run.search([], count=True)
        with tempfile.TemporaryDirectory() as root:
            for folder in ['banking/IN_CAMT', 'banking/OUT_PAIN', 'other']:
                os.makedirs(os.path.join(root, *folder.split('/')))
            before = sorted(os.listdir(root))
            with banking_settings(roots=root, exchange='True'):
                for name in FOLDER_FIELDS:
                    with self.subTest(field=name), as_user(admin):
                        directory = Directory(**{name: 'banking/'})
                        self.assertEqual(
                            getattr(directory, 'autocomplete_%s' % name)(),
                            ['banking/IN_CAMT', 'banking/OUT_PAIN'])
                with as_user(admin):
                    self.assertEqual(
                        Directory(camt_path=None).autocomplete_camt_path(),
                        ['banking', 'other'])
                    self.assertEqual(
                        Directory(pain_path='../').autocomplete_pain_path(),
                        [])
                with as_user(statement):
                    self.assertEqual(Directory(
                            camt_path='banking/').autocomplete_camt_path(),
                        [])
            for settings in [
                    {'roots': root, 'exchange': 'False'},
                    {'roots': None, 'exchange': 'True'},
                    {'roots': 'relative/root', 'exchange': 'True'},
                    {'roots': '%s, %s' % (root, root), 'exchange': 'True'},
                    ]:
                with self.subTest(settings=settings), \
                        banking_settings(**settings), as_user(admin):
                    self.assertEqual(Directory(
                            camt_path='banking/').autocomplete_camt_path(),
                        [])
            self.assertEqual(sorted(os.listdir(root)), before)
        # F7: no run
        self.assertEqual(Run.search([], count=True), runs)
