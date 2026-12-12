# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Ways of the client with access check (working paper S10, T3): since
Tryton 8.2 the server refuses readonly fields sent by the client and
knows administrators without groups. Calls like the client
(test_wizard_rights); mixed into AccountBankingFolderTestCase. Folders
only in temporary directories, invented test data only."""
import datetime
import os
import tempfile

from trytond.exceptions import UserWarning
from trytond.model.exceptions import AccessError
from trytond.model.modelview import AccessButtonError
from trytond.modules.account_banking_folder.tasks.cron import (
    CAMT_METHOD, PAIN_METHOD)
from trytond.modules.account_banking_folder.tests import camt_data
from trytond.modules.account_banking_folder.tests.test_wizard_rights import (
    FETCH, PREPARE, client_rpc, client_wizard)
from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction

LOGGER = 'trytond.modules.account_banking_folder'
#: users: (groups, administrator)
USERS = {
    'admin': (['account.group_account_admin'], False),
    'statement': (
        ['account_statement.group_statement', 'account.group_account'],
        False),
    'payment': (
        ['account_payment.group_payment', 'account.group_account'], False),
    'account': (['account.group_account'], False),
    'administrator': ([], True),
    }
FOLDER = 'banking.folder'
RUN = 'banking.run'
CAMT = 'banking.statement.file'
PAIN = 'banking.payment.file'


class AccessTestMixin:
    "Tests of block S10 with access check"

    def access_users(self, companies, keys):
        users = {}
        for key in keys:
            groups, administrator = USERS[key]
            users[key] = self.rights_user(
                companies, groups, administrator=administrator)
        return users

    def access_call(self, function, *args, **kwargs):
        "A function of the exchange, with captured logging; committed"
        from .test_module import commit
        with self.assertLogs(LOGGER, 'DEBUG'):
            result = function(*args, **kwargs)
        commit()
        return result

    def system_values(self, record, **overrides):
        """All stored values of a record written by the system, so that a
        create fails only on the access check and not on a constraint"""
        Model = record.__class__
        names = [n for n, f in Model._fields.items()
            if not hasattr(f, 'set') and getattr(f, 'sql_type', None)
            and n not in {'id', 'create_uid', 'create_date', 'write_uid',
                'write_date'}]
        values, = Model.read([record.id], names)
        del values['id']
        for name in list(values):
            if Model._fields[name]._type == 'many2one' and values[name]:
                values[name] = int(values[name])
        values.update(overrides)
        return values

    def button(self, user, model, name, record):
        "A button like the client"
        return self.access_call(
            client_rpc, user, model, name, [record.id], type='model')

    def wizard(self, user, name, button, xml_id, record, **values):
        "A wizard of the list like the client"
        return self.access_call(
            client_wizard, user, (name, button, xml_id), values, [record])

    @with_transaction()
    def test_access_folder(self):
        """Exchange folder: create, change, duplicate, archive, reactivate
        by the administration and an administrator without groups; readonly
        fields, deleting and foreign companies refused"""
        from .test_module import directory_values, unique
        pool = Pool()
        Directory = pool.get(FOLDER)
        User = pool.get('res.user')
        for key in ['admin', 'administrator']:
            company, other = self.run_companies(2)
            foreign = self.create_directory([other], unique('Access'))
            user = self.access_users([company], [key])[key]

            def call(method, *args):
                return client_rpc(user, FOLDER, method, *args, type='model')
            with self.subTest(user=key):
                # the client sends all fields of the form except the
                # readonly ones
                view = call('fields_view_get', None, 'form')
                fields = view['fields']
                defaults = call('default_get', list(fields))
                values = {
                    n: v for n, v in defaults.items()
                    if n in fields and not fields[n].get('readonly')}
                self.assertNotIn('active', values)
                values.update(directory_values([company], unique('Access')))
                id_, = call('create', [values])
                directory = Directory(id_)
                self.assertTrue(directory.active)

                call('write', [id_], {'name': "Main", 'camt_min_age': 5})
                directory = Directory(id_)
                self.assertEqual(
                    (directory.name, directory.camt_min_age), ("Main", 5))
                since = datetime.datetime(2026, 1, 1)
                call('write', [id_], {'pain_export_since': since})
                for name, value in [
                        ('active', False), ('archive_reason', "x")]:
                    with self.assertRaises(AccessError):
                        call('write', [id_], {name: value})
                    with self.assertRaises(AccessError):
                        call('create', [dict(values, **{name: value})])
                with self.assertRaises(AccessError):
                    call('delete', [id_])
                with self.assertRaises(AccessError):
                    call('write', [foreign.id], {'name': "x"})
                self.assertEqual(
                    call('search', [('id', '=', foreign.id)]), [])

                # duplicate (S02.2): archived copy
                before = datetime.datetime.now()
                copy_id, = call('copy', [id_])
                copy = Directory(copy_id)
                self.assertFalse(copy.active)
                self.assertEqual(copy.archive_reason, "Copy of Main")
                self.assertEqual(copy.archived_by, User(user.id))
                before = before.replace(microsecond=0)
                self.assertGreaterEqual(copy.archived_at, before)
                self.assertGreaterEqual(copy.pain_export_since, before)
                self.assertEqual(copy.companies, (company,))
                self.assertEqual(copy.camt_path, directory.camt_path)
                self.assertTrue(Directory(id_).active)
                self.assertEqual(Directory(id_).pain_export_since, since)
                # the copy of an archived one, with a name
                again_id, = call('copy', [copy_id], {'name': "Again"})
                again = Directory(again_id)
                self.assertFalse(again.active)
                self.assertEqual(again.archive_reason, "Copy of Again")

                # archive with reason, reactivate
                client_wizard(
                    user, ('banking.folder.archive', 'archive',
                        'wizard_directory_archive'),
                    {'reason': "Test", 'confirm': True}, [directory])
                directory = Directory(id_)
                self.assertFalse(directory.active)
                self.assertEqual(
                    (directory.archive_reason, directory.archived_by),
                    ("Test", User(user.id)))
                for record in [copy_id]:
                    call('reactivate', [record])
                    record = Directory(record)
                    self.assertTrue(record.active)
                    self.assertEqual(
                        (record.archived_at, record.archived_by,
                            record.archive_reason), (None, None, None))

        # the other users do not write
        company, = self.run_companies(1)
        directory = self.create_directory([company], unique('Access'))
        for key, user in self.access_users(
                [company], ['statement', 'payment', 'account']).items():
            for method, args in [
                    ('create', ([directory_values(
                                    [company], unique('Access'))],)),
                    ('write', ([directory.id], {'name': "x"})),
                    ('copy', ([directory.id],)),
                    ('delete', ([directory.id],)),
                    ('reactivate', ([directory.id],)),
                    ]:
                with self.subTest(user=key, method=method):
                    with self.assertRaises((AccessError, AccessButtonError)):
                        client_rpc(user, FOLDER, method, *args, type='model')

    @with_transaction()
    def test_access_camt(self):
        """Functions of the statement files by statement, administration
        and an administrator without groups; payment refused"""
        File = Pool().get(CAMT)
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            for key in ['statement', 'admin', 'administrator']:
                directory, ((company, _, _, iban),) = self.camt_setup(
                    root, camt_min_age=3600)
                users = self.access_users([company], [key, 'payment'])
                user = users[key]
                with self.subTest(user=key):
                    for name in ['a.xml', 'b.xml']:
                        self.put(root, directory, name, camt_data.camt_xml(
                                [camt_data.statement(
                                        iban, stmt_id=name)]))

                    def fetch():
                        self.access_call(
                            client_wizard, user, FETCH,
                            {'directory': directory.id})
                    fetch()
                    a, b = self.entries(directory)
                    self.assertEqual([a.state, b.state], ['new', 'new'])
                    with self.assertRaises(AccessError):
                        client_rpc(
                            users['payment'], CAMT, 'check', [a.id],
                            type='model')
                    directory.camt_min_age = 0
                    directory.save()
                    for name, state in [
                            ('check', 'checked'), ('assign', 'ready'),
                            ('import_', 'imported'),
                            ('archive', 'archived')]:
                        self.button(user, CAMT, name, a)
                        self.assertEqual(File(a.id).state, state, name)
                    self.button(user, CAMT, 'proceed', b)
                    self.assertEqual(File(b.id).state, 'imported')
                    statement, = File(a.id).statements
                    self.assertEqual(statement.banking_file, File(a.id))

                    self.put(root, directory, 'c.xml', b'<x', age=7200)
                    fetch()
                    c = self.entries(directory)[-1]
                    self.assertEqual(c.state, 'error')
                    for name, xml_id, state in [
                            ('discard', 'wizard_camt_file_discard',
                                'discarded'),
                            ('reprocess', 'wizard_camt_file_reprocess',
                                'error')]:
                        self.wizard(
                            user, CAMT + '.' + name, 'apply', xml_id, c,
                            reason="Test")
                        self.assertEqual(File(c.id).state, state, name)

                    # written only by the system
                    for method, args in [
                            ('write', ([a.id], {'state': 'new'})),
                            ('create', ([self.system_values(a)],)),
                            ('delete', ([a.id],))]:
                        with self.subTest(method=method):
                            with self.assertRaises(AccessError):
                                client_rpc(
                                    user, CAMT, method, *args, type='model')

    @with_transaction()
    def test_access_pain(self):
        """Functions of the payment files by payment, administration and
        an administrator without groups; statement refused"""
        from .test_module import commit
        pool = Pool()
        File = pool.get(PAIN)
        Message = pool.get('account.payment.sepa.message')
        for deletes in [False, True]:
            for key in ['payment', 'admin', 'administrator']:
                with self.subTest(user=key, deletes=deletes), \
                        tempfile.TemporaryDirectory() as root, \
                        self.exchange(root):
                    env = self.pain_setup(
                        root, pain_software_deletes=deletes)
                    directory = env['directory']
                    users = self.access_users(
                        [env['company']], [key, 'statement'])
                    user = users[key]
                    self.payable_group(env)

                    def prepare():
                        self.access_call(
                            client_wizard, user, PREPARE,
                            {'directory': directory.id})
                    prepare()
                    entry, = self.pain_entries(directory)
                    self.assertEqual(entry.state, 'ready')
                    self.set_entry(entry, {'state': 'new'})
                    with self.assertRaises(AccessError):
                        client_rpc(
                            users['statement'], PAIN, 'check', [entry.id],
                            type='model')
                    self.button(user, PAIN, 'check', entry)
                    self.assertEqual(File(entry.id).state, 'ready')
                    if deletes:
                        self.wizard(
                            user, PAIN + '.submit', None,
                            'wizard_pain_file_submit', entry)
                    else:
                        self.button(user, PAIN, 'submit', entry)
                    entry = File(entry.id)
                    self.assertEqual(entry.state, 'submitted')
                    self.assertEqual(
                        self.out_pain(root, env), [entry.filename])
                    self.assertEqual(entry.message.state, 'done')
                    self.assertEqual(
                        entry.message.banking_filename, entry.filename)
                    if deletes:
                        os.remove(os.path.join(
                                self.folder(root, directory, 'pain_path'),
                                entry.filename))
                        self.button(user, PAIN, 'check_pickup', entry)
                    else:
                        self.button(user, PAIN, 'confirm_pickup', entry)
                    self.assertEqual(File(entry.id).state, 'collected')
                    self.button(user, PAIN, 'archive', entry)
                    self.assertEqual(File(entry.id).state, 'archived')

                    _, message = self.payable_group(env)
                    prepare()
                    other = self.pain_entries(directory)[-1]
                    for name, xml_id, state in [
                            ('discard', 'wizard_pain_file_discard',
                                'discarded'),
                            ('reprocess', 'wizard_pain_file_reprocess',
                                'ready')]:
                        self.wizard(
                            user, PAIN + '.' + name, 'apply', xml_id, other,
                            reason="Test")
                        self.assertEqual(File(other.id).state, state, name)
                    # Done by hand warns
                    with self.assertRaises(UserWarning):
                        client_rpc(
                            user, 'account.payment.sepa.message', 'do',
                            [message.id], type='model')
                    self.assertEqual(Message(message.id).state, 'waiting')
                    # a message without entry (unique) for the create
                    _, spare = self.payable_group(env)
                    for method, args in [
                            ('write', ([entry.id], {'state': 'new'})),
                            ('create', ([self.system_values(
                                        entry, message=spare.id)],)),
                            ('delete', ([entry.id],))]:
                        with self.assertRaises(AccessError):
                            client_rpc(
                                user, PAIN, method, *args, type='model')
                    commit()

    @with_transaction()
    def test_access_acknowledge(self):
        """Acknowledge by button and dialog: administration and an
        administrator without groups all directions, only runs of their
        companies"""
        from .test_module import commit, unique
        Run = Pool().get(RUN)
        company, other = self.run_companies(2)
        directory = self.create_directory([company], unique('Access'))
        foreign = self.create_directory([other], unique('Access'))
        now = datetime.datetime.now()
        wizard = (
            'banking.run.acknowledge', 'acknowledge',
            'wizard_run_acknowledge')
        every = {'camt', 'pain', 'directories'}
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            for key, allowed in [
                    ('admin', every), ('administrator', every),
                    ('statement', {'camt'}), ('payment', {'pain'}),
                    ('account', set())]:
                user = self.access_users([company], [key])[key]
                for direction in sorted(every):
                    run = self.new_run(
                        directory, 'error', now, direction=direction)
                    with self.subTest(user=key, direction=direction):
                        def click():
                            client_rpc(
                                user, RUN, 'acknowledge', [run.id],
                                type='model')

                        def dialog():
                            client_wizard(
                                user, wizard, {'note': "Test"}, [run])
                        if direction in allowed:
                            click()
                            self.access_call(dialog)
                        else:
                            for call in [click, dialog]:
                                with self.assertRaises(AccessError):
                                    call()
                        self.assertEqual(
                            bool(Run(run.id).acknowledged_at),
                            direction in allowed)
                run = self.new_run(foreign, 'error', now)
                with self.subTest(user=key, run='foreign'):
                    with self.assertRaises(AccessError):
                        client_wizard(user, wizard, {'note': "Test"}, [run])
        commit()

    @with_transaction()
    def test_access_cron(self):
        """S10: the companies can be entered at the scheduled actions of
        the module (filter, D4); choosing the method fills in all
        companies (standard)"""
        pool = Pool()
        Cron = pool.get('ir.cron')
        Company = pool.get('company.company')
        ModelData = pool.get('ir.model.data')
        company, _ = self.run_companies(2)
        user = self.access_users([company], ['administrator'])[
            'administrator']
        for method, xml_id in [
                (CAMT_METHOD, 'cron_process_camt'),
                (PAIN_METHOD, 'cron_process_pain')]:
            with self.subTest(method=method):
                # installed without companies = all
                id_ = ModelData.get_id('account_banking_folder', xml_id)
                self.assertEqual(Cron(id_).companies, ())
                self.assertTrue(Cron(id_).company_needed)
                client_rpc(
                    user, 'ir.cron', 'write', [id_],
                    {'companies': [('add', [company.id])]}, type='model')
                self.assertEqual(Cron(id_).companies, (company,))
                client_rpc(
                    user, 'ir.cron', 'write', [id_],
                    {'companies': [('remove', [company.id])]}, type='model')
                cron = Cron(method=method, companies=[])
                cron.on_change_method()
                self.assertEqual(
                    set(cron.companies), set(Company.search([])))

    @with_transaction()
    def test_access_administrator(self):
        """S10 (F15, D7): an administrator without groups sees only the
        records of the companies of the user and deletes none; the
        relations are written only by the system"""
        pool = Pool()
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            directory, ((company, _, _, iban),) = self.camt_setup(root)
            self.put(root, directory, 'a.xml', camt_data.camt_xml(
                    [camt_data.statement(iban)]))
            self.collect([directory])
            env = self.pain_setup(root)
            self.payable_group(env)
            self.pain_collect([env['directory']])
            own = self.access_users(
                [company, env['company']], ['administrator'])['administrator']
            pool.get('res.user').write([own], {'company_filter': 'all'})
            other, = self.run_companies(1)
            stranger = self.access_users(
                [other], ['administrator'])['administrator']
            camt, = self.entries(directory)
            pain, = self.pain_entries(env['directory'])
            records = []
            for name, domain in [
                    (FOLDER, [('id', 'in', [
                                    directory.id, env['directory'].id])]),
                    (CAMT, [('id', '=', camt.id)]),
                    (PAIN, [('id', '=', pain.id)]),
                    (RUN, [('directory', '=', directory.id)]),
                    ]:
                found = list(pool.get(name).search(domain))
                self.assertTrue(found)
                ids = {r.id for r in found}
                for user, expected in [(own, ids), (stranger, set())]:
                    with self.subTest(model=name, own=user == own):
                        self.assertEqual(
                            {r for r in client_rpc(
                                    user, name, 'search', domain,
                                    type='model')}, expected)
                records.append((name, found[0].id))
            for name, domain in [
                    ('banking.folder-company.company',
                        [('directory', '=', directory.id)]),
                    ('banking.folder-bank.account',
                        [('directory', '=', env['directory'].id)]),
                    ('banking.run-company.company',
                        [('run.directory', '=', directory.id)]),
                    ('banking.statement.file-company.company', []),
                    ('banking.run-banking.statement.file',
                        [('file', '=', camt.id)]),
                    ('banking.run-banking.payment.file',
                        [('file', '=', pain.id)]),
                    ]:
                found = list(pool.get(name).search(domain, limit=1))
                self.assertTrue(found, name)
                records.append((name, found[0].id))
            for name, id_ in records:
                with self.subTest(delete=name):
                    if 'delete' not in pool.get(name).__rpc__:
                        # the client cannot even call it
                        continue
                    with self.assertRaises(AccessError):
                        client_rpc(own, name, 'delete', [id_], type='model')
