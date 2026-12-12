# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Cron of the statement files (working paper S03.1); mixed into
AccountBankingFolderTestCase together with CamtTestMixin. The cron of a test
has the companies of the test as filter, so it processes only the exchange
directories of the test; folders only in temporary directories, invented
test data only."""
import datetime
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from trytond.modules.account_banking_folder.camt import camt_file
from trytond.modules.account_banking_folder.core import files, lock
from trytond.modules.account_banking_folder.tasks.cron import CAMT_METHOD
from trytond.modules.account_banking_folder.tests import camt_data
from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction
from trytond.transaction import Transaction, without_check_access

LOGGER = 'trytond.modules.account_banking_folder'
STATEMENT = 'account_statement.group_statement'
CRON_LABEL = "Process Statements from the Banking Software (camt)"


class CamtCronTestMixin:
    "Tests of block S03.1 (cron of the statement files)"

    def camt_cron(self, companies):
        "An inactive cron job of the method with the companies; committed"
        from .test_module import commit
        Cron = Pool().get('ir.cron')
        cron, = Cron.create([{
                    'method': CAMT_METHOD,
                    'interval_number': 15,
                    'interval_type': 'minutes',
                    'active': False,
                    'companies': [('add', [c.id for c in companies])],
                    }])
        commit()
        return cron

    def tick(self, cron, manual=False):
        """One tick of the job: automatic like ir.cron.run (context _cron)
        or Run Once from the client; committed"""
        from .test_module import commit
        context = {} if manual else {'_cron': CAMT_METHOD}
        with self.assertLogs(LOGGER, 'DEBUG') as logs, \
                Transaction().set_context(**context):
            cron.run_once()
        commit()
        return logs

    def process_runs(self, directory):
        return self.runs(directory, function='camt_process')

    def notifications(self, user):
        Notification = Pool().get('res.notification')
        return list(Notification.search(
            [('user', '=', user.id if user else Transaction().user)],
            order=[('id', 'ASC')]))

    def subscribe(self, user):
        "The user subscribes to the notifications of the job"
        User = Pool().get('res.user')
        User.write([user], {'notifications': [CAMT_METHOD]})

    @with_transaction()
    def test_camt_cron_record(self):
        """S03.1: the job is installed inactive, without companies, every 15
        minutes; method and notification offered; without exchange
        directory one run without directory (L3)"""
        pool = Pool()
        ModelData = pool.get('ir.model.data')
        Cron = pool.get('ir.cron')
        cron = Cron(ModelData.get_id(
                'account_banking_folder', 'cron_process_camt'))
        self.assertFalse(cron.active)
        self.assertEqual(cron.companies, ())
        self.assertEqual(
            (cron.interval_number, cron.interval_type), (15, 'minutes'))
        self.assertEqual(cron.method, CAMT_METHOD)
        self.assertEqual(
            dict(Cron.fields_get(['method'])['method']['selection'])[
                CAMT_METHOD], CRON_LABEL)
        self.assertIn((CAMT_METHOD, CRON_LABEL), list(Cron.notifications()))
        self.assertIn(CAMT_METHOD, dict(
                pool.get('res.user').get_notifications()))

        CamtFile = pool.get('banking.statement.file')
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            with self.assertLogs(LOGGER, 'DEBUG'):
                feedbacks = CamtFile.process_directories([], trigger='cron')
            from .test_module import commit
            commit()
        self.assertEqual(feedbacks, [])
        run = self.process_runs(None)[-1]
        self.assertEqual(
            (run.direction, run.trigger, run.state, run.summary),
            ('camt', 'cron_manual', 'done',
                "No active exchange folder with statement import."))

    @with_transaction()
    def test_camt_cron_process(self):
        """S03.1: a new file is collected, checked and assigned; imported
        only with Import Automatically; trigger Cron automatic and Cron
        manual"""
        from .test_module import commit
        pool = Pool()
        Directory = pool.get('banking.folder')
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, journal, _, iban),) = self.camt_setup(root)
            cron = self.camt_cron([company])
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            with self.exchange(root):
                self.tick(cron)
                entry, = self.entries(directory)
                self.assertEqual(entry.state, 'ready')
                self.assertEqual(entry.company, company)
                run, = self.process_runs(directory)
                self.assertEqual(
                    (run.direction, run.function, run.trigger, run.state),
                    ('camt', 'camt_process', 'cron', 'done'))
                self.assertIn(CAMT_METHOD, run.trigger_text)
                self.assertEqual(list(run.camt_files), [entry])
                self.assertEqual(
                    run.summary, "1 collected, 1 done, 0 not ready, "
                    "0 with warning, 0 with error")
                self.assertEqual(
                    self.listing(root, directory, 'camt_path'), ['a.xml'])

                # again without Import Automatically: nothing to do
                self.tick(cron)
                self.assertEqual(self.entries(directory)[0].state, 'ready')

                Directory.write([directory], {'camt_auto_import': True})
                commit()
                self.tick(cron, manual=True)
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'imported')
            statement, = entry.statements
            self.assertEqual(statement.journal, journal)
            self.assertEqual(self.listing(root, directory, 'camt_path'), [])
            self.assertEqual(
                self.listing(root, directory, 'camt_archive_path'), ['a.xml'])
            run = self.process_runs(directory)[-1]
            self.assertEqual(
                (run.trigger, run.state), ('cron_manual', 'done'))
            self.assertIn('a.xml: moved to', run.history)

    @with_transaction()
    def test_camt_cron_archive_due(self):
        """S03.1, D8 (6): an imported entry older than the grace period is
        archived (only the state), a younger one stays; problem files are
        never archived automatically"""
        from .test_module import commit
        pool = Pool()
        CamtFile = pool.get('banking.statement.file')
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, _, _, iban),) = self.camt_setup(
                root, camt_auto_import=True, camt_archive_days=2)
            cron = self.camt_cron([company])
            data = camt_data.camt_xml([camt_data.statement(iban)])
            self.put(root, directory, 'a.xml', data)
            self.put(root, directory, 'b.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            self.put(root, directory, 'c.xml', camt_data.camt_xml(
                    [camt_data.statement(camt_data.new_iban())]))
            self.put(root, directory, 'd.xml', data)
            self.put(root, directory, 'e.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)], kind='052'))
            with self.exchange(root):
                self.tick(cron)
                a, b, c, d, e = self.entries(directory)
                self.assertEqual(
                    [x.state for x in (a, b, c, d, e)],
                    ['imported', 'imported', 'error', 'duplicate', 'ignored'])

                # a was imported three days ago, b just now; the problem
                # files are older than the grace period, too
                old = datetime.datetime.now() - datetime.timedelta(days=3)
                CamtFile.write([a], {'imported_at': old})
                CamtFile.write([c, d, e], {'detected_at': old})
                commit()
                self.tick(cron)
            a, b, c, d, e = self.entries(directory)
            self.assertEqual(
                [x.state for x in (a, b, c, d, e)],
                ['archived', 'imported', 'error', 'duplicate', 'ignored'])
            self.assertTrue(a.archived_at)
            self.assertEqual(
                a.target_path, directory.camt_archive_path + '/a.xml')
            self.assertEqual(
                self.listing(root, directory, 'camt_archive_path'),
                ['a.xml', 'b.xml'])
            self.assertEqual(
                self.listing(root, directory, 'camt_path'),
                ['c.xml', 'd.xml', 'e.xml'])
            run = self.process_runs(directory)[-1]
            self.assertIn(
                'a.xml: archived after the grace period of 2 days',
                run.history)

            # grace period 0: archived in the same run as the import
            pool.get('banking.folder').write(
                [directory], {'camt_archive_days': 0})
            self.put(root, directory, 'f.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            commit()
            with self.exchange(root):
                self.tick(cron)
            f = self.entries(directory, filename='f.xml')[0]
            self.assertEqual(f.state, 'archived')
            self.assertEqual(f.statements[0].banking_file, f)

    @with_transaction()
    def test_camt_cron_directories(self):
        """S03.1: one run per directory and tick, also for a job with
        companies and a directory of two of them (D4); an error in one
        directory does not stop the other (N-03)"""
        from .test_module import commit, unique
        pool = Pool()
        CamtFile = pool.get('banking.statement.file')
        with tempfile.TemporaryDirectory() as root:
            shared, ((company1, _, _, iban1), (company2, _, _, _)) = (
                self.camt_setup(root, companies=2))
            company3 = self.camt_company("Banking camt 3")
            _, _, iban2 = self.statement_journal(company3)
            single = self.create_directory(
                [company3], unique('Camt'), camt_min_age=0)
            for name in ['camt_path', 'camt_archive_path', 'camt_error_path']:
                os.makedirs(self.folder(root, single, name))
            commit()
            self.assertEqual(
                set(CamtFile.cron_directories([company2.id, company3.id])),
                {shared, single})
            self.assertEqual(
                CamtFile.cron_directories([company1.id]), [shared])
            self.assertTrue({shared, single}.issubset(
                    set(CamtFile.cron_directories())))
            cron = self.camt_cron([company1, company2, company3])
            self.put(root, shared, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban1)]))
            self.put(root, single, 'b.xml', camt_data.camt_xml(
                    [camt_data.statement(iban2)]))
            with self.exchange(root):
                self.tick(cron)
                self.assertEqual(len(self.process_runs(shared)), 1)
                self.assertEqual(len(self.process_runs(single)), 1)
                self.assertEqual(self.entries(shared)[0].state, 'ready')
                self.assertEqual(self.entries(single)[0].state, 'ready')

                # folder of the shared directory missing: error run, the
                # other directory goes on
                os.rename(
                    self.folder(root, shared, 'camt_path'),
                    os.path.join(root, 'moved'))
                self.put(root, single, 'c.xml', camt_data.camt_xml(
                    [camt_data.statement(iban2)]))
                self.tick(cron)
                self.assertEqual(
                    self.process_runs(shared)[-1].state, 'error')
                self.assertEqual(
                    [e.state for e in self.entries(single)],
                    ['ready', 'ready'])
                os.rename(
                    os.path.join(root, 'moved'),
                    self.folder(root, shared, 'camt_path'))

                # unexpected error in the first directory: run aborted, the
                # other directory goes on
                original = camt_file.Processor.process

                def process(processor, ids=None):
                    if processor.directory == shared:
                        raise RuntimeError("broken")
                    return original(processor, ids)
                self.put(root, single, 'd.xml', camt_data.camt_xml(
                    [camt_data.statement(iban2)]))
                with patch.object(camt_file.Processor, 'process', process):
                    self.tick(cron)
                run = self.process_runs(shared)[-1]
                self.assertEqual(run.state, 'aborted')
                self.assertIn('broken', run.history)
                self.assertEqual(len(self.entries(single)), 3)
                self.assertEqual(
                    self.process_runs(single)[-1].state, 'done')
            self.assertEqual(len(self.process_runs(shared)), 3)
            self.assertEqual(len(self.process_runs(single)), 3)

    @with_transaction()
    def test_camt_cron_notify(self):
        """S03.1 (F5, F-CAMT-18): the subscribers of the job of a company
        of the directory get a notification with the entries on new files,
        duplicates and errors, otherwise none; Run Once notifies the user"""
        from .test_module import commit, create_user, unique
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, _, _, iban),) = self.camt_setup(root)
            other = self.camt_company("Banking other")
            subscriber = create_user(unique('sub'), [company], [STATEMENT])
            foreign = create_user(unique('sub'), [other], [STATEMENT])
            silent = create_user(unique('silent'), [company], [STATEMENT])
            self.subscribe(subscriber)
            self.subscribe(foreign)
            commit()
            cron = self.camt_cron([company])
            data = camt_data.camt_xml([camt_data.statement(iban)])
            self.put(root, directory, 'a.xml', data)
            with self.exchange(root):
                self.tick(cron)
                entry, = self.entries(directory)
                notification, = self.notifications(subscriber)
                self.assertEqual(notification.label, CRON_LABEL)
                # S05.3 (F16): only counts other than 0; Ready to Import
                # without Import Automatically needs the user (warning)
                self.assertEqual(
                    notification.description,
                    "%s: new: 1, to import: 1" % directory.name)
                self.assertEqual(notification.icon, 'tryton-warning')
                self.assertEqual(notification.model, 'banking.statement.file')
                self.assertEqual(json.loads(notification.records), [entry.id])
                self.assertEqual(self.notifications(foreign), [])
                self.assertEqual(self.notifications(silent), [])

                # nothing new: no notification
                own = len(self.notifications(None))
                self.tick(cron)
                self.assertEqual(len(self.notifications(subscriber)), 1)

                # duplicate and error
                self.put(root, directory, 'b.xml', data)
                self.put(root, directory, 'c.xml', camt_data.camt_xml(
                        [camt_data.statement(camt_data.new_iban())]))
                self.tick(cron)
                _, b, c = self.entries(directory)
                self.assertEqual((b.state, c.state), ('duplicate', 'error'))
                notification = self.notifications(subscriber)[-1]
                self.assertEqual(notification.icon, 'tryton-warning')
                self.assertIn(
                    "new: 2, duplicates: 1, errors: 1",
                    notification.description)
                self.assertEqual(
                    json.loads(notification.records), [c.id, b.id])
                # the scheduler notifies nobody else
                self.assertEqual(len(self.notifications(None)), own)

                # Run Once: the user who started it, not the subscribers
                self.put(root, directory, 'd.xml', camt_data.camt_xml(
                        [camt_data.statement(iban)]))
                self.tick(cron, manual=True)
                self.assertEqual(len(self.notifications(subscriber)), 2)
                notification = self.notifications(None)[-1]
                self.assertEqual(notification.model, 'banking.statement.file')
                self.assertEqual(
                    json.loads(notification.records),
                    [self.entries(directory)[-1].id])

    @with_transaction()
    def test_camt_cron_display_mode(self):
        """S03.1, D10: with exchange off or without root the job ends at once
        without run, notification and ir.error; one line in the log"""
        from .test_module import (
            banking_settings, create_user, snapshot, unique)
        pool = Pool()
        Run = pool.get('banking.run')
        Error = pool.get('ir.error')
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, _, _, iban),) = self.camt_setup(root)
            subscriber = create_user(unique('sub'), [company], [STATEMENT])
            self.subscribe(subscriber)
            cron = self.camt_cron([company])
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            before = snapshot(root)
            runs, errors = Run.search_count([]), Error.search_count([])
            for exchange, roots in [('False', root), ('True', None)]:
                with self.subTest(exchange=exchange, roots=roots), \
                        banking_settings(roots=roots, exchange=exchange):
                    for manual in [False, True]:
                        logs = self.tick(cron, manual=manual)
                        self.assertEqual(len(logs.records), 1)
                        self.assertEqual(logs.records[0].levelname, 'INFO')
                        self.assertIn(
                            'display mode, nothing processed', logs.output[0])
            self.assertEqual(snapshot(root), before)
            self.assertEqual(Run.search_count([]), runs)
            self.assertEqual(Error.search_count([]), errors)
            self.assertEqual(self.entries(directory), [])
            self.assertEqual(self.notifications(subscriber), [])

    @unittest.skipIf(
        os.environ.get('DB_NAME') == ':memory:'
        or 'sqlite' in os.environ.get('TRYTOND_DATABASE_URI', 'sqlite'),
        "advisory locks only with PostgreSQL (N-10)")
    @with_transaction()
    def test_camt_cron_lock(self):
        """S03.1, S03.2 (5): lock held -> run Refused, nothing processed, no
        notification (PostgreSQL, database test)"""
        from .test_module import create_user, unique
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, _, _, iban),) = self.camt_setup(root)
            subscriber = create_user(unique('sub'), [company], [STATEMENT])
            self.subscribe(subscriber)
            cron = self.camt_cron([company])
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            own = len(self.notifications(None))
            with self.exchange(root):
                with lock.directory_lock(directory.id, 'camt') as locked:
                    self.assertTrue(locked)
                    for manual in [False, True]:
                        self.tick(cron, manual=manual)
                        run = self.process_runs(directory)[-1]
                        self.assertEqual(run.state, 'refused')
                    self.assertEqual(self.entries(directory), [])
                self.assertEqual(self.notifications(subscriber), [])
                self.assertEqual(len(self.notifications(None)), own)
                self.tick(cron)
            self.assertEqual(self.process_runs(directory)[-1].state, 'done')
            self.assertEqual(len(self.entries(directory)), 1)

    @with_transaction()
    def test_camt_cron_restart(self):
        """S03.1, N-11: a pending move of an aborted import is completed by
        the cron; an old run left Running becomes Aborted"""
        from .test_module import commit
        pool = Pool()
        Run = pool.get('banking.run')
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, _, _, iban),) = self.camt_setup(
                root, camt_auto_import=True)
            cron = self.camt_cron([company])
            data = camt_data.camt_xml([camt_data.statement(iban)])
            self.put(root, directory, 'a.xml', data)
            archive = self.folder(root, directory, 'camt_archive_path')

            def broken(source, folder, name, key, expected=None):
                path = os.path.join(folder, files.temp_name(name, key))
                with open(path, 'wb') as file_:
                    file_.write(b'<half')
                raise OSError("disk full")
            with self.exchange(root):
                with patch.object(files, 'move_verified', broken):
                    self.tick(cron)
                entry, = self.entries(directory)
                self.assertEqual(entry.state, 'imported')
                self.assertIsNone(entry.moved_at)
                self.assertEqual(
                    self.listing(root, directory, 'camt_path'), ['a.xml'])

                # a run left running by a server abort
                with without_check_access():
                    stale, = Run.create([{
                                'direction': 'camt',
                                'function': 'camt_process',
                                'trigger': 'cron',
                                'directory': directory.id,
                                'start': (datetime.datetime.now()
                                    - datetime.timedelta(hours=1)),
                                'state': 'running',
                                }])
                commit()
                self.tick(cron)
            entry, = self.entries(directory)
            self.assertTrue(entry.moved_at)
            self.assertEqual(os.listdir(archive), ['a.xml'])
            with open(os.path.join(archive, 'a.xml'), 'rb') as file_:
                self.assertEqual(file_.read(), data)
            self.assertEqual(self.listing(root, directory, 'camt_path'), [])
            self.assertEqual(Run(stale.id).state, 'aborted')
            run = self.process_runs(directory)[-1]
            self.assertEqual(run.count_recovered, 2)
            self.assertIn('[Recovery] a.xml: moved to', run.history)
            self.assertEqual(len(entry.statements), 1)
