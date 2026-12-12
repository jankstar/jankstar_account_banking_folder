# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Cron of the payment files and Run Banking Exchange (working paper S05.1);
mixed into AccountBankingFolderTestCase together with PainTestMixin. The cron
of a test has the companies of the test as filter, so it processes only the
exchange directories of the test; folders only in temporary directories,
invented test data only."""
import datetime
import os
import tempfile
import unittest

from trytond.exceptions import UserError
from trytond.modules.account_banking_folder.core import lock
from trytond.modules.account_banking_folder.pain import pain_file
from trytond.modules.account_banking_folder.tasks import exchange
from trytond.modules.account_banking_folder.tasks.cron import PAIN_METHOD
from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction
from trytond.transaction import Transaction

LOGGER = 'trytond.modules.account_banking_folder'
PAYMENT = 'account_payment.group_payment'
STATEMENT = 'account_statement.group_statement'
ADMIN = 'account.group_account_admin'
CRON_LABEL = "Process Payments for the Banking Software (pain)"
#: S05.3 (F16): hints of the notifications
EXPORTED = (
    "exported: 1 – please authorize and send them in the banking software")
IMPORTED = "imported: 1 – please check and post the statements"


class PainCronTestMixin:
    "Tests of block S05.1 (cron of the payment files, Run Banking Exchange)"

    def pain_cron(self, companies):
        "An inactive cron job of the method with the companies; committed"
        from .test_module import commit
        Cron = Pool().get('ir.cron')
        cron, = Cron.create([{
                    'method': PAIN_METHOD,
                    'interval_number': 15,
                    'interval_type': 'minutes',
                    'active': False,
                    'companies': [('add', [c.id for c in companies])],
                    }])
        commit()
        return cron

    def pain_tick(self, cron, manual=False):
        """One tick: automatic like ir.cron.run (context _cron) or Run Once
        from the client; committed"""
        from .test_module import commit
        context = {} if manual else {'_cron': PAIN_METHOD}
        with self.assertLogs(LOGGER, 'DEBUG') as logs, \
                Transaction().set_context(**context):
            cron.run_once()
        commit()
        return logs

    def pain_runs(self, directory):
        return self.runs(directory, function='pain_process')

    def set_entry(self, entry, values):
        "Change of the system (e.g. a date in the past); committed"
        from .test_module import commit
        PainFile = Pool().get('banking.payment.file')
        with Transaction().set_context(_check_access=False):
            PainFile.write([PainFile(entry.id)], values)
        commit()

    @with_transaction()
    def test_pain_cron_record(self):
        """S05.1: the job is installed inactive, without companies, every
        15 minutes; method and notification offered; without exchange
        directory one run without directory"""
        from .test_module import commit
        pool = Pool()
        ModelData = pool.get('ir.model.data')
        Cron = pool.get('ir.cron')
        PainFile = pool.get('banking.payment.file')
        cron = Cron(ModelData.get_id(
                'account_banking_folder', 'cron_process_pain'))
        self.assertFalse(cron.active)
        self.assertEqual(cron.companies, ())
        self.assertEqual(
            (cron.interval_number, cron.interval_type), (15, 'minutes'))
        self.assertEqual(cron.method, PAIN_METHOD)
        self.assertEqual(
            dict(Cron.fields_get(['method'])['method']['selection'])[
                PAIN_METHOD], CRON_LABEL)
        self.assertIn((PAIN_METHOD, CRON_LABEL), list(Cron.notifications()))
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            with self.assertLogs(LOGGER, 'DEBUG'):
                feedbacks = PainFile.process_directories([], trigger='cron')
            commit()
        self.assertEqual(feedbacks, [])
        run = self.pain_runs(None)[-1]
        self.assertEqual(
            (run.direction, run.trigger, run.state, run.summary),
            ('pain', 'cron_manual', 'done',
                "No active exchange folder with payment export."))

    @with_transaction()
    def test_pain_cron_process(self):
        """S05.1: once per tick also for a job with several companies;
        prepare and check; export only with Export Automatically"""
        from .test_module import commit
        Directory = Pool().get('banking.folder')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            directory = env['directory']
            other, = self.run_companies(1)
            cron = self.pain_cron([env['company'], other])
            self.payable_group(env)
            with self.exchange(root):
                self.pain_tick(cron)
                entry, = self.pain_entries(directory)
                self.assertEqual(entry.state, 'ready')
                run, = self.pain_runs(directory)
                self.assertEqual(
                    (run.direction, run.function, run.trigger, run.state),
                    ('pain', 'pain_process', 'cron', 'done'))
                self.assertIn(PAIN_METHOD, run.trigger_text)
                self.assertEqual(list(run.pain_files), [entry])
                self.assertEqual(self.out_pain(root, env), [])

                # again without Export Automatically: nothing exported
                self.pain_tick(cron, manual=True)
                self.assertEqual(len(self.pain_runs(directory)), 2)
                self.assertEqual(self.pain_runs(directory)[-1].trigger,
                    'cron_manual')
                self.assertEqual(
                    self.pain_entries(directory)[0].state, 'ready')
                self.assertEqual(self.out_pain(root, env), [])

                Directory.write([directory], {'pain_auto_export': True})
                commit()
                self.pain_tick(cron)
                entry, = self.pain_entries(directory)
                self.assertEqual(entry.state, 'submitted')
                self.assertEqual(self.out_pain(root, env), [entry.filename])
                self.assertEqual(self.staging(root, env), [])
                self.assertEqual(len(self.pain_runs(directory)), 3)

    @with_transaction()
    def test_pain_cron_pickup_archive(self):
        """S05.1, D9 (8): pickup recognized when the banking software
        deleted the file; warning once after the days; archive after the
        grace period (only Picked up); the file in OUT_PAIN is never touched"""
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(
                root, pain_auto_export=True, pain_software_deletes=True,
                pain_pickup_days=1, pain_archive_days=2)
            directory = env['directory']
            cron = self.pain_cron([env['company']])
            self.payable_group(env)
            self.payable_group(env)
            out = self.folder(root, directory, 'pain_path')
            with self.exchange(root):
                self.pain_tick(cron)
                a, b = self.pain_entries(directory)
                self.assertEqual(
                    (a.state, b.state), ('submitted', 'submitted'))

                # a picked up; b still there, but not yet after the days
                os.remove(os.path.join(out, a.filename))
                self.pain_tick(cron)
                a, b = self.pain_entries(directory)
                self.assertEqual(a.state, 'collected')
                self.assertEqual((b.state, b.not_collected),
                    ('submitted', False))
                run = self.pain_runs(directory)[-1]
                self.assertNotIn('still in the payment folder', run.history)

                # b after the days: warning once
                past = datetime.datetime.now() - datetime.timedelta(days=3)
                self.set_entry(b, {'exported_at': past})
                self.pain_tick(cron)
                b = type(b)(b.id)
                self.assertTrue(b.not_collected)
                run = self.pain_runs(directory)[-1]
                self.assertEqual(run.count_warning, 1)
                self.pain_tick(cron)
                run = self.pain_runs(directory)[-1]
                self.assertEqual(run.count_warning, 0)

                # archive after the grace period, only Picked up
                self.assertEqual(type(a)(a.id).state, 'collected')
                self.set_entry(a, {'collected_at': past})
                self.pain_tick(cron)
                a, b = self.pain_entries(directory)
                self.assertEqual((a.state, b.state), ('archived', 'submitted'))
                self.assertIn('archived after the grace period of 2 days',
                    self.pain_runs(directory)[-1].history)
            self.assertEqual(os.listdir(out), [b.filename])

        # without Banking Software Deletes: no pickup check by the cron
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root, pain_auto_export=True)
            cron = self.pain_cron([env['company']])
            self.payable_group(env)
            with self.exchange(root):
                self.pain_tick(cron)
                entry, = self.pain_entries(env['directory'])
                os.remove(os.path.join(
                        self.folder(root, env['directory'], 'pain_path'),
                        entry.filename))
                self.pain_tick(cron)
                self.assertEqual(
                    self.pain_entries(env['directory'])[0].state,
                    'submitted')

    @with_transaction()
    def test_pain_cron_display_mode(self):
        """D10: display mode ends at once without run, one line in the
        log; the standard unchanged"""
        PainFile = Pool().get('banking.payment.file')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            cron = self.pain_cron([env['company']])
            self.payable_group(env)
            from .test_module import banking_settings
            with banking_settings(roots=root, exchange='False'):
                with self.assertLogs(LOGGER, 'INFO') as logs:
                    self.assertEqual(
                        PainFile.cron_process_pain([env['company'].id]), [])
                self.assertIn('display mode', logs.output[0])
                self.pain_tick(cron)
            self.assertEqual(self.pain_runs(env['directory']), [])
            self.assertEqual(self.pain_entries(env['directory']), [])

    @with_transaction()
    def test_pain_cron_notify(self):
        """D10: the subscribers are notified only on new entries, errors,
        duplicates or not picked up; a refused run of the cron is not
        notified"""
        from .test_module import commit, create_user, unique
        pool = Pool()
        User = pool.get('res.user')
        Notification = pool.get('res.notification')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            cron = self.pain_cron([env['company']])
            user = create_user(unique('painsub'), [env['company']], [PAYMENT])
            User.write([user], {'notifications': [PAIN_METHOD]})
            commit()
            self.payable_group(env)

            def count():
                return Notification.search_count([('user', '=', user.id)])
            with self.exchange(root):
                self.pain_tick(cron)
                notifications = Notification.search(
                    [('user', '=', user.id)])
                self.assertEqual(len(notifications), 1)
                self.assertEqual(notifications[0].label, CRON_LABEL)
                self.assertIn('new: 1', notifications[0].description)
                self.assertEqual(
                    notifications[0].model, 'banking.payment.file')
                # nothing new: no notification
                self.pain_tick(cron)
                self.assertEqual(count(), 1)
                # Run Once: the clicking user, not the subscribers
                self.payable_group(env)
                self.pain_tick(cron, manual=True)
                self.assertEqual(count(), 1)

        # a refused run of the cron is not notified, by hand it is
        user_id = Transaction().user
        for trigger, expected in [
                ('cron', 0), ('cron_manual', 0), ('list', 1)]:
            with self.subTest(trigger=trigger):
                before = Notification.search_count([('user', '=', user_id)])
                feedback = pain_file.Feedback(trigger)
                feedback.refused.append(1)
                feedback.notify()
                commit()
                self.assertEqual(
                    Notification.search_count([('user', '=', user_id)]),
                    before + expected)

    @with_transaction()
    def test_exchange_run(self):
        """F8: Run Banking Exchange does what both cron jobs do, one run per
        direction and directory; each direction only with the rights"""
        from .test_module import as_user, commit, create_user, unique
        pool = Pool()
        Wizard = pool.get('banking.exchange.run', type='wizard')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root, camt_import=True)
            directory = env['directory']
            for name in ['camt_path', 'camt_archive_path', 'camt_error_path']:
                os.makedirs(self.folder(root, directory, name))
            self.payable_group(env)
            users = {
                key: create_user(unique('ex' + key), [env['company']],
                    groups)
                for key, groups in [
                    ('payment', [PAYMENT]), ('statement', [STATEMENT]),
                    ('admin', [ADMIN]),
                    ('account', ['account.group_account'])]}
            commit()
            expected = {
                'payment': ['pain'], 'statement': ['camt'],
                'admin': ['camt', 'pain'], 'account': []}
            for key, user in users.items():
                with self.subTest(user=key), as_user(user):
                    self.assertEqual(
                        exchange.allowed_directions(), expected[key])

            def start():
                """open the wizard like the client (RPC create, execute
                'start'); a session of the current user (sessions are per
                user)"""
                session_id, _, _ = Wizard.create()
                result = Wizard.execute(session_id, {}, 'start')
                return session_id, result['view']['defaults']

            def run(session_id):
                "button Run like the client (RPC execute 'run', delete)"
                result = Wizard.execute(session_id, {'start': {}}, 'run')
                Wizard.delete(session_id)
                return result
            with self.exchange(root):
                # without rights: refused before any run
                with as_user(users['account']):
                    with self.assertRaises(UserError):
                        start()
                # payment: only pain
                with as_user(users['payment']):
                    session_id, defaults = start()
                    self.assertIn('Payment files', defaults['directions'])
                    self.assertNotIn(
                        'Statement files', defaults['directions'])
                    with self.assertLogs(LOGGER, 'DEBUG'):
                        self.assertEqual(run(session_id), {})
                commit()
                self.assertEqual(
                    [r.function for r in self.runs(directory)],
                    ['pain_process'])
                entry, = self.pain_entries(directory)
                self.assertEqual(
                    (entry.state, self.runs(directory)[0].trigger),
                    ('ready', 'list'))
                # admin: both directions, one run each; export only with
                # Export Automatically
                with as_user(users['admin']):
                    session_id, defaults = start()
                    self.assertIn('Statement files', defaults['directions'])
                    with self.assertLogs(LOGGER, 'DEBUG'):
                        run(session_id)
                commit()
                self.assertEqual(
                    [r.function for r in self.runs(directory)],
                    ['pain_process', 'camt_process', 'pain_process'])
                self.assertEqual(
                    {r.state for r in self.runs(directory)}, {'done'})
                self.assertEqual(
                    self.pain_entries(directory)[0].state, 'ready')
                self.assertEqual(self.out_pain(root, env), [])
            # display mode: refused before any run
            from .test_module import banking_settings
            with banking_settings(roots=root, exchange='False'):
                with as_user(users['admin']):
                    with self.assertRaises(UserError):
                        start()

    @unittest.skipUnless(
        os.environ.get('TRYTOND_DATABASE_URI', '').startswith('postgresql'),
        "advisory locks need PostgreSQL")
    @with_transaction()
    def test_exchange_run_lock(self):
        """F8: a run of a direction whose lock is held is refused and the
        user is notified; the other direction runs"""
        from .test_module import commit
        Notification = Pool().get('res.notification')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root, camt_import=True)
            directory = env['directory']
            for name in ['camt_path', 'camt_archive_path', 'camt_error_path']:
                os.makedirs(self.folder(root, directory, name))
            self.payable_group(env)
            user = Transaction().user
            before = Notification.search_count([('user', '=', user)])
            with self.exchange(root):
                with lock.directory_lock(directory.id, 'pain') as locked:
                    self.assertTrue(locked)
                    with self.assertLogs(LOGGER, 'DEBUG'):
                        result = exchange.ExchangeRun.run_exchange(
                            ['camt', 'pain'], [env['company'].id])
                    commit()
            self.assertEqual(result['pain'][0].refused, [directory.id])
            self.assertEqual(
                {r.function: r.state for r in self.runs(directory)},
                {'camt_process': 'done', 'pain_process': 'refused'})
            self.assertEqual(self.pain_entries(directory), [])
            self.assertEqual(
                Notification.search_count([('user', '=', user)]),
                before + 1)

    @with_transaction()
    def test_notify_events(self):
        """S05.3 (F16): notified when a file is fetched or exported, when
        the user must act (Ready to Export / Ready to Import without the
        automatic) and on problems; once per event; only counts other than
        0; info icon for fetched and exported, warning when the user must
        act"""
        import json

        from .test_module import commit, create_user, unique
        pool = Pool()
        User = pool.get('res.user')
        Notification = pool.get('res.notification')
        Directory = pool.get('banking.folder')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            directory = env['directory']
            cron = self.pain_cron([env['company']])
            user = create_user(unique('painev'), [env['company']], [PAYMENT])
            User.write([user], {'notifications': [PAIN_METHOD]})
            commit()

            def notifications():
                return list(Notification.search(
                    [('user', '=', user.id)], order=[('id', 'ASC')]))
            self.payable_group(env)
            with self.exchange(root):
                # prepared, Ready to Export without Export Automatically
                self.pain_tick(cron)
                entry, = self.pain_entries(directory)
                notification, = notifications()
                self.assertEqual(
                    notification.description,
                    "%s: new: 1, to export: 1" % directory.name)
                self.assertEqual(notification.icon, 'tryton-warning')
                self.assertEqual(json.loads(notification.records), [entry.id])
                # still Ready to Export: not again
                self.pain_tick(cron)
                self.assertEqual(len(notifications()), 1)

                # exported by the cron: info with the hint to the banking
                # software
                Directory.write([directory], {'pain_auto_export': True})
                commit()
                self.pain_tick(cron)
                notification = notifications()[-1]
                self.assertEqual(
                    notification.description,
                    "%s: " % directory.name + EXPORTED)
                self.assertEqual(notification.icon, 'tryton-info')
                self.assertEqual(json.loads(notification.records), [entry.id])
                self.pain_tick(cron)
                self.assertEqual(len(notifications()), 2)

                # a new message with Export Automatically: new and exported
                # in the same tick, no action needed
                self.payable_group(env)
                self.pain_tick(cron)
                notification = notifications()[-1]
                self.assertEqual(
                    notification.description,
                    "%s: new: 1, " % directory.name + EXPORTED)
                self.assertEqual(notification.icon, 'tryton-info')

                # by hand: the user who started it
                Directory.write([directory], {'pain_auto_export': False})
                commit()
                self.payable_group(env)
                self.pain_collect([directory])
                ready = self.pain_entries(directory, state='ready')
                own = list(Notification.search(
                    [('user', '=', Transaction().user)],
                    order=[('id', 'ASC')]))
                self.assertEqual(
                    own[-1].description, "new: 1, to export: 1")
                self.pain_call('submit', ready)
                own = list(Notification.search(
                    [('user', '=', Transaction().user)],
                    order=[('id', 'ASC')]))
                self.assertEqual(
                    own[-1].description,
                    EXPORTED)
                self.assertEqual(own[-1].icon, 'tryton-info')

    @with_transaction()
    def test_notify_parts(self):
        """S05.3 (F16): only counts other than 0, in a fixed order; "; "
        after the hint; links in the order errors, action needed, new,
        imported or exported"""
        from trytond.modules.account_banking_folder.camt import camt_file
        feedback = pain_file.Feedback('list')
        feedback.new = [1, 1]
        feedback.done = [2]
        feedback.action = [3, 7]
        feedback.not_collected = [4]
        feedback.duplicate = [5]
        feedback.error = [6]
        self.assertEqual(
            [(m.split('.')[-1], c) for m, c in feedback._parts(1, 0) if c],
            [('msg_notify_new', 1), ('msg_notify_exported', 1),
                ('msg_notify_to_export', 2), ('msg_notify_not_collected', 1),
                ('msg_notify_duplicate', 1), ('msg_notify_error', 1)])
        self.assertEqual(feedback._ids(), [6, 5, 4, 3, 7, 1, 2])
        self.assertEqual(
            feedback.parts_text(feedback._parts(1, 0)),
            "new: 1, " + EXPORTED + "; to export: 2, not picked up: 1, "
            "duplicates: 1, errors: 1")
        feedback = pain_file.Feedback('list')
        feedback.done = [1]
        feedback.action = [2, 3]
        self.assertEqual(
            feedback.parts_text(feedback._parts(0, 0)),
            EXPORTED + "; to export: 2")
        feedback = camt_file.Feedback('list')
        feedback.new = [1]
        feedback.done = [1]
        feedback.action = [2]
        self.assertEqual(
            feedback.parts_text(feedback._parts(0, 1)),
            "new: 1, " + IMPORTED + "; to import: 1, refused: 1")
        self.assertEqual(feedback._ids(), [2, 1])
        # warning when the user must act, info for new and imported only
        self.assertTrue(feedback._warning(0, []))
        feedback.action = []
        self.assertFalse(feedback._warning(0, []))
        self.assertTrue(feedback._warning(0, [1]))

    @with_transaction()
    def test_notify_camt_auto_import(self):
        """S05.3 (F16): camt with Import Automatically: fetched and
        imported with the hint to check and post (info), once; without: to
        import (warning); Import by hand: the user who started it"""
        import json

        from . import camt_data
        from .test_camt_cron import CAMT_METHOD
        from .test_module import commit, create_user, unique
        pool = Pool()
        User = pool.get('res.user')
        Notification = pool.get('res.notification')
        Directory = pool.get('banking.folder')
        with tempfile.TemporaryDirectory() as root:
            directory, ((company, _, _, iban),) = self.camt_setup(
                root, camt_auto_import=True)
            cron = self.camt_cron([company])
            user = create_user(unique('camtev'), [company], [STATEMENT])
            User.write([user], {'notifications': [CAMT_METHOD]})
            commit()
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            hint = IMPORTED

            def notifications(user_id):
                return list(Notification.search(
                    [('user', '=', user_id)], order=[('id', 'ASC')]))
            with self.exchange(root):
                self.tick(cron)
                entry, = self.entries(directory)
                self.assertEqual(entry.state, 'imported')
                notification, = notifications(user.id)
                self.assertEqual(
                    notification.description,
                    "%s: new: 1, %s" % (directory.name, hint))
                self.assertEqual(notification.icon, 'tryton-info')
                self.assertEqual(
                    json.loads(notification.records), [entry.id])
                # nothing new: no notification
                self.tick(cron)
                self.assertEqual(len(notifications(user.id)), 1)

                # without Import Automatically: to import (warning)
                Directory.write([directory], {'camt_auto_import': False})
                commit()
                self.put(root, directory, 'b.xml', camt_data.camt_xml(
                        [camt_data.statement(iban)]))
                self.tick(cron)
                _, ready = self.entries(directory)
                self.assertEqual(ready.state, 'ready')
                notification = notifications(user.id)[-1]
                self.assertEqual(
                    notification.description,
                    "%s: new: 1, to import: 1" % directory.name)
                self.assertEqual(notification.icon, 'tryton-warning')
                self.tick(cron)
                self.assertEqual(len(notifications(user.id)), 2)

                # Import by hand: the user who started it, not the
                # subscribers
                own = len(notifications(Transaction().user))
                self.call('import_', [ready])
                self.assertEqual(
                    self.entries(directory)[-1].state, 'imported')
                mine = notifications(Transaction().user)
                self.assertEqual(len(mine), own + 1)
                self.assertEqual(mine[-1].description, hint)
                self.assertEqual(mine[-1].icon, 'tryton-info')
                self.assertEqual(len(notifications(user.id)), 2)

    @with_transaction()
    def test_run_language(self):
        """S05.4: a run of the scheduler writes its texts in the language
        of the company of the directory (party language), otherwise in the
        default language; by hand in the language of the user"""
        from trytond.modules.account_banking_folder import \
            __file__ as module_file
        from trytond.modules.account_banking_folder.core import process

        from . import camt_data
        from .test_module import commit
        pool = Pool()
        Lang = pool.get('ir.lang')
        Translation = pool.get('ir.translation')
        Party = pool.get('party.party')
        de, = Lang.search([('code', '=', 'de')])
        translatable = de.translatable
        Lang.write([de], {'translatable': True})
        Translation.translation_import(
            'de', 'account_banking_folder', os.path.join(
                os.path.dirname(module_file), 'locale', 'de.po'))
        commit()
        try:
            with tempfile.TemporaryDirectory() as root:
                directory, ((company, _, _, iban),) = self.camt_setup(root)
                cron = self.camt_cron([company])
                data = camt_data.camt_xml([camt_data.statement(iban)])
                self.put(root, directory, 'a.xml', data)
                with self.exchange(root):
                    # without party language: the default language
                    self.assertIsNone(process.run_language(directory))
                    self.tick(cron)
                    run = self.process_runs(directory)[-1]
                    self.assertIn('Run started', run.history)

                    Party.write([company.party], {'lang': de.id})
                    commit()
                    self.assertEqual(process.run_language(directory), 'de')
                    self.put(root, directory, 'b.xml', data)
                    self.tick(cron)
                    b = self.entries(directory)[-1]
                    self.assertEqual(b.state, 'duplicate')
                    run = self.process_runs(directory)[-1]
                    self.assertIn(
                        'gleiche Datei (SHA-256) wie Auszugsdatei',
                        run.history)
                    self.assertIn('gleiche Datei (SHA-256)', b.message)

                    # by hand: the language of the user
                    with Transaction().set_context(language='en'):
                        self.assertIsNone(process.run_language(directory))
                        self.put(root, directory, 'c.xml', data)
                        self.tick(cron, manual=True)
                    run = self.process_runs(directory)[-1]
                    self.assertEqual(run.trigger, 'cron_manual')
                    self.assertIn('same file (SHA-256)', run.history)
                    self.assertNotIn('gleiche Datei', run.history)
        finally:
            Lang.write([de], {'translatable': translatable})
            commit()

    @with_transaction()
    def test_wizards_rpc(self):
        """S05.5: every wizard of the module works through Wizard.create,
        Wizard.execute and Wizard.delete like the client (no method of the
        module hides the RPC entries of Wizard)"""
        import datetime as dt

        from trytond.wizard import Wizard as BaseWizard

        from . import camt_data
        from .test_module import commit, wizard_rpc
        pool = Pool()
        Directory = pool.get('banking.folder')
        Run = pool.get('banking.run')
        Cfg = pool.get('ir.action.wizard')
        names = {w.wiz_name for w in Cfg.search([])
            if w.wiz_name.startswith('banking.')}
        self.assertEqual(names, {
                'banking.folder.archive', 'banking.folder.check',
                'banking.run.acknowledge', 'banking.statement.file.collect',
                'banking.statement.file.discard',
                'banking.statement.file.reprocess',
                'banking.payment.file.collect', 'banking.payment.file.submit',
                'banking.payment.file.discard',
                'banking.payment.file.reprocess',
                'banking.exchange.run'})
        for name in names:
            Wizard = pool.get(name, type='wizard')
            for attr in ['create', 'delete', 'execute']:
                with self.subTest(wizard=name, attr=attr):
                    self.assertIs(
                        getattr(Wizard, attr).__func__,
                        getattr(BaseWizard, attr).__func__)
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root, camt_import=True)
            directory = env['directory']
            for name in ['camt_path', 'camt_archive_path', 'camt_error_path']:
                os.makedirs(self.folder(root, directory, name))
            commit()
            with self.exchange(root):
                # Check Folders from the list: result page
                with self.assertLogs(LOGGER, 'DEBUG'):
                    views, _, _ = wizard_rpc(
                        'banking.folder.check', records=[directory],
                        model='banking.folder')
                commit()
                self.assertEqual(views[-1]['state'], 'result')
                self.assertTrue(views[-1]['defaults']['result'])

                # camt: Fetch from the menu, Discard, Reprocess from the list
                self.put(root, directory, 'a.xml', camt_data.camt_xml(
                        [camt_data.statement(camt_data.new_iban())]))
                with self.assertLogs(LOGGER, 'DEBUG'):
                    _, _, end = wizard_rpc(
                        'banking.statement.file.collect', button='collect',
                        values={'directory': directory.id})
                commit()
                self.assertIsNone(end)
                entry, = self.entries(directory)
                self.assertEqual(entry.state, 'error')
                for name, state in [
                        ('banking.statement.file.discard', 'discarded'),
                        ('banking.statement.file.reprocess', 'error')]:
                    with self.assertLogs(LOGGER, 'DEBUG'):
                        _, _, end = wizard_rpc(
                            name, button='apply', values={'reason': "Test"},
                            records=[entry], model='banking.statement.file')
                    commit()
                    self.assertEqual(end, 'reload')
                    self.assertEqual(self.entries(directory)[0].state, state)

                # pain: Prepare from the menu, Export, Discard, Reprocess
                self.payable_group(env)
                self.payable_group(env)
                with self.assertLogs(LOGGER, 'DEBUG'):
                    wizard_rpc(
                        'banking.payment.file.collect', button='collect',
                        values={'directory': directory.id})
                commit()
                first, second = self.pain_entries(directory)
                self.assertEqual(
                    (first.state, second.state), ('ready', 'ready'))
                with self.assertLogs(LOGGER, 'DEBUG'):
                    _, _, end = wizard_rpc(
                        'banking.payment.file.submit', records=[first],
                        model='banking.payment.file')
                commit()
                self.assertEqual(end, 'reload')
                first, _ = self.pain_entries(directory)
                self.assertEqual(first.state, 'submitted')
                self.assertEqual(self.out_pain(root, env), [first.filename])
                for name, state in [
                        ('banking.payment.file.discard', 'discarded'),
                        ('banking.payment.file.reprocess', 'ready')]:
                    with self.assertLogs(LOGGER, 'DEBUG'):
                        wizard_rpc(
                            name, button='apply', values={'reason': "Test"},
                            records=[second], model='banking.payment.file')
                    commit()
                    self.assertEqual(
                        self.pain_entries(directory)[1].state, state)

                # Acknowledge a run with errors
                run = self.new_run(directory, 'error', dt.datetime.now())
                commit()
                with self.assertLogs(LOGGER, 'DEBUG'):
                    wizard_rpc(
                        'banking.run.acknowledge', button='acknowledge',
                        values={'note': "geprüft"}, records=[run],
                        model='banking.run')
                commit()
                self.assertTrue(Run(run.id).acknowledged)

                # Archive the directory
                wizard_rpc(
                    'banking.folder.archive', button='archive',
                    values={'reason': "Test", 'confirm': True},
                    records=[directory], model='banking.folder')
                commit()
                with Transaction().set_context(active_test=False):
                    self.assertFalse(Directory(directory.id).active)
