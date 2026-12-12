# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Statement files banking.statement.file (working paper S03 ch. 7, T3 to T10,
T-W); mixed into AccountBankingFolderTestCase. The functions commit in
transactions of their own, so the tests commit their data first; folders
only in temporary directories, invented test data only."""
import contextlib
import datetime
import os
import tempfile
import time
import unittest
from unittest.mock import patch

from trytond.exceptions import UserError
from trytond.model.exceptions import AccessError, ValidationError
from trytond.modules.account.tests import create_chart
from trytond.modules.account_banking_folder.camt import camt_file
from trytond.modules.account_banking_folder.core import files, lock
from trytond.modules.account_banking_folder.tests import camt_data
from trytond.modules.company.tests import create_company
from trytond.pool import Pool
from trytond.pyson import PYSONDecoder, PYSONEncoder
from trytond.tests.test_tryton import with_transaction
from trytond.transaction import Transaction

LOGGER = 'trytond.modules.account_banking_folder'
STATEMENT = 'account_statement.group_statement'


class CamtTestMixin:
    "Tests of block S03 (camt files by hand, without cron)"

    # Setup

    def eur(self):
        Currency = Pool().get('currency.currency')
        currencies = Currency.search([('code', '=', 'EUR')], limit=1)
        if currencies:
            return currencies[0]
        currency, = Currency.create([{
                    'name': "Euro", 'symbol': "€", 'code': 'EUR'}])
        return currency

    def camt_company(self, name):
        "A company with chart of accounts in EUR"
        from .test_module import unique
        company = create_company(name=unique(name), currency=self.eur())
        with Transaction().set_user(0), \
                Transaction().set_context(company=company.id):
            create_chart(company)
        return company

    def statement_journal(self, company, iban=None):
        "Statement journal of the company for a new bank account"
        from .test_module import create_bank_account
        pool = Pool()
        AccountJournal = pool.get('account.journal')
        Account = pool.get('account.account')
        Journal = pool.get('account.statement.journal')
        iban = iban or camt_data.new_iban()
        account = create_bank_account(company.party, iban)
        journal, = AccountJournal.search([('type', '=', 'statement')],
            limit=1)
        with Transaction().set_context(company=company.id):
            cash, = Account.search([
                    ('company', '=', company.id),
                    ('type', '!=', None),
                    ('closed', '!=', True),
                    ('party_required', '=', False),
                    ], limit=1)
            statement_journal, = Journal.create([{
                        'name': "Bank %s" % iban,
                        'journal': journal.id,
                        'currency': company.currency.id,
                        'company': company.id,
                        'account': cash.id,
                        'bank_account': account.id,
                        'validation': 'balance',
                        }])
        return statement_journal, account, iban

    def camt_setup(self, root, companies=1, **values):
        """Companies with a journal each, a directory of all companies with
        its folders below the root; committed"""
        from .test_module import unique
        result = []
        for i in range(companies):
            company = self.camt_company("Banking camt %s" % (i + 1))
            journal, account, iban = self.statement_journal(company)
            result.append((company, journal, account, iban))
        prefix = unique('Camt')
        values.setdefault('camt_min_age', 0)
        directory = self.create_directory(
            [r[0] for r in result], prefix, **values)
        for name in ['camt_path', 'camt_archive_path', 'camt_error_path']:
            os.makedirs(self.folder(root, directory, name))
        from .test_module import commit
        commit()
        return directory, result

    def folder(self, root, directory, name):
        return os.path.join(root, *getattr(directory, name).split('/'))

    def put(self, root, directory, name, data, age=120):
        "A file of the banking software in IN_CAMT, older than the minimum age"
        path = os.path.join(self.folder(root, directory, 'camt_path'), name)
        with open(path, 'wb') as file_:
            file_.write(data)
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))
        return path

    def listing(self, root, directory, name):
        return sorted(os.listdir(self.folder(root, directory, name)))

    @contextlib.contextmanager
    def exchange(self, root):
        "Exchange on with the root, no wait between the measurements"
        from .test_module import banking_settings
        with banking_settings(roots=root, exchange='True'), \
                patch.object(files, 'MEASURE_INTERVAL', 0):
            yield

    def entries(self, directory, **domain):
        CamtFile = Pool().get('banking.statement.file')
        clause = [('directory', '=', directory.id)]
        clause.extend((k, '=', v) for k, v in domain.items())
        return list(CamtFile.search(clause, order=[('id', 'ASC')]))

    def collect(self, directories):
        "Fetch Statement Files (F10, F13) with captured logging; committed"
        from .test_module import commit
        CamtFile = Pool().get('banking.statement.file')
        with self.assertLogs(LOGGER, 'DEBUG'):
            feedback = CamtFile.collect_new(directories)
        commit()
        return feedback

    def call(self, function, records, **kwargs):
        "A function of the list with captured logging; committed"
        from .test_module import commit
        CamtFile = Pool().get('banking.statement.file')
        with self.assertLogs(LOGGER, 'DEBUG'):
            feedback = CamtFile.execute(function, records, **kwargs)
        commit()
        return feedback

    def run_of(self, feedback):
        Run = Pool().get('banking.run')
        run_id, = feedback.runs[-1:]
        return Run(run_id)

    # Tests

    @with_transaction()
    def test_camt_directory_fields(self):
        "S03 4.4: defaults and checks of the new directory fields"
        from .test_module import unique
        pool = Pool()
        Directory = pool.get('banking.folder')
        company, = self.run_companies(1)
        directory = self.create_directory([company], unique('Fields'))
        self.assertEqual(
            (directory.camt_auto_import, directory.camt_archive_days,
                directory.camt_dup_stmt_id, directory.camt_dup_sequence,
                directory.camt_dup_to_date),
            (False, 30, True, True, True))
        for values, message in [
                ({'camt_archive_days': -1}, 'must not be negative'),
                ({'camt_dup_stmt_id': False, 'camt_dup_sequence': False,
                    'camt_dup_to_date': False}, 'at least one feature'),
                ]:
            with self.subTest(values=values):
                with self.assertRaises(ValidationError) as cm:
                    Directory.write([directory], values)
                self.assertIn(message, str(cm.exception))
                # the rejected values stay in the test transaction
                Directory.write([directory], {
                        'camt_archive_days': 30, 'camt_dup_stmt_id': True,
                        'camt_dup_sequence': True, 'camt_dup_to_date': True})
        Directory.write([directory], {
                'camt_dup_stmt_id': False, 'camt_dup_to_date': False,
                'camt_archive_days': 0})

    @with_transaction()
    def test_camt_collect_check_assign(self):
        """T3, T4, T5: collect twice without duplicate entry; check;
        assign; run with steps and links; notification"""
        pool = Pool()
        Notification = pool.get('res.notification')
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, journal, _, iban),) = self.camt_setup(root)
            data = camt_data.camt_xml([camt_data.statement(iban)])
            self.put(root, directory, 'a.xml', data)
            self.put(root, directory, '.hidden.xml', data)
            self.put(root, directory, 'note.txt', b'x')
            with self.exchange(root):
                feedback = self.collect([directory])
                entry, = self.entries(directory)
                self.assertEqual(entry.state, 'ready')
                self.assertEqual(entry.filename, 'a.xml')
                self.assertEqual(
                    entry.source_path, directory.camt_path + '/a.xml')
                self.assertEqual(entry.company, company)
                self.assertEqual(list(entry.companies), [company])
                self.assertEqual(entry.sha256, files.sha256(data))
                self.assertEqual(entry.size, len(data))
                self.assertEqual(entry.file_format, 'camt_053_001')
                self.assertEqual(entry.account_numbers, iban)
                self.assertEqual(
                    (entry.statement_count, entry.entry_count), (1, 2))
                self.assertTrue(entry.message_id.startswith('MSG-'))
                self.assertTrue(entry.detected_at and entry.checked_at)
                self.assertEqual(feedback.new, [entry.id])
                run = self.run_of(feedback)
                self.assertEqual(
                    (run.direction, run.function, run.trigger, run.state),
                    ('camt', 'camt_collect', 'list', 'done'))
                self.assertEqual(list(run.camt_files), [entry])
                self.assertEqual(list(entry.runs), [run])
                self.assertIn('a.xml: collected', run.history)
                self.assertEqual(
                    run.summary, "1 collected, 1 done, 0 not ready, "
                    "0 with warning, 0 with error")
                user = Transaction().user
                self.assertEqual(len(Notification.search([
                                ('user', '=', user),
                                ('model', '=', 'banking.statement.file'),
                                ('records', '=', '[%s]' % entry.id),
                                ])), 1)

                # T3: the second collect creates nothing, no notification
                count = Notification.search_count([('user', '=', user)])
                feedback = self.collect([directory])
                self.assertEqual(len(self.entries(directory)), 1)
                self.assertEqual(feedback.new, [])
                self.assertEqual(
                    Notification.search_count([('user', '=', user)]), count)
                self.assertIn(
                    'No new files', self.run_of(feedback).history)
            # nothing was moved: the file stays in IN_CAMT until imported
            self.assertEqual(
                self.listing(root, directory, 'camt_path'),
                ['.hidden.xml', 'a.xml', 'note.txt'])

    @with_transaction()
    def test_camt_check(self):
        """T4: camt.053 checked, camt.052 ignored, unknown namespace
        error, same file again duplicate; not ready stays new"""
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(root)
            data = camt_data.camt_xml([camt_data.statement(iban)])
            self.put(root, directory, 'a.xml', data)
            self.put(root, directory, 'b.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)], kind='052'))
            self.put(root, directory, 'c.xml', (
                    b'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:'
                    b'pain.001.001.09"/>'))
            self.put(root, directory, 'd.xml', data)
            self.put(root, directory, 'e.xml', b'')
            self.put(root, directory, 'f.xml', data, age=0)
            self.put(root, directory, 'g.xml', b'<Document><Stmt>')
            self.put(root, directory, 'h.xml', b'<Document><Stmt>',
                age=2 * 3600)
            with self.exchange(root):
                directory.camt_min_age = 30
                directory.save()
                from .test_module import commit
                commit()
                feedback = self.collect([directory])
            states = {e.filename: e.state for e in self.entries(directory)}
            self.assertEqual(states, {
                    'a.xml': 'ready',
                    'b.xml': 'ignored',
                    'c.xml': 'error',
                    'd.xml': 'duplicate',
                    'e.xml': 'new',
                    'f.xml': 'new',
                    'g.xml': 'new',
                    'h.xml': 'error',
                    })
            entries = {e.filename: e for e in self.entries(directory)}
            self.assertIn('pain.001', entries['c.xml'].message)
            self.assertEqual(entries['c.xml'].error_step, 'check')
            self.assertIn('not well-formed', entries['h.xml'].message)
            self.assertIn('a.xml', entries['d.xml'].message)
            self.assertIn('camt.052', entries['b.xml'].message)
            self.assertEqual(
                sorted(feedback.error),
                sorted([entries['c.xml'].id, entries['h.xml'].id]))
            self.assertEqual(feedback.duplicate, [entries['d.xml'].id])
            run = self.run_of(feedback)
            self.assertEqual(run.state, 'error')
            # S03.3: result per entry; a, b done, d duplicate, e, f, g not
            # ready, c, h errors
            self.assertEqual(
                run.summary, "8 collected, 2 done, 3 not ready, "
                "1 with warning, 2 with error")
            self.assertEqual((run.count_total, run.count_done), (8, 2))
            # S03.3: the reason of "not ready" also at the entry
            self.assertIn('the file is empty', entries['e.xml'].message)
            self.assertIn(
                'younger than the minimum age', entries['f.xml'].message)
            self.assertIn('younger than one hour', entries['g.xml'].message)
            self.assertIsNone(entries['a.xml'].message)
            self.assertIn('the file is empty', run.history)
            self.assertIn('younger than the minimum age', run.history)
            self.assertIn('younger than one hour', run.history)

    @with_transaction()
    def test_camt_check_changing(self):
        "T2: a file that grows between the two measurements stays new"
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(root)
            path = self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))

            def grow(seconds):
                with open(path, 'ab') as file_:
                    file_.write(b'\n')
            with self.exchange(root), patch.object(files, 'sleep', grow):
                self.collect([directory])
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'new')
            self.assertIsNone(entry.sha256)

    @with_transaction()
    def test_camt_assign(self):
        """T5: unknown IBAN, statements of two companies, bank account
        restriction, duplicate level 2 with a new MsgId, feature switched
        off, feature missing"""
        pool = Pool()
        Directory = pool.get('banking.folder')
        with tempfile.TemporaryDirectory() as root:
            directory, companies = self.camt_setup(root, companies=2)
            (company1, _, _, iban1), (company2, _, _, iban2) = companies
            unknown = camt_data.new_iban()
            first = camt_data.statement(iban1, 'S-1', '1')
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(unknown)]))
            self.put(root, directory, 'b.xml', camt_data.camt_xml(
                    [camt_data.statement(iban1), camt_data.statement(iban2)]))
            self.put(root, directory, 'c.xml', camt_data.camt_xml([first]))
            self.put(root, directory, 'd.xml', camt_data.camt_xml(
                    [camt_data.statement(iban2, sequence=None)]))
            with self.exchange(root):
                self.collect([directory])
                entries = {e.filename: e for e in self.entries(directory)}
                self.assertEqual(
                    {n: e.state for n, e in entries.items()}, {
                        'a.xml': 'error', 'b.xml': 'error',
                        'c.xml': 'ready', 'd.xml': 'error'})
                self.assertIn(unknown, entries['a.xml'].message)
                self.assertEqual(entries['a.xml'].error_step, 'assign')
                # F11: until the assignment the companies of the directory
                self.assertEqual(
                    set(entries['a.xml'].companies), {company1, company2})
                self.assertIsNone(entries['a.xml'].company)
                self.assertIn('several companies', entries['b.xml'].message)
                self.assertIn(
                    'Electronic Sequence Number', entries['d.xml'].message)
                self.assertEqual(list(entries['c.xml'].companies), [company1])

                # duplicate level 2: the same statement with a new MsgId
                self.call('import_', [entries['c.xml']])
                self.put(root, directory, 'e.xml', camt_data.camt_xml(
                        [first], message_id='OTHER'))
                self.collect([directory])
                entry, = self.entries(directory, filename='e.xml')
                self.assertEqual(entry.state, 'duplicate')
                self.assertIn('already imported', entry.message)

                # the feature switched off: another sequence is no duplicate
                Directory.write([directory], {
                        'camt_dup_stmt_id': False, 'camt_dup_to_date': False})
                from .test_module import commit
                commit()
                self.put(root, directory, 'f.xml', camt_data.camt_xml(
                        [camt_data.statement(iban1, 'S-1', '2')]))
                self.put(root, directory, 'g.xml', camt_data.camt_xml(
                        [camt_data.statement(iban1, 'S-9', '1')]))
                self.collect([directory])
                states = {e.filename: e.state for e in self.entries(directory)}
                self.assertEqual(
                    (states['f.xml'], states['g.xml']),
                    ('ready', 'duplicate'))

    @with_transaction()
    def test_camt_bank_account_restriction(self):
        "T5: F-CAMT-11, a statement of an account not in the directory"
        from .test_module import commit, unique
        pool = Pool()
        Directory = pool.get('banking.folder')
        with tempfile.TemporaryDirectory() as root:
            company = self.camt_company("Banking camt restricted")
            _, account1, iban1 = self.statement_journal(company)
            _, _, iban2 = self.statement_journal(company)
            directory, = Directory.create([{
                        'name': unique('Restricted'),
                        'companies': [('add', [company.id])],
                        'bank_accounts': [('add', [account1.id])],
                        'camt_path': unique('R') + '/IN_CAMT',
                        'camt_archive_path': unique('R') + '/archiv',
                        'camt_error_path': unique('R') + '/fehler',
                        'camt_min_age': 0,
                        'pain_export': False,
                        }])
            for name in ['camt_path', 'camt_archive_path', 'camt_error_path']:
                os.makedirs(self.folder(root, directory, name))
            commit()
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban1)]))
            self.put(root, directory, 'b.xml', camt_data.camt_xml(
                    [camt_data.statement(iban2)]))
            with self.exchange(root):
                self.collect([directory])
            states = {e.filename: e for e in self.entries(directory)}
            self.assertEqual(states['a.xml'].state, 'ready')
            self.assertEqual(states['b.xml'].state, 'error')
            self.assertIn('not a bank account', states['b.xml'].message)

    @with_transaction()
    def test_camt_import(self):
        """T6: import of an unchanged file, statements in draft with the
        additional fields, file in the archive, IN_CAMT empty; changed file
        and missing file are errors without statement"""
        pool = Pool()
        Statement = pool.get('account.statement')
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, journal, _, iban),) = self.camt_setup(
                root)
            data = camt_data.camt_xml([
                    camt_data.statement(
                        iban, 'S-1', '42', datetime.date(2026, 11, 30), 2),
                    camt_data.statement(iban, 'S-2', '43', entries=0),
                    ], message_id='M-1')
            self.put(root, directory, 'a.xml', data)
            path_b = self.put(root, directory, 'b.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            path_c = self.put(root, directory, 'c.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            with self.exchange(root):
                self.collect([directory])
                a, b, c = self.entries(directory)
                self.assertEqual(
                    [e.state for e in (a, b, c)], ['ready'] * 3)
                with open(path_b, 'ab') as file_:
                    file_.write(b'\n')
                os.remove(path_c)
                feedback = self.call('import_', [a, b, c])
            a, b, c = self.entries(directory)
            self.assertEqual(a.state, 'imported')
            statement, = a.statements
            self.assertEqual(statement.state, 'draft')
            self.assertEqual(statement.journal, journal)
            self.assertEqual(statement.company, company)
            self.assertEqual(statement.name, 'S-1')
            self.assertEqual(
                (statement.camt_message_id, statement.camt_sequence_number,
                    statement.camt_account_number, statement.camt_to_date),
                ('M-1', '42', iban, datetime.date(2026, 11, 30)))
            self.assertEqual(statement.banking_file, a)
            self.assertEqual(statement.origin_file, data)
            self.assertEqual(len(statement.origins), 2)
            self.assertEqual(a.processing_state, 'open')
            self.assertTrue(a.imported_at and a.moved_at)
            self.assertEqual(
                a.target_path, directory.camt_archive_path + '/a.xml')
            self.assertEqual(
                self.listing(root, directory, 'camt_archive_path'),
                ['a.xml'])
            with open(os.path.join(self.folder(
                            root, directory, 'camt_archive_path'), 'a.xml'),
                    'rb') as file_:
                self.assertEqual(file_.read(), data)
            self.assertEqual(
                self.listing(root, directory, 'camt_path'), ['b.xml'])
            self.assertEqual((b.state, b.error_step), ('error', 'check'))
            self.assertIn('changed after the check', b.message)
            self.assertEqual((c.state, c.error_step), ('error', 'import'))
            self.assertIn('File no longer present', c.message)
            self.assertEqual(Statement.search([
                        ('banking_file', 'in', [b.id, c.id])]), [])
            self.assertEqual(sorted(feedback.error), sorted([b.id, c.id]))
            self.assertIn('a.xml: moved to', self.run_of(feedback).history)

            # copy of a statement does not copy the camt fields
            copy, = Statement.copy([statement])
            self.assertEqual(
                (copy.camt_message_id, copy.camt_account_number,
                    copy.banking_file), (None, None, None))

    @with_transaction()
    def test_camt_proceed(self):
        """F7: Continue takes a new entry up to Imported; a file with two
        statements gives both"""
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(
                root, camt_min_age=60)
            path = self.put(root, directory, 'a.xml', camt_data.camt_xml([
                        camt_data.statement(iban, 'Z-1'),
                        camt_data.statement(iban, 'Z-2', sequence='2'),
                        ]), age=0)
            with self.exchange(root):
                self.collect([directory])
                entry, = self.entries(directory)
                # younger than the minimum age: stays new, reason in the
                # message (S03.3)
                self.assertEqual(entry.state, 'new')
                self.assertIn('younger than the minimum age', entry.message)
                stamp = time.time() - 120
                os.utime(path, (stamp, stamp))
                self.call('proceed', [entry])
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'imported')
            self.assertIsNone(entry.message)
            self.assertEqual(
                sorted(s.name for s in entry.statements), ['Z-1', 'Z-2'])
            self.assertEqual(entry.statement_count, 2)

    @with_transaction()
    def test_camt_zip(self):
        """S11 T10 (F8, D18): a file beginning with "PK" becomes Error
        without being opened, nothing is imported; Archive by hand moves it
        into the error folder"""
        import zipfile
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(
                root, camt_pattern='*.xml *.zip')
            data = camt_data.zip_file({
                    'one.xml': camt_data.camt_xml(
                        [camt_data.statement(iban, 'Z-1')]),
                    })
            self.put(root, directory, 'a.zip', data)
            with self.exchange(root), patch.object(
                    zipfile, 'ZipFile', side_effect=AssertionError(
                        "ZIP opened")):
                self.collect([directory])
                entry, = self.entries(directory)
                self.assertEqual(entry.state, 'error')
                self.assertEqual(
                    entry.message, "ZIP is not supported, please unpack it "
                    "and put the XML files one by one")
                self.assertEqual(entry.error_step, 'check')
                self.assertEqual(list(entry.statements), [])
                self.call('proceed', [entry])
                entry, = self.entries(directory)
                self.assertEqual(entry.state, 'error')
                self.call('archive', [entry])
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'archived')
            self.assertEqual(self.listing(root, directory, 'camt_path'), [])
            self.assertEqual(
                self.listing(root, directory, 'camt_error_path'), ['a.zip'])
            with open(os.path.join(root, entry.target_path), 'rb') as file_:
                self.assertEqual(file_.read(), data)

    @with_transaction()
    def test_camt_reprocess_discard(self):
        """T7: Reprocess after the journal is created -> Ready to Import;
        not from Duplicate; Discard with reason; Reprocess of a discarded
        entry needs a reason"""
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, _, _, iban),) = self.camt_setup(root)
            unknown = camt_data.new_iban()
            data = camt_data.camt_xml([camt_data.statement(unknown)])
            self.put(root, directory, 'a.xml', data)
            self.put(root, directory, 'b.xml', data)
            with self.exchange(root):
                self.collect([directory])
                a, b = self.entries(directory)
                self.assertEqual((a.state, b.state), ('error', 'duplicate'))
                self.statement_journal(company, unknown)
                from .test_module import commit
                commit()
                feedback = self.call('reprocess', [a, b])
                a, b = self.entries(directory)
                self.assertEqual((a.state, b.state), ('ready', 'duplicate'))
                self.assertIn(
                    'skipped, state Duplicate', self.run_of(feedback).history)
                self.assertIsNone(a.message)

                self.call('discard', [a], reason="Doppelt geliefert")
                a, _ = self.entries(directory)
                self.assertEqual(
                    (a.state, a.reason), ('discarded', "Doppelt geliefert"))
                Reprocess = Pool().get(
                    'banking.statement.file.reprocess', type='wizard')
                session_id, _, _ = Reprocess.create()
                wizard = Reprocess(session_id)
                with Transaction().set_context(
                        active_model='banking.statement.file', active_id=a.id,
                        active_ids=[a.id]):
                    self.assertTrue(
                        wizard.default_start(None)['reason_required'])
                    wizard.start.reason = ' '
                    with self.assertRaises(UserError):
                        wizard.transition_apply()
                    wizard.start.reason = "Freigegeben"
                    with self.assertLogs(LOGGER, 'DEBUG'):
                        wizard.transition_apply()
                commit()
                a, _ = self.entries(directory)
                self.assertEqual((a.state, a.reason), ('ready', "Freigegeben"))

    @with_transaction()
    def test_camt_duplicate_file_states(self):
        """S03.2: duplicate level 1 only against imported entries (also
        archived with statements) and earlier entries in work; a file that
        failed and was archived can be delivered again"""
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, _, _, iban),) = self.camt_setup(root)
            unknown = camt_data.new_iban()
            failing = camt_data.camt_xml([camt_data.statement(unknown)])
            good = camt_data.camt_xml([camt_data.statement(iban)])
            self.put(root, directory, 'a.xml', failing)
            self.put(root, directory, 'b.xml', good)
            with self.exchange(root):
                self.collect([directory])
                a, b = self.entries(directory)
                self.assertEqual((a.state, b.state), ('error', 'ready'))
                self.call('import_', [b])
                self.call('archive', self.entries(directory))
                a, b = self.entries(directory)
                self.assertEqual((a.state, b.state), ('archived', 'archived'))
                self.assertEqual(len(b.statements), 1)

                # the journal exists now, the banking software delivers both
                # files again
                self.statement_journal(company, unknown)
                from .test_module import commit
                commit()
                self.put(root, directory, 'a.xml', failing)
                self.put(root, directory, 'b.xml', good)
                self.collect([directory])
                _, _, a2, b2 = self.entries(directory)
                self.assertEqual(a2.state, 'ready')
                self.assertEqual(b2.state, 'duplicate')
                self.assertIn('b.xml', b2.message)

                # a duplicate, a discarded or an ignored entry do not count;
                # an entry in work does
                self.call('discard', [a2], reason="Test")
                self.put(root, directory, 'c.xml', failing)
                self.put(root, directory, 'd.xml', failing)
                self.collect([directory])
                c, d = self.entries(directory)[4:]
                self.assertEqual((c.state, d.state), ('ready', 'duplicate'))
                self.assertIn('c.xml', d.message)

    @with_transaction()
    def test_camt_collect_wizard_end(self):
        """Fetch Statement Files reloads the list only when started from it;
        from the menu nothing is reloaded"""
        Collect = Pool().get('banking.statement.file.collect', type='wizard')
        session_id, _, _ = Collect.create()
        self.assertIsNone(Collect(session_id).end())
        with Transaction().set_context(
                active_model='banking.statement.file', active_ids=[]):
            session_id, _, _ = Collect.create()
            self.assertEqual(Collect(session_id).end(), 'reload')

    @with_transaction()
    def test_camt_fetch_names(self):
        """S03.4 (F13): Fetch Statement Files / Auszugsdateien abrufen in
        menu, actions, wizard, run function and de.po; the old name is gone;
        stored values and ids unchanged; S05.2/S05.1 (F14): menu, actions
        and run function with (IN)"""
        pool = Pool()
        ModelData = pool.get('ir.model.data')
        Menu = pool.get('ir.ui.menu')
        ActionWizard = pool.get('ir.action.wizard')
        Run = pool.get('banking.run')
        Collect = pool.get('banking.statement.file.collect', type='wizard')
        Start = pool.get('banking.statement.file.collect.start')
        name = "Fetch Statement Files"
        menu = Menu(ModelData.get_id(
                'account_banking_folder', 'menu_camt_file_collect'))
        self.assertEqual(menu.name, name + " (IN)")
        for xml_id in [
                'wizard_camt_file_collect', 'wizard_camt_file_collect_menu']:
            action = ActionWizard(ModelData.get_id(
                    'account_banking_folder', xml_id))
            self.assertEqual(action.name, name + " (IN)")
            self.assertEqual(action.wiz_name, 'banking.statement.file.collect')
        self.assertEqual(Start.__string__, "Fetch Statement Files (IN)")
        self.assertEqual(
            [b.string for b in Collect.start.buttons], ["Cancel", "Fetch"])
        self.assertEqual(
            dict(Run.fields_get(['function'])['function']['selection'])[
                'camt_collect'], name + " (IN)")
        path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), 'locale', 'de.po')
        with open(path, encoding='utf-8') as file_:
            po = file_.read()
        for ctx in [
                'model:ir.ui.menu,name:menu_camt_file_collect',
                'model:ir.action,name:wizard_camt_file_collect',
                'model:ir.action,name:wizard_camt_file_collect_menu']:
            self.assertIn(
                'msgctxt "%s"\nmsgid "%s (IN)"\n'
                'msgstr "Auszugsdateien abrufen (IN)"' % (ctx, name), po)
        self.assertIn(
            'msgctxt "selection:banking.run,function:"\nmsgid "%s (IN)"\n'
            'msgstr "Auszugsdateien abrufen (IN)"' % name, po)
        self.assertIn(
            'msgid "Fetch"\nmsgstr "Abrufen"', po)
        self.assertIn('msgstr "Auszugsdateien abrufen (IN)"', po)
        for old in [
                'Collect New Files', 'Neue Dateien erfassen',
                'Neue Auszugsdateien']:
            self.assertNotIn(old, po)

    @with_transaction()
    def test_camt_notify_refused(self):
        """S03.2: a refused run is notified only for a call by hand, not
        for the cron"""
        from .test_module import commit
        pool = Pool()
        Notification = pool.get('res.notification')
        user = Transaction().user
        for trigger, expected in [
                ('cron', 0), ('cron_manual', 0), ('list', 1)]:
            with self.subTest(trigger=trigger):
                count = Notification.search_count([('user', '=', user)])
                feedback = camt_file.Feedback(trigger)
                feedback.refused.append(1)
                feedback.notify()
                commit()
                self.assertEqual(
                    Notification.search_count([('user', '=', user)]),
                    count + expected)

    @with_transaction()
    def test_camt_archive(self):
        """T8: Ignored -> archive folder; Error, Duplicate, Discarded ->
        error folder; Imported only the state; missing file only the
        state with a note; never overwritten"""
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(root)
            data = camt_data.camt_xml([camt_data.statement(iban)])
            self.put(root, directory, 'a.xml', data)
            self.put(root, directory, 'b.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)], kind='052'))
            self.put(root, directory, 'c.xml', data)
            self.put(root, directory, 'd.xml', camt_data.camt_xml(
                    [camt_data.statement(camt_data.new_iban())]))
            path_e = self.put(root, directory, 'e.xml', camt_data.camt_xml(
                    [camt_data.statement(camt_data.new_iban())]))
            # a file of the same name already in the error folder
            with open(os.path.join(self.folder(
                            root, directory, 'camt_error_path'), 'c.xml'),
                    'wb') as file_:
                file_.write(b'older')
            with self.exchange(root):
                self.collect([directory])
                a, b, c, d, e = self.entries(directory)
                self.call('import_', [a])
                os.remove(path_e)
                self.call('archive', self.entries(directory))
            a, b, c, d, e = self.entries(directory)
            self.assertEqual(
                [x.state for x in (a, b, c, d, e)], ['archived'] * 5)
            self.assertEqual(
                self.listing(root, directory, 'camt_archive_path'),
                ['a.xml', 'b.xml'])
            self.assertEqual(
                self.listing(root, directory, 'camt_error_path'),
                ['c.xml', 'c_1.xml', 'd.xml'])
            self.assertEqual(self.listing(root, directory, 'camt_path'), [])
            self.assertEqual(
                c.target_path, directory.camt_error_path + '/c_1.xml')
            self.assertIsNone(e.target_path)
            self.assertIn('only the state', e.message)
            self.assertTrue(all(x.archived_at for x in (a, b, c, d, e)))

    @with_transaction()
    def test_camt_rights(self):
        """F11, 4.6: a user sees and processes only the entries of his
        companies; statement users run the functions, accounting users
        only read; nobody writes, deletes or copies"""
        from .test_module import ADMIN, as_user, create_user, unique
        pool = Pool()
        CamtFile = pool.get('banking.statement.file')
        with tempfile.TemporaryDirectory() as root:
            directory, companies = self.camt_setup(root, companies=2)
            (company1, _, _, iban1), (company2, _, _, _) = companies
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban1)]))
            self.put(root, directory, 'b.xml', camt_data.camt_xml(
                    [camt_data.statement(camt_data.new_iban())]))
            user1 = create_user(unique('statement'), [company1], [STATEMENT])
            user2 = create_user(unique('statement'), [company2], [STATEMENT])
            reader = create_user(
                unique('account'), [company1], ['account.group_account'])
            admin = create_user(unique('admin'), [company1], [ADMIN])
            from .test_module import commit
            commit()
            with self.exchange(root):
                self.collect([directory])
                a, b = self.entries(directory)
                self.assertEqual((a.state, b.state), ('ready', 'error'))
                with as_user(user1):
                    self.assertEqual(
                        set(CamtFile.search(
                                [('directory', '=', directory.id)])),
                        {a, b})
                with as_user(user2):
                    # a belongs to company 1 only, b still to both
                    self.assertEqual(
                        CamtFile.search([('directory', '=', directory.id)]),
                        [b])
                    with self.assertRaises(AccessError):
                        CamtFile.execute('import_', [CamtFile(a.id)])
                with as_user(reader):
                    # S03.2 (variant b, D2): accounting has no access to the
                    # statement files; the link at the statement is removed
                    # from its views
                    with self.assertRaises(AccessError):
                        CamtFile.search([('directory', '=', directory.id)])
                    with self.assertRaises(AccessError):
                        CamtFile.read([a.id], ['filename'])
                    view = pool.get('account.statement').fields_view_get(
                        view_type='form')
                    self.assertIn('name', view['fields'])
                    self.assertNotIn('banking_file', view['fields'])
                    self.assertIn('camt_account_number', view['fields'])
                with as_user(user1):
                    view = CamtFile.fields_view_get(view_type='form')
                    self.assertIn('directory', view['fields'])
                    self.assertIn('runs', view['fields'])
                payment = create_user(
                    unique('payment'), [company1],
                    ['account_payment.group_payment'])
                with as_user(payment):
                    view = Pool().get('banking.run').fields_view_get(
                        view_type='form')
                    self.assertNotIn('camt_files', view['fields'])
                for user in [user1, admin]:
                    with as_user(user):
                        for action in [
                                lambda: CamtFile.write(
                                    [CamtFile(a.id)], {'message': 'x'}),
                                lambda: CamtFile.create([{
                                            'directory': directory.id,
                                            'filename': 'x',
                                            'source_path': 'x'}]),
                                lambda: CamtFile.delete([CamtFile(a.id)]),
                                lambda: CamtFile.copy([CamtFile(a.id)]),
                                ]:
                            with self.subTest(user=user.login):
                                with self.assertRaises(AccessError):
                                    action()
                with Transaction().set_user(0):
                    with self.assertRaises(AccessError):
                        CamtFile.delete([CamtFile(a.id)])
                with as_user(user1):
                    with self.assertLogs(LOGGER, 'DEBUG'):
                        CamtFile.execute('import_', [CamtFile(a.id)])
                commit()
                a, b = self.entries(directory)
                self.assertEqual(a.state, 'imported')

    @with_transaction()
    def test_camt_display_mode(self):
        """T10: with exchange off no function runs, nothing is read, no
        run; buttons invisible"""
        from .test_module import banking_settings, snapshot
        pool = Pool()
        CamtFile = pool.get('banking.statement.file')
        Run = pool.get('banking.run')
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(root)
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            with self.exchange(root):
                self.collect([directory])
            entry, = self.entries(directory)
            before = snapshot(root)
            runs = Run.search_count([])
            for exchange in ['False', None]:
                with banking_settings(roots=root, exchange=exchange):
                    with self.subTest(exchange=exchange):
                        entry = CamtFile(entry.id)
                        self.assertFalse(entry.exchange_enabled)
                        for function in [
                                lambda: CamtFile.collect_new([directory]),
                                lambda: CamtFile.execute('import_', [entry]),
                                lambda: CamtFile.discard([entry]),
                                lambda: CamtFile.reprocess([entry]),
                                ]:
                            with self.assertRaises(UserError):
                                function()
                        buttons = CamtFile._buttons
                        decoder = PYSONDecoder({
                                'state': 'ready', 'exchange_enabled': False})
                        self.assertTrue(decoder.decode(PYSONEncoder().encode(
                                    buttons['import_']['invisible'])))
            self.assertEqual(snapshot(root), before)
            self.assertEqual(Run.search_count([]), runs)

    @unittest.skipIf(
        os.environ.get('DB_NAME') == ':memory:'
        or 'sqlite' in os.environ.get('TRYTOND_DATABASE_URI', 'sqlite'),
        "advisory locks only with PostgreSQL (N-10)")
    @with_transaction()
    def test_camt_lock(self):
        """T9: a second run for the same directory is refused and processes
        nothing (PostgreSQL, database test)"""
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(root)
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            with self.exchange(root):
                with lock.directory_lock(directory.id, 'camt') as locked:
                    self.assertTrue(locked)
                    feedback = self.collect([directory])
                    run = self.run_of(feedback)
                    self.assertEqual(run.state, 'refused')
                    self.assertEqual(self.entries(directory), [])
                    self.assertEqual(feedback.refused, [directory.id])
                    # another direction is not locked
                    with lock.directory_lock(directory.id, 'pain') as other:
                        self.assertTrue(other)
                feedback = self.collect([directory])
                self.assertEqual(self.run_of(feedback).state, 'done')
                self.assertEqual(len(self.entries(directory)), 1)

    @with_transaction()
    def test_camt_restart(self):
        """T-W: abort after the commit of the import before or during the
        archive copy; archive copy done and original still there; abort
        before the commit; the next run completes, no second statement,
        no file lost, step Recovery in the run"""
        pool = Pool()
        Statement = pool.get('account.statement')
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(root)
            data_a = camt_data.camt_xml([camt_data.statement(iban)])
            data_b = camt_data.camt_xml([camt_data.statement(iban)])
            data_c = camt_data.camt_xml([camt_data.statement(iban)])
            self.put(root, directory, 'a.xml', data_a)
            self.put(root, directory, 'b.xml', data_b)
            self.put(root, directory, 'c.xml', data_c)
            archive = self.folder(root, directory, 'camt_archive_path')
            with self.exchange(root):
                self.collect([directory])
                a, b, c = self.entries(directory)

                # a, b: abort during the copy, half temporary copy left
                # behind; c: abort before the commit of the import
                def broken(source, folder, name, key, expected=None):
                    path = os.path.join(folder, files.temp_name(name, key))
                    with open(path, 'wb') as file_:
                        file_.write(b'<half')
                    raise OSError("disk full")
                original = camt_file.Processor._standard_import

                def failing(processor, company, content, file_format):
                    if content == data_c:
                        raise RuntimeError("server stopped")
                    return original(processor, company, content, file_format)
                with patch.object(files, 'move_verified', broken), \
                        patch.object(camt_file.Processor, '_standard_import',
                            failing):
                    self.call('import_', [a, b, c])
                a, b, c = self.entries(directory)
                self.assertEqual((a.state, b.state), ('imported', 'imported'))
                self.assertIsNone(a.moved_at)
                self.assertEqual(len(os.listdir(archive)), 2)
                self.assertEqual(c.state, 'error')
                self.assertEqual(c.statements, ())
                self.assertIn('server stopped', c.message)
                # b: archive copy finished, original still present
                os.remove(os.path.join(archive, files.temp_name(b.filename,
                            b.id)))
                with open(os.path.join(archive, 'b.xml'), 'wb') as file_:
                    file_.write(data_b)

                # next run: recovery of a and b
                feedback = self.call('reprocess', [c])
            a, b, c = self.entries(directory)
            self.assertTrue(a.moved_at and b.moved_at)
            self.assertEqual(sorted(os.listdir(archive)), ['a.xml', 'b.xml'])
            self.assertEqual(
                self.listing(root, directory, 'camt_path'), ['c.xml'])
            run = self.run_of(feedback)
            self.assertEqual(run.count_recovered, 2)
            self.assertIn('[Recovery] a.xml: moved to', run.history)
            self.assertEqual(c.state, 'ready')
            self.assertEqual(
                len(Statement.search([('banking_file', '=', a.id)])), 1)
            with open(os.path.join(archive, 'a.xml'), 'rb') as file_:
                self.assertEqual(file_.read(), data_a)
            # a run of the next import does not import a twice
            with self.exchange(root):
                self.call('import_', [a, c])
            self.assertEqual(
                len(Statement.search([('banking_file', '=', a.id)])), 1)
            self.assertEqual(self.entries(directory)[2].state, 'imported')
