# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
import contextlib
import datetime
import os
import tempfile
import uuid
from unittest.mock import patch

from sql import Column

from trytond import config
from trytond.exceptions import UserError
from trytond.model.exceptions import AccessError
from trytond.modules.account_banking_folder.core import \
    config as banking_config
from trytond.modules.account_banking_folder.core import paths
from trytond.modules.account_banking_folder.log.run import CHECK_RECOVERY_AGE
from trytond.modules.account_banking_folder.tests.test_access import (
    AccessTestMixin)
from trytond.modules.account_banking_folder.tests.test_camt import (
    CamtTestMixin)
from trytond.modules.account_banking_folder.tests.test_camt_cron import (
    CamtCronTestMixin)
from trytond.modules.account_banking_folder.tests.test_folder_help import (
    FolderHelpTestMixin)
from trytond.modules.account_banking_folder.tests.test_logmask import (
    LogmaskTestMixin)
from trytond.modules.account_banking_folder.tests.test_pain import (
    PainTestMixin)
from trytond.modules.account_banking_folder.tests.test_pain_cron import (
    PainCronTestMixin)
from trytond.modules.account_banking_folder.tests.test_standard import (
    StandardTestMixin)
from trytond.modules.account_banking_folder.tests.test_ui import UiTestMixin
from trytond.modules.account_banking_folder.tests.test_wizard_rights import (
    WizardRightsTestMixin)
from trytond.modules.account_banking_folder.tests.test_xsd import XsdTestMixin
from trytond.modules.company.tests import (
    CompanyTestMixin, create_company, set_company)
from trytond.pool import Pool
from trytond.pyson import PYSONDecoder, PYSONEncoder
from trytond.tests.test_tryton import ModuleTestCase, with_transaction
from trytond.transaction import Transaction

LOGGER = 'trytond.modules.account_banking_folder'

# Test data only: invented bank (bank code 12345678 does not exist),
# invented IBANs with valid check digits
TEST_IBAN_1 = 'DE14123456780000004711'
TEST_IBAN_2 = 'DE84123456780000004712'
TEST_IBAN_3 = 'DE57123456780000004713'

FOLDERS = {
    'camt_path': 'IN_CAMT',
    'camt_archive_path': 'camt_archiv',
    'camt_error_path': 'camt_fehler',
    'pain_path': 'OUT_PAIN',
    'pain_staging_path': 'pain_staging',
    }


@contextlib.contextmanager
def banking_settings(**values):
    """Set values of [account_banking_folder] for the block and restore them
    afterwards; None clears a value (an empty value counts as missing)"""
    section = banking_config.SECTION
    if not config.has_section(section):
        config.add_section(section)
    old = {n: config.get(section, n) for n in values}
    for name, value in values.items():
        config.set(section, name, '' if value is None else str(value))
    try:
        yield
    finally:
        for name, value in old.items():
            config.set(section, name, '' if value is None else value)


def snapshot(root):
    "Content of the root: names, types, sizes and modification times"
    result = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            path = os.path.join(dirpath, name)
            stat = os.lstat(path)
            result.append((
                    os.path.relpath(path, root), stat.st_mode, stat.st_size,
                    stat.st_mtime_ns))
    return sorted(result)


def create_bank_account(party, iban):
    pool = Pool()
    Party = pool.get('party.party')
    Bank = pool.get('bank')
    BankAccount = pool.get('bank.account')
    bank_party, = Party.create([{'name': "Testbank"}])
    bank, = Bank.create([{'party': bank_party.id}])
    account, = BankAccount.create([{
                'bank': bank.id,
                'owners': [('add', [party.id])],
                'numbers': [('create', [{'type': 'iban', 'number': iban}])],
                }])
    return account


def directory_values(companies, prefix, bank_accounts=None, **values):
    "Values of a directory with own folders below prefix"
    result = {
        'name': "Directory %s" % prefix,
        'companies': [('add', [c.id for c in companies])],
        }
    for name, folder in FOLDERS.items():
        result[name] = '%s/%s' % (prefix, folder)
    if bank_accounts:
        result['bank_accounts'] = [('add', [a.id for a in bank_accounts])]
    result.update(values)
    return result


def create_user(login, companies, groups, administrator=False):
    pool = Pool()
    User = pool.get('res.user')
    ModelData = pool.get('ir.model.data')
    user, = User.create([{
                'name': login,
                'login': login,
                'companies': [('add', [c.id for c in companies])],
                'company': companies[0].id,
                'administrator': administrator,
                'groups': [('add', [
                            ModelData.get_id(*g.split('.')) for g in groups])],
                }])
    return user


@contextlib.contextmanager
def as_user(user):
    "Context of a client call of the user"
    User = Pool().get('res.user')
    transaction = Transaction()
    with transaction.set_user(user.id):
        context = User.get_preferences(context_only=True)
    with transaction.set_user(user.id), transaction.set_context(
            context, _check_access=True):
        yield


def unique(prefix):
    """Unique folder prefix or login: the recorder commits the test
    transaction (own transactions, SQLite in memory shares the
    connection), the records stay for the following tests"""
    return '%s%s' % (prefix, uuid.uuid4().hex[:8])


def commit():
    """Commit the test transaction: the recorder works in transactions of
    its own and sees only committed data (PostgreSQL)"""
    transaction = Transaction()
    transaction.commit()
    transaction.cache.clear()


def wizard_rpc(name, button=None, values=None, records=None, model=None):
    """S05.5: a wizard like the client: RPC create, execute of the start
    state, with button execute of the button with the values of the view
    (defaults and values), delete. records/model give the context of a call
    from a list; without them a call from the menu. Returns the views shown,
    the result of the last execute and the result of delete (end)."""
    Wizard = Pool().get(name, type='wizard')
    context = {}
    if records is not None:
        context = {
            'active_model': model,
            'active_id': records[0].id if records else None,
            'active_ids': [r.id for r in records],
            }
    views = []
    with Transaction().set_context(**context):
        session_id, start, _ = Wizard.create()
        result = Wizard.execute(session_id, {}, start)
        if 'view' in result:
            views.append(result['view'])
        if button is not None:
            view = views[-1]
            data = {
                k: v for k, v in view['defaults'].items() if '.' not in k}
            data.update(values or {})
            result = Wizard.execute(session_id, {view['state']: data}, button)
            if 'view' in result:
                views.append(result['view'])
        end = Wizard.delete(session_id)
    return views, result, end


ADMIN = 'account.group_account_admin'


class AccountBankingFolderTestCase(
<<<<<<< HEAD
        AccessTestMixin, WizardRightsTestMixin, FolderHelpTestMixin,
=======
        LogmaskTestMixin, WizardRightsTestMixin, FolderHelpTestMixin,
>>>>>>> tryton-8.0
        StandardTestMixin, XsdTestMixin, UiTestMixin,
        PainCronTestMixin, PainTestMixin, CamtCronTestMixin, CamtTestMixin,
        CompanyTestMixin, ModuleTestCase):
    "Test Account Banking Folder module"
    module = 'account_banking_folder'
    extras = ['account_statement_rule']

    @property
    def _skip_company_rule(self):
        """banking.statement.file: the record rule uses companies (F11: until
        the assignment the companies of the directory); company is only the
        result of the assignment"""
        return super()._skip_company_rule | {
            ('banking.statement.file', 'company'),
            }

    def assertRejected(self, check, action, expected, exception=UserError):
        """Run setup and action in a transaction of their own and expect the
        exception; a rejected record would otherwise stay in the test
        transaction"""
        @with_transaction()
        def run():
            with self.subTest(check=check):
                with self.assertRaises(exception) as cm:
                    action()
                if expected is not None:
                    self.assertIn(expected, str(cm.exception))
        run()

    def setup_companies(self):
        "Two companies with one bank account each (invented test data)"
        company1 = create_company(name="Testgesellschaft 1")
        company2 = create_company(
            name="Testgesellschaft 2", currency=company1.currency)
        account1 = create_bank_account(company1.party, TEST_IBAN_1)
        account2 = create_bank_account(company2.party, TEST_IBAN_2)
        return company1, company2, account1, account2

    def create_directory(self, companies, prefix, **values):
        Directory = Pool().get('banking.folder')
        directory, = Directory.create([
                directory_values(companies, prefix, **values)])
        return directory

    def run_companies(self, count):
        "Companies without bank accounts (they stay after a commit)"
        companies = [create_company(name="Testgesellschaft Lauf 1")]
        for i in range(2, count + 1):
            companies.append(create_company(
                    name="Testgesellschaft Lauf %s" % i,
                    currency=companies[0].currency))
        return companies

    def runs(self, directory=None, **domain):
        Run = Pool().get('banking.run')
        clause = [('directory', '=', directory.id if directory else None)]
        clause.extend((k, '=', v) for k, v in domain.items())
        return list(Run.search(clause, order=[('id', 'ASC')]))

    def check_wizard(self, directories):
        "Dialog Check Folders: the result page (S08 F10)"
        Check = Pool().get('banking.folder.check', type='wizard')
        session_id, _, _ = Check.create()
        wizard = Check(session_id)
        with Transaction().set_context(
                active_model='banking.folder',
                active_id=directories[0].id,
                active_ids=[d.id for d in directories]):
            with self.assertLogs(LOGGER, 'INFO'):
                self.assertEqual(wizard.transition_start(), 'result')
            result = wizard.default_result(None)
        commit()
        return result

    def archive(self, directories, reason="Test archive", confirm=True):
        pool = Pool()
        Archive = pool.get('banking.folder.archive', type='wizard')
        session_id, _, _ = Archive.create()
        wizard = Archive(session_id)
        with Transaction().set_context(
                active_model='banking.folder',
                active_id=directories[0].id,
                active_ids=[d.id for d in directories]):
            wizard.start.reason = reason
            wizard.start.confirm = confirm
            wizard.transition_archive()

    # T2a

    @with_transaction()
    def test_config_root(self):
        "roots: missing, relative, several entries, one absolute entry"
        for value, message in [
                (None, 'not configured'),
                ('  ', 'not configured'),
                ('relativ/pfad', 'not an absolute path'),
                ('/a\n/b', '2 roots'),
                ('/a, /b', '2 roots'),
                ]:
            with self.subTest(value=value), banking_settings(roots=value):
                with self.assertRaises(UserError) as cm:
                    banking_config.root()
                self.assertIn(message, str(cm.exception))
        for value in ['/mnt/FiBu_Banking', 'C:\\FiBu_Banking',
                '\\\\Server\\FiBu_Banking']:
            with self.subTest(value=value), banking_settings(roots=value):
                self.assertEqual(banking_config.root(), value)

    @with_transaction()
    def test_config_exchange(self):
        "exchange: missing = off, False, True, invalid"
        for value, expected in [
                (None, False), ('False', False), ('0', False),
                ('True', True), ('yes', True)]:
            with self.subTest(value=value), banking_settings(exchange=value):
                self.assertEqual(banking_config.exchange_enabled(), expected)
        with banking_settings(exchange='vielleicht'):
            with self.assertRaises(UserError) as cm:
                banking_config.exchange_enabled()
            self.assertIn('vielleicht', str(cm.exception))

        with tempfile.TemporaryDirectory() as root:
            with banking_settings(roots=root, exchange=None):
                with self.assertRaises(UserError) as cm:
                    banking_config.check_access()
                self.assertIn('switched off', str(cm.exception))
            with banking_settings(roots=None, exchange='True'):
                with self.assertRaises(UserError) as cm:
                    banking_config.check_access()
                self.assertIn('not configured', str(cm.exception))
            with banking_settings(roots=root, exchange='True'):
                self.assertEqual(banking_config.check_access(), root)

    @with_transaction()
    def test_config_display(self):
        "Function fields root and exchange_enabled"
        company1, *_ = self.setup_companies()
        with set_company(company1):
            directory = self.create_directory([company1], 'Ges1')
        with banking_settings(roots=None, exchange=None):
            directory = directory.__class__(directory.id)
            self.assertEqual(directory.root, 'not configured')
            self.assertFalse(directory.exchange_enabled)
        with banking_settings(roots='/mnt/FiBu_Banking', exchange='True'):
            directory = directory.__class__(directory.id)
            self.assertEqual(directory.root, '/mnt/FiBu_Banking')
            self.assertTrue(directory.exchange_enabled)
        with banking_settings(exchange='vielleicht'):
            directory = directory.__class__(directory.id)
            self.assertFalse(directory.exchange_enabled)

    # T3

    @with_transaction()
    def test_directory_defaults(self):
        "Defaults and conversion of backslashes"
        pool = Pool()
        Directory = pool.get('banking.folder')
        company1, *_ = self.setup_companies()
        with set_company(company1):
            directory, = Directory.create([{
                        'name': "Ges1",
                        'camt_path': 'Ges1\\IN_CAMT\\',
                        'camt_archive_path': 'Ges1/camt_archiv',
                        'camt_error_path': 'Ges1/camt_fehler',
                        'pain_path': 'Ges1/OUT_PAIN',
                        'pain_staging_path': 'Ges1/pain_staging',
                        }])
        self.assertEqual(directory.companies, (company1,))
        self.assertTrue(directory.active)
        self.assertTrue(directory.camt_import)
        self.assertTrue(directory.pain_export)
        self.assertEqual(directory.camt_pattern, '*.xml')
        self.assertEqual(
            (directory.camt_052, directory.camt_053, directory.camt_054),
            (False, True, False))
        self.assertEqual(directory.camt_min_age, 30)
        self.assertTrue(directory.camt_apply_rules)
        self.assertIsNotNone(directory.pain_export_since)
        self.assertEqual(directory.camt_path, 'Ges1/IN_CAMT')
        Directory.write([directory], {'pain_staging_path': 'Ges1\\pain'})
        self.assertEqual(directory.pain_staging_path, 'Ges1/pain')

    def test_directory_rejected(self):
        "F-CONF-01, -02, -03, -05, -06, required fields and directions"
        def create(prefix='Ges1', companies=None, **values):
            Directory = Pool().get('banking.folder')
            company1, company2, account1, account2 = self.setup_companies()
            data = {
                'company1': company1, 'company2': company2,
                'account1': account1, 'account2': account2,
                }
            first = values.pop('first', None)
            if first:
                Directory.create([directory_values(
                            [data[c] for c in first.pop('companies')],
                            first.pop('prefix'),
                            bank_accounts=[
                                data[a] for a in first.pop(
                                    'bank_accounts', [])],
                            **first)])
            bank_accounts = [data[a] for a in values.pop(
                    'bank_accounts', [])]
            Directory.create([directory_values(
                        [data[c] for c in (companies or ['company1'])],
                        prefix, bank_accounts=bank_accounts, **values)])

        for check, values, expected in [
                ("F-CONF-01 absolute", {'camt_path': '/mnt/IN_CAMT'},
                    'without leading separator'),
                ("F-CONF-01 drive", {'pain_path': 'C:\\OUT_PAIN'},
                    'without drive'),
                ("F-CONF-01 UNC",
                    {'pain_staging_path': '\\\\Server\\Share\\Archiv'},
                    'without UNC'),
                ("F-CONF-01 parent", {'camt_error_path': 'Ges1/../x'},
                    'must not contain ".."'),
                ("F-CONF-01 empty part", {'camt_archive_path': 'Ges1//x'},
                    'empty parts'),
                ("F-CONF-01 current", {'pain_staging_path': 'Ges1/./x'},
                    'must not contain "."'),
                ("F-CONF-05 own equal",
                    {'camt_error_path': 'ges1/CAMT_ARCHIV'},
                    'is the same as or nested'),
                ("F-CONF-05 own nested",
                    {'camt_archive_path': 'Ges1/IN_CAMT/Archiv'},
                    'is the same as or nested'),
                ("F-CONF-05 own staging in OUT_PAIN",
                    {'pain_staging_path': 'Ges1\\OUT_PAIN\\tmp'},
                    'is the same as or nested'),
                ("F-CONF-05 other equal",
                    {'first': {'companies': ['company2'], 'prefix': 'Ges2',
                            'camt_path': 'Ges1/IN_CAMT'}},
                    'of the active exchange folder'),
                ("F-CONF-05 other nested",
                    {'first': {'companies': ['company2'], 'prefix': 'Ges2',
                            'pain_staging_path': 'Ges1/OUT_PAIN/tmp'}},
                    'of the active exchange folder'),
                ("F-CONF-05 other parent folder",
                    {'first': {'companies': ['company2'], 'prefix': 'Ges2',
                            'camt_error_path': 'GES1'}},
                    'of the active exchange folder'),
                ("F-CONF-02 second generic",
                    {'first': {'companies': ['company1'], 'prefix': 'Ges2'}},
                    'without bank accounts'),
                ("F-CONF-02 second generic with two companies",
                    {'companies': ['company1', 'company2'],
                        'first': {'companies': ['company2'],
                            'prefix': 'Ges2'}},
                    'without bank accounts'),
                ("F-CONF-03 bank account twice",
                    {'bank_accounts': ['account1'],
                        'first': {'companies': ['company1'],
                            'prefix': 'Ges2',
                            'bank_accounts': ['account1']}},
                    'is already in the active exchange folder'),
                ("F-CONF-06 bank account of other company (domain)",
                    {'bank_accounts': ['account2']},
                    'not valid according to its domain'),
                ("required camt path", {'camt_path': None}, None),
                ("required staging path", {'pain_staging_path': None}, None),
                ("required since", {'pain_export_since': None}, None),
                ("no direction",
                    {'camt_import': False, 'pain_export': False},
                    'must import statements or export payments'),
                ("negative minimum age", {'camt_min_age': -1},
                    'must not be negative'),
                ("no company", {'companies': []}, None),
                ]:
            values = dict(values)
            if 'first' in values:
                values['first'] = dict(values['first'])
            if values.get('companies') == []:
                def action(values=values):
                    Directory = Pool().get('banking.folder')
                    self.setup_companies()
                    data = directory_values([], 'Ges1')
                    data['companies'] = []
                    Directory.create([data])
            else:
                def action(values=values):
                    create(**values)
            self.assertRejected(check, action, expected)

    # T4, T5

    @with_transaction()
    def test_variant_a(self):
        "Variant a: one directory per company with own folders"
        pool = Pool()
        Directory = pool.get('banking.folder')
        company1, company2, account1, account2 = self.setup_companies()
        directory1 = self.create_directory([company1], 'Ges1')
        directory2 = self.create_directory([company2], 'Ges2')
        # a directory for a bank account in addition to the generic one
        directory3 = self.create_directory(
            [company1], 'Ges1_Konto', bank_accounts=[account1])
        self.assertEqual(
            Directory.search([
                    ('companies', 'in', [company1.id, company2.id]),
                    ], order=[('id', 'ASC')]),
            [directory1, directory2, directory3])

    def test_variant_b(self):
        "Variant b: one directory for two companies"
        @with_transaction()
        def valid():
            company1, company2, account1, account2 = self.setup_companies()
            directory = self.create_directory(
                [company1, company2], 'Alle',
                bank_accounts=[account1, account2])
            self.assertEqual(
                set(directory.companies), {company1, company2})
            self.assertEqual(
                set(directory.bank_accounts), {account1, account2})
        valid()

        def action():
            company1, company2, _, account2 = self.setup_companies()
            self.create_directory([company1, company2], 'Alle')
            self.create_directory(
                [company2], 'Ges2', camt_path='Alle/IN_CAMT',
                bank_accounts=[account2])
        self.assertRejected(
            "same camt_path", action, 'of the active exchange folder')

    def test_bank_account_company_removed(self):
        "F-CONF-06: removing the company of a bank account is rejected"
        def action():
            Directory = Pool().get('banking.folder')
            company1, company2, account1, account2 = self.setup_companies()
            directory = self.create_directory(
                [company1, company2], 'Alle', bank_accounts=[account2])
            Directory.write([directory], {
                    'companies': [('remove', [company2.id])]})
        self.assertRejected(
            "F-CONF-06", action, 'not valid according to its domain')

        @with_transaction()
        def check():
            "the own check behind the domain (validate)"
            Directory = Pool().get('banking.folder')
            company1, company2, account1, account2 = self.setup_companies()
            directory = self.create_directory(
                [company1], 'Ges1', bank_accounts=[account1])
            directory = Directory(directory.id)
            directory.bank_accounts = [account1, account2]
            with self.assertRaises(UserError) as cm:
                directory.check_bank_account_companies()
            self.assertIn('does not belong to a company', str(cm.exception))
            directory.bank_accounts = [account1]
            directory.check_bank_account_companies()
        check()

    # T6

    @with_transaction()
    def test_company_access(self):
        "F-CONF-07: user of company 1 only cannot change directory of 1 and 2"
        pool = Pool()
        Directory = pool.get('banking.folder')
        company1, company2, account1, _ = self.setup_companies()
        directory = self.create_directory([company1, company2], 'Alle')
        own = self.create_directory([company1], 'Ges1', bank_accounts=[
                create_bank_account(company1.party, TEST_IBAN_3)])
        user = create_user('admin1', [company1], [ADMIN])
        both = create_user('admin12', [company1, company2], [ADMIN])

        with as_user(user):
            # reading is allowed (record rule: one of the companies)
            self.assertEqual(
                Directory.search([], order=[('name', 'ASC')]),
                [directory, own])
            self.assertEqual(Directory(directory.id).name, directory.name)
            Directory.write([Directory(own.id)], {'name': "Own"})
            with self.assertRaises(AccessError) as cm:
                Directory.write([Directory(directory.id)], {'name': "New"})
            self.assertIn('all its companies', str(cm.exception))
            with self.assertRaises(AccessError):
                Directory.write([Directory(own.id)], {
                        'companies': [('add', [company2.id])]})
            with self.assertRaises(AccessError):
                Directory.create([directory_values(
                            [company1, company2], 'Neu',
                            bank_accounts=[account1])])
        self.assertEqual(own.name, "Own")
        with as_user(both):
            Directory.write([Directory(directory.id)], {'name': "Both"})
            Directory.write([Directory(own.id)], {
                    'companies': [('remove', [company2.id])]})
        self.assertEqual(Directory(directory.id).name, "Both")

    @with_transaction()
    def test_access_rights(self):
        "Rights: statement and payment only read, others nothing"
        pool = Pool()
        Directory = pool.get('banking.folder')
        company1, *_ = self.setup_companies()
        directory = self.create_directory([company1], 'Ges1')
        for groups, read, write in [
                ([ADMIN], True, True),
                (['account_statement.group_statement'], True, False),
                (['account_payment.group_payment'], True, False),
                (['account.group_account'], False, False),
                ]:
            user = create_user(groups[0], [company1], groups)
            with self.subTest(groups=groups), as_user(user):
                if read:
                    self.assertEqual(Directory.search([]), [directory])
                else:
                    with self.assertRaises(AccessError):
                        Directory.search([])
                if write:
                    Directory.write([Directory(directory.id)], {
                            'camt_min_age': 60})
                else:
                    with self.assertRaises(AccessError):
                        Directory.write([Directory(directory.id)], {
                                'camt_min_age': 60})

    # T7 (S02), S08 T7: Check Folders with runs and result dialog

    @with_transaction()
    def test_check_directories(self):
        """F-CONF-08, -09: findings in the dialog and one run per directory;
        nothing created, written or deleted; no notification (S08 F10)"""
        pool = Pool()
        Directory = pool.get('banking.folder')
        Run = pool.get('banking.run')
        company, = self.run_companies(1)
        prefix = unique('Chk')
        directory = self.create_directory([company], prefix)
        commit()
        transaction = Transaction()

        def check(root):
            del transaction.user_notifications[:]
            before = snapshot(root)
            with banking_settings(roots=root, exchange='True'):
                result = self.check_wizard([directory])
            self.assertEqual(snapshot(root), before)
            self.assertEqual(transaction.user_notifications, [])
            run_id, = result['runs']
            return result['result'], Run(run_id)

        with tempfile.TemporaryDirectory() as root:
            # display mode: nothing is checked, no run (F9)
            with banking_settings(roots=None, exchange='True'):
                with self.assertRaises(UserError):
                    self.check_wizard([directory])
                with self.assertRaises(UserError):
                    Directory.check_directories([directory])
            with banking_settings(roots=root, exchange='False'):
                with self.assertRaises(UserError) as cm:
                    self.check_wizard([directory])
                self.assertIn('switched off', str(cm.exception))
            self.assertEqual(self.runs(directory), [])

            # the button opens the dialog
            with banking_settings(roots=root, exchange='True'):
                action = Directory.check_directories([directory])
            self.assertIsInstance(action, int)

            # nothing exists: every folder is missing, none is created
            text, run = check(root)
            self.assertIn('5 folder(s) with findings', text)
            self.assertEqual(text.count('does not exist'), 5)
            self.assertIn('Run %s' % run.id, text)
            self.assertEqual(os.listdir(root), [])
            self.assertEqual(
                (run.direction, run.function, run.trigger, run.state),
                ('directories', 'check_directories', 'button', 'error'))
            self.assertEqual(run.directory, directory)
            self.assertEqual(list(run.companies), [company])
            self.assertEqual(run.user.id, transaction.user)
            self.assertTrue(run.end)
            self.assertEqual(
                (run.count_total, run.count_done, run.count_warning,
                    run.count_error, run.count_recovered),
                (5, 0, 0, 5, 0))
            self.assertEqual(
                run.summary, '5 folder(s), of them 5 with findings')
            lines = run.history.splitlines()
            # start, one step per folder, the XSD folder (S11 F7), end
            self.assertEqual(len(lines), 8)
            self.assertIn('Run started: Button', lines[0])
            self.assertIn('no XSD check (option xsd_dir empty)', lines[-2])
            self.assertEqual(
                sum('[Error]' in line and 'does not exist' in line
                    for line in lines), 5)
            self.assertIn('Run finished: 5 folder(s)', lines[-1])

            os.mkdir(os.path.join(root, prefix))
            for name in ['IN_CAMT', 'camt_archiv', 'camt_fehler',
                    'OUT_PAIN', 'pain_staging']:
                os.mkdir(os.path.join(root, prefix, name))
            text, run = check(root)
            self.assertIn('all folders are ready', text)
            self.assertEqual(text.count(': ready'), 5)
            self.assertEqual(run.state, 'done')
            self.assertEqual(
                (run.count_total, run.count_done, run.count_error),
                (5, 5, 0))
            self.assertEqual(
                run.summary, '5 folder(s), of them 0 with findings')

            # one folder missing
            os.rmdir(os.path.join(root, prefix, 'camt_fehler'))
            text, run = check(root)
            self.assertIn('1 folder(s) with findings', text)
            self.assertIn(
                '"%s/camt_fehler": does not exist' % prefix, text)
            self.assertIn(
                '"%s/camt_fehler": does not exist' % prefix, run.history)
            self.assertEqual(
                (run.count_total, run.count_done, run.count_error),
                (5, 4, 1))

            # a file instead of the folder
            path = os.path.join(root, prefix, 'camt_fehler')
            with open(path, 'wb') as fp:
                fp.write(b'test')
            text, run = check(root)
            self.assertIn(
                '"%s/camt_fehler": is not a folder' % prefix, text)
            os.remove(path)
            os.mkdir(path)

            # not writable
            archive = os.path.join(root, prefix, 'camt_archiv')
            os.chmod(archive, 0o500)
            try:
                if not os.access(archive, os.W_OK):
                    text, run = check(root)
                    self.assertIn(
                        '"%s/camt_archiv": no access to write' % prefix,
                        text)
            finally:
                os.chmod(archive, 0o700)

            # staging on another device (simulated)
            def device(path):
                return 2 if path.endswith('pain_staging') else 1
            with patch.object(paths, 'device', side_effect=device):
                text, run = check(root)
            self.assertIn(
                '"%s/pain_staging": not on the same share' % prefix, text)

            # symbolic link to outside of the root
            with tempfile.TemporaryDirectory() as outside:
                os.rmdir(os.path.join(root, prefix, 'OUT_PAIN'))
                os.symlink(
                    outside, os.path.join(root, prefix, 'OUT_PAIN'))
                text, run = check(root)
                self.assertIn(
                    '"%s/OUT_PAIN": lies outside the root' % prefix, text)
                self.assertEqual(os.listdir(outside), [])

            # only the active directions are checked
            Directory.write([directory], {'pain_export': False})
            commit()
            os.remove(os.path.join(root, prefix, 'OUT_PAIN'))
            text, run = check(root)
            self.assertIn('all folders are ready', text)
            self.assertEqual(text.count(': ready'), 3)
            self.assertEqual(run.count_total, 3)

    @with_transaction()
    def test_check_directories_several(self):
        "S08 T7: one run per selected directory, one dialog for all"
        company1, company2, company3 = self.run_companies(3)
        prefix1, prefix2 = unique('Chk'), unique('Chk')
        directory1 = self.create_directory([company1], prefix1)
        directory2 = self.create_directory([company2, company3], prefix2)
        commit()
        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, prefix1))
            for name in FOLDERS.values():
                os.mkdir(os.path.join(root, prefix1, name))
            with banking_settings(roots=root, exchange='True'):
                result = self.check_wizard([directory1, directory2])
        run1, run2 = [Pool().get('banking.run')(r) for r in result['runs']]
        self.assertEqual(
            (run1.directory, run1.state), (directory1, 'done'))
        self.assertEqual(
            (run2.directory, run2.state), (directory2, 'error'))
        self.assertEqual(set(run2.companies), {company2, company3})
        paragraphs = result['result'].split('\n\n')
        # S11 (F7): the XSD folder once at the end
        self.assertEqual(len(paragraphs), 3)
        self.assertIn('no XSD check', paragraphs[2])
        self.assertIn('Directory %s": all folders are ready' % prefix1,
            paragraphs[0])
        self.assertIn('Directory %s": 5 folder(s) with findings' % prefix2,
            paragraphs[1])

    # T7a

    @with_transaction()
    def test_delete_rejected(self):
        "D7: no delete, also not for the administrator"
        pool = Pool()
        Directory = pool.get('banking.folder')
        company1, *_ = self.setup_companies()
        directory = self.create_directory([company1], 'Ges1')
        with self.assertRaises(AccessError) as cm:
            Directory.delete([directory])
        self.assertIn('not deleted but archived', str(cm.exception))
        user = create_user('admin1', [company1], [ADMIN])
        with as_user(user):
            with self.assertRaises(AccessError):
                Directory.delete([Directory(directory.id)])
        self.assertTrue(Directory.search([('id', '=', directory.id)]))

    @with_transaction()
    def test_relations(self):
        """F14: companies and bank accounts are removed through the
        directory only; the relations keep their history"""
        pool = Pool()
        Directory = pool.get('banking.folder')
        DirectoryCompany = pool.get('banking.folder-company.company')
        DirectoryBankAccount = pool.get('banking.folder-bank.account')
        company1, company2, account1, account2 = self.setup_companies()
        directory = self.create_directory(
            [company1, company2], 'Alle', bank_accounts=[account1, account2])
        relation, = DirectoryBankAccount.search([
                ('bank_account', '=', account2.id)])
        user = create_user('admin12', [company1, company2], [ADMIN])

        for actor in [None, user]:
            with self.subTest(user=actor), (
                    as_user(actor) if actor else contextlib.nullcontext()):
                with self.assertRaises(AccessError):
                    DirectoryBankAccount.delete([relation])
                with self.assertRaises(AccessError):
                    DirectoryCompany.create([{
                                'directory': directory.id,
                                'company': company1.id}])
                with self.assertRaises(AccessError):
                    DirectoryBankAccount.write([relation], {
                            'bank_account': account1.id})

        with as_user(user):
            Directory.write([Directory(directory.id)], {
                    'bank_accounts': [('remove', [account2.id])],
                    })
        self.assertEqual(directory.bank_accounts, (account1,))
        self.assertFalse(DirectoryBankAccount.search([
                    ('id', '=', relation.id)]))

        cursor = Transaction().connection.cursor()
        history = DirectoryBankAccount.__table_history__()
        cursor.execute(*history.select(
                history.id, history.bank_account,
                where=history.id == relation.id))
        rows = cursor.fetchall()
        # creation and removal (row without values)
        self.assertEqual(len(rows), 2)
        self.assertIn((relation.id, account2.id), rows)
        self.assertIn((relation.id, None), rows)

    @with_transaction()
    def test_archive_reactivate(self):
        "D7: archive with reason, free the folders, reactivate, history"
        pool = Pool()
        Directory = pool.get('banking.folder')
        company1, company2, *_ = self.setup_companies()
        directory = self.create_directory([company1], 'Ges1')
        user = create_user('admin1', [company1], [ADMIN])

        # without reason or confirmation
        for reason, confirm in [('', True), ('  ', True), ("Grund", False)]:
            with self.subTest(reason=reason, confirm=confirm):
                with self.assertRaises(UserError) as cm:
                    self.archive([directory], reason=reason, confirm=confirm)
                self.assertIn('enter a reason', str(cm.exception))
                self.assertTrue(directory.active)

        # the archive fields only through the buttons
        with as_user(user):
            for values in [{'active': False}, {'archive_reason': "x"}]:
                with self.subTest(values=values):
                    with self.assertRaises(AccessError):
                        Directory.write([Directory(directory.id)], values)

        with as_user(user):
            self.archive([Directory(directory.id)], reason=" Umzug ")
        directory = Directory(directory.id)
        self.assertFalse(directory.active)
        self.assertEqual(directory.archive_reason, "Umzug")
        self.assertEqual(directory.archived_by, user)
        self.assertIsNotNone(directory.archived_at)
        self.assertEqual(Directory.search([
                    ('companies', '=', company1.id)]), [])

        # the folders are free
        other = self.create_directory(
            [company2], 'Ges2', camt_path='Ges1/IN_CAMT')

        # reactivate with occupied folder is rejected
        with self.assertRaises(UserError) as cm:
            Directory.reactivate([directory])
        self.assertIn('of the active exchange folder', str(cm.exception))
        self.archive([other])

        Directory.reactivate([directory])
        directory = Directory(directory.id)
        self.assertTrue(directory.active)
        self.assertIsNone(directory.archived_at)
        self.assertIsNone(directory.archived_by)
        self.assertIsNone(directory.archive_reason)

        # history keeps creation, archive and reactivation
        cursor = Transaction().connection.cursor()
        history = Directory.__table_history__()
        cursor.execute(*history.select(
                history.active, history.archive_reason,
                where=history.id == directory.id,
                order_by=[Column(history, '__id').asc]))
        rows = cursor.fetchall()
        self.assertEqual(rows[0], (True, None))
        self.assertIn((False, "Umzug"), rows)
        self.assertEqual(rows[-1], (True, None))

    # S02.2

    @with_transaction()
    def test_no_pain_archive_path(self):
        "S02.2 (D9 (9)): pain_archive_path is removed"
        pool = Pool()
        Directory = pool.get('banking.folder')
        View = pool.get('ir.ui.view')
        Translation = pool.get('ir.translation')
        self.assertNotIn('pain_archive_path', Directory._fields)
        self.assertNotIn('pain_archive_path', Directory.fields_get())
        for view in View.search([('model', '=', 'banking.folder')]):
            self.assertNotIn('pain_archive_path', view.arch or '')
        self.assertFalse(Translation.search([
                    ('module', '=', 'account_banking_folder'),
                    ('name', 'like', '%pain_archive_path%'),
                    ]))
        po_file = os.path.join(
            os.path.dirname(__file__), '..', 'locale', 'de.po')
        with open(po_file, encoding='utf-8') as fp:
            self.assertNotIn('pain_archive_path', fp.read())

    @with_transaction()
    def test_copy_archived(self):
        """S02.2: the copy is archived with reason, folders free only after
        a change, active only with Reactivate"""
        pool = Pool()
        Directory = pool.get('banking.folder')
        company1, *_ = self.setup_companies()
        user = create_user('admin1', [company1], [ADMIN])
        active = self.create_directory([company1], 'Ges1')
        archived = self.create_directory(
            [company1], 'Alt', bank_accounts=[
                create_bank_account(company1.party, TEST_IBAN_3)])
        self.archive([archived], reason="Umzug")
        since = datetime.datetime(2000, 1, 1)
        Directory.write([active, archived], {'pain_export_since': since})

        for original in [active, archived]:
            with self.subTest(original=original.name), as_user(user):
                copy, = Directory.copy([Directory(original.id)])
            copy = Directory(copy.id)
            original = Directory(original.id)
            self.assertNotEqual(copy, original)
            self.assertFalse(copy.active)
            self.assertEqual(
                copy.archive_reason, "Copy of %s" % original.name)
            self.assertEqual(copy.archived_by, user)
            self.assertIsNotNone(copy.archived_at)
            self.assertGreater(copy.pain_export_since, since)
            self.assertEqual(copy.camt_path, original.camt_path)
            self.assertEqual(copy.companies, original.companies)
            # the original is unchanged
            self.assertEqual(original.pain_export_since, since)
        self.assertEqual(Directory.search([
                    ('companies', '=', company1.id)]), [active])

    def test_copy_reactivate(self):
        "S02.2: Reactivate of the copy (F-CONF-05), history of the copy"
        def setup():
            Directory = Pool().get('banking.folder')
            company1, *_ = self.setup_companies()
            original = self.create_directory([company1], 'Ges1')
            copy, = Directory.copy([original])
            return Directory, original, copy

        def unchanged():
            Directory, original, copy = setup()
            Directory.reactivate([copy])
        self.assertRejected(
            "copy with the folders of the original", unchanged,
            'of the active exchange folder')

        @with_transaction()
        def changed():
            Directory, original, copy = setup()
            # the archived copy can be changed, its folders are free
            values = directory_values([], 'Ges2')
            del values['name'], values['companies']
            Directory.write([copy], values)
            # a second generic directory of the company: with bank account
            account = create_bank_account(
                original.companies[0].party, TEST_IBAN_3)
            Directory.write([copy], {
                    'bank_accounts': [('add', [account.id])]})
            Directory.reactivate([copy])
            copy = Directory(copy.id)
            self.assertTrue(copy.active)
            self.assertIsNone(copy.archived_at)
            self.assertIsNone(copy.archived_by)
            self.assertIsNone(copy.archive_reason)

            cursor = Transaction().connection.cursor()
            history = Directory.__table_history__()
            cursor.execute(*history.select(
                    history.active, history.archive_reason,
                    where=history.id == copy.id,
                    order_by=[Column(history, '__id').asc]))
            rows = cursor.fetchall()
            self.assertEqual(rows[0], (False, "Copy of Directory Ges1"))
            self.assertEqual(rows[-1], (True, None))
        changed()

    # S08: run log banking.run

    def run_directory(self):
        "A committed directory of a new company for the recorder"
        company, = self.run_companies(1)
        directory = self.create_directory([company], unique('Run'))
        commit()
        return company, directory

    def record(self, *args, **kwargs):
        "Run.recording with logging captured"
        Run = Pool().get('banking.run')
        stack = contextlib.ExitStack()
        stack.enter_context(
            self.assertLogs('trytond.modules.account_banking_folder', 'INFO'))
        stack.enter_context(Run.recording(*args, **kwargs))
        return stack

    @with_transaction()
    def test_run_recorder(self):
        "S08 T2: run created, steps, counters, finish, trigger"
        pool = Pool()
        Run = pool.get('banking.run')
        User = pool.get('res.user')
        company, directory = self.run_directory()
        with tempfile.TemporaryDirectory() as root, \
                banking_settings(roots=root, exchange='True'):
            with self.assertLogs(LOGGER, 'INFO') as logs, \
                    Run.recording('camt', 'check_directories', 'list',
                        directory=directory) as recorder:
                recorder.count(total=3, done=1)
                recorder.step('file a imported')
                recorder.step('file b not ready', 'warning')
                recorder.step('file c broken', 'error')
                recorder.finish('3 file(s)')
            commit()
            run = Run(recorder.run_id)
            self.assertEqual(
                (run.direction, run.function, run.trigger, run.state),
                ('camt', 'check_directories', 'list', 'error'))
            self.assertEqual(run.directory, directory)
            self.assertEqual(list(run.companies), [company])
            self.assertEqual(run.user, User(Transaction().user))
            self.assertIn('List', run.trigger_text)
            self.assertIn('user %s' % run.user.rec_name, run.trigger_text)
            self.assertTrue(run.start <= run.end)
            self.assertEqual(run.summary, '3 file(s)')
            self.assertEqual(
                (run.count_total, run.count_done, run.count_warning,
                    run.count_error, run.count_recovered),
                (3, 1, 1, 1, 0))
            lines = run.history.splitlines()
            self.assertEqual(len(lines), 5)
            self.assertIn('Run started: List', lines[0])
            self.assertTrue(lines[1].endswith(' file a imported'))
            self.assertIn('[Warning] file b not ready', lines[2])
            self.assertIn('[Error] file c broken', lines[3])
            self.assertIn('Run finished: 3 file(s)', lines[4])
            self.assertTrue(any(
                    'WARNING' in o and 'file b not ready' in o
                    for o in logs.output))
            self.assertTrue(any(
                    'ERROR' in o and 'file c broken' in o
                    for o in logs.output))
            self.assertEqual(run.rec_name.split(' ')[0], 'List')

            # without finish and without error: Done; run without
            # directory and without company (L3)
            with self.record('pain', 'check_directories', 'cron_manual'):
                pass
            # a new snapshot shows the committed run (PostgreSQL)
            commit()
            run, = self.runs(None, direction='pain', state='done')[-1:]
            self.assertEqual(run.trigger, 'cron_manual')
            self.assertEqual(list(run.companies), [])
            self.assertIsNone(run.summary)
            self.assertEqual(len(run.history.splitlines()), 2)

            # the scheduler sets _cron: Cron, started automatically
            with Transaction().set_context(_cron='banking.run|test_cron'):
                with self.record('pain', 'check_directories',
                        'cron_manual', directory=directory):
                    pass
            commit()
            run, = self.runs(directory, direction='pain')
            self.assertEqual(run.trigger, 'cron')
            self.assertIn('cron banking.run|test_cron', run.trigger_text)

    @with_transaction()
    def test_run_rollback(self):
        "S08 T3: the run and its steps survive a rollback of the work"
        Run = Pool().get('banking.run')
        company, directory = self.run_directory()
        with tempfile.TemporaryDirectory() as root, \
                banking_settings(roots=root, exchange='True'):
            with self.assertLogs(LOGGER, 'INFO'):
                with Run.recording('camt', 'check_directories', 'list',
                        directory=directory) as recorder:
                    recorder.step('step 1')
                    recorder.step('step 2', 'error')
                    run_id = recorder.run_id
                    Transaction().rollback()
            Transaction().rollback()
            Transaction().cache.clear()
            run = Run(run_id)
            self.assertEqual(run.state, 'error')
            self.assertEqual(run.count_error, 1)
            self.assertIn('step 1', run.history)
            self.assertIn('step 2', run.history)
            self.assertTrue(run.end)

    @with_transaction()
    def test_run_aborted(self):
        "S08 T4: unexpected error: Aborted, last step, error raised again"
        Run = Pool().get('banking.run')
        company, directory = self.run_directory()
        with tempfile.TemporaryDirectory() as root, \
                banking_settings(roots=root, exchange='True'):
            with self.assertRaises(ZeroDivisionError):
                with self.record('camt', 'check_directories', 'list',
                        directory=directory):
                    1 / 0
            Transaction().rollback()
            Transaction().cache.clear()
            run, = self.runs(directory)
            self.assertEqual(run.state, 'aborted')
            self.assertTrue(run.end)
            last = run.history.splitlines()[-1]
            self.assertIn(
                '[Error] Run aborted by an unexpected error: '
                'ZeroDivisionError', last)
            self.assertIn('ZeroDivisionError', run.summary)

            # refused (D6, used by S03 and S05)
            with self.record('pain', 'check_directories', 'list',
                    directory=directory):
                pass
            with self.assertLogs(LOGGER, 'INFO'):
                with Run.recording('pain', 'check_directories', 'list',
                        directory=directory) as recorder:
                    recorder.refuse('already running')
                    recorder.finish('ignored')
            commit()
            run = Run(recorder.run_id)
            self.assertEqual(run.state, 'refused')
            self.assertEqual(run.summary, 'already running')
            self.assertIn('Run refused: already running', run.history)
            self.assertNotIn('ignored', run.history)

    @with_transaction()
    def test_run_locked(self):
        """S08 T5: no create, write, delete, copy from outside; no delete
        by root"""
        pool = Pool()
        Run = pool.get('banking.run')
        RunCompany = pool.get('banking.run-company.company')
        company, directory = self.run_directory()
        with tempfile.TemporaryDirectory() as root, \
                banking_settings(roots=root, exchange='True'):
            with self.record('camt', 'check_directories', 'list',
                    directory=directory):
                pass
        commit()
        run, = self.runs(directory)
        relation, = RunCompany.search([('run', '=', run.id)])
        user = create_user(unique('admin'), [company], [ADMIN])
        values = {
            'direction': 'camt', 'function': 'check_directories',
            'trigger': 'list', 'start': datetime.datetime.now(),
            }
        with as_user(user):
            for check, action in [
                    ("create", lambda: Run.create([values])),
                    ("write", lambda: Run.write(
                            [Run(run.id)], {'summary': 'x'})),
                    ("delete", lambda: Run.delete([Run(run.id)])),
                    ("copy", lambda: Run.copy([Run(run.id)])),
                    ("relation create", lambda: RunCompany.create([{
                                    'run': run.id,
                                    'company': company.id}])),
                    ("relation delete", lambda: RunCompany.delete(
                            [RunCompany(relation.id)])),
                    ]:
                with self.subTest(check=check):
                    with self.assertRaises(AccessError):
                        action()
        # R-RUN-01 also for root, R-RUN-04 also internal
        with Transaction().set_user(0):
            with self.assertRaises(AccessError) as cm:
                Run.delete([run])
            self.assertIn('never deleted', str(cm.exception))
            with self.assertRaises(AccessError):
                RunCompany.delete([relation])
            with self.assertRaises(AccessError):
                Run.copy([run])
        # R-RUN-03: internal only the fields of the recorder
        with self.assertRaises(AccessError) as cm:
            Run.write([run], {'direction': 'pain'})
        self.assertIn('Direction', str(cm.exception))
        Run.write([run], {'summary': 'internal'})
        self.assertEqual(Run(run.id).summary, 'internal')
        self.assertTrue(Run.search([('id', '=', run.id)]))

    @with_transaction()
    def test_run_access(self):
        """S08 T6: read only for accounting administration, statement and
        payment; record rule companies of the user or no company"""
        pool = Pool()
        Run = pool.get('banking.run')
        company1, company2 = self.run_companies(2)
        now = datetime.datetime.now()

        def create(companies):
            # created like the recorder: internal, without access check
            with Transaction().set_user(0):
                run, = Run.create([{
                            'direction': 'directories',
                            'function': 'check_directories',
                            'trigger': 'button',
                            'start': now,
                            'companies': [
                                ('add', [c.id for c in companies])],
                            }])
            return run
        run1 = create([company1])
        run2 = create([company2])
        run12 = create([company1, company2])
        run0 = create([])
        ids = [r.id for r in [run1, run2, run12, run0]]
        for groups, read in [
                ([ADMIN], True),
                (['account_statement.group_statement'], True),
                (['account_payment.group_payment'], True),
                (['account.group_account'], False),
                ([], False),
                ]:
            user = create_user(
                unique('user'), [company1], groups or [])
            with self.subTest(groups=groups), as_user(user):
                if read:
                    self.assertEqual(
                        set(Run.search([('id', 'in', ids)])),
                        {run1, run12, run0})
                    with self.assertRaises(AccessError):
                        Run.write([Run(run1.id)], {'summary': 'x'})
                    with self.assertRaises(AccessError):
                        Run.delete([Run(run1.id)])
                else:
                    with self.assertRaises(AccessError):
                        Run.search([])

    @with_transaction()
    def test_run_display_mode(self):
        """S08 T8: exchange off or invalid root: no run, message, no file
        touched, button invisible"""
        pool = Pool()
        Run = pool.get('banking.run')
        Directory = pool.get('banking.folder')
        company, directory = self.run_directory()
        invisible = Directory._buttons['check_directories']['invisible']

        def button_invisible(record):
            return PYSONDecoder({
                    'active': record.active,
                    'exchange_enabled': record.exchange_enabled,
                    }).decode(PYSONEncoder().encode(invisible))

        with tempfile.TemporaryDirectory() as root:
            os.mkdir(os.path.join(root, 'IN_CAMT'))
            before = snapshot(root)
            count = Run.search_count([])
            for settings, reason in [
                    ({'roots': root, 'exchange': None}, 'switched off'),
                    ({'roots': root, 'exchange': 'False'}, 'switched off'),
                    ({'roots': None, 'exchange': 'True'}, 'not configured'),
                    ({'roots': 'relativ', 'exchange': 'True'},
                        'not an absolute path'),
                    ({'roots': '%s\n%s' % (root, root), 'exchange': 'True'},
                        '2 roots'),
                    ]:
                with self.subTest(settings=settings), \
                        banking_settings(**settings):
                    for action in [
                            lambda: Run.recording(
                                'camt', 'check_directories', 'list',
                                directory=directory).__enter__(),
                            lambda: Directory.check_folders([directory]),
                            lambda: Directory.check_directories(
                                [directory]),
                            lambda: self.check_wizard([directory]),
                            ]:
                        with self.assertRaises(UserError) as cm:
                            action()
                        self.assertIn(reason, str(cm.exception))
                    record = Directory(directory.id)
                    self.assertFalse(record.exchange_enabled)
                    self.assertIn(reason, record.exchange_notice)
                    self.assertTrue(button_invisible(record))
            commit()
            self.assertEqual(Run.search_count([]), count)
            self.assertEqual(snapshot(root), before)

            with banking_settings(roots=root, exchange='True'):
                record = Directory(directory.id)
                self.assertTrue(record.exchange_enabled)
                self.assertIsNone(record.exchange_notice)
                self.assertFalse(button_invisible(record))

    @with_transaction()
    def test_run_recovery(self):
        """S08 T9 (F8), S08.1: runs of Check Folders left running for
        more than CHECK_RECOVERY_AGE are aborted by the next check, noted as
        recovery; younger runs, other directions and other directories stay;
        camt/pain with recover=False only after recover_runs()"""
        pool = Pool()
        Run = pool.get('banking.run')
        company, directory = self.run_directory()
        other_company, other = self.run_directory()
        now = datetime.datetime.now()
        earlier = now - datetime.timedelta(hours=1)

        def stale(direction, directory, start=None):
            with Transaction().set_user(0):
                run, = Run.create([{
                            'direction': direction,
                            'function': 'check_directories',
                            'trigger': 'button',
                            'directory': directory.id,
                            'start': start or earlier,
                            'history': 'started',
                            }])
            return run
        old = stale('directories', directory)
        # just over the delay: aborted; under the delay: a check that may
        # still run at the same time (S08.1)
        over = stale('directories', directory,
            now - CHECK_RECOVERY_AGE - datetime.timedelta(seconds=30))
        young = stale('directories', directory,
            now - datetime.timedelta(minutes=5))
        old_camt = stale('camt', directory)
        young_camt = stale('camt', directory,
            now - datetime.timedelta(minutes=1))
        old_other = stale('directories', other)
        commit()
        with tempfile.TemporaryDirectory() as root, \
                banking_settings(roots=root, exchange='True'):
            result = self.check_wizard([directory])
        run, = [Run(r) for r in result['runs']]
        old, over, young, old_camt, old_other = Run.browse(
            [old, over, young, old_camt, old_other])
        self.assertEqual(old.state, 'aborted')
        self.assertEqual(over.state, 'aborted')
        self.assertIn('continued in run %s' % run.id, over.summary)
        # younger than the delay: unchanged
        self.assertEqual(young.state, 'running')
        self.assertEqual(young.history, 'started')
        self.assertIsNone(young.summary)
        self.assertEqual(
            old.summary,
            'Not finished (server abort), continued in run %s' % run.id)
        self.assertTrue(old.history.startswith('started\n'))
        self.assertIn('continued in run %s' % run.id, old.history)
        self.assertEqual(run.count_recovered, 2)
        self.assertNotIn('Run %s of' % young.id, run.history)
        self.assertIn(
            '[Recovery] Run %s of %s was not finished' % (
                old.id, earlier.replace(microsecond=0)), run.history)
        # other direction, other directory: unchanged
        self.assertEqual(old_camt.state, 'running')
        self.assertEqual(old_other.state, 'running')

        # recover=False: the caller completes them after the lock (D6),
        # without delay (also the young camt run)
        with tempfile.TemporaryDirectory() as root, \
                banking_settings(roots=root, exchange='True'):
            with self.assertLogs(LOGGER, 'INFO'):
                with Run.recording('camt', 'check_directories', 'list',
                        directory=directory, recover=False) as recorder:
                    commit()
                    self.assertEqual(Run(old_camt.id).state, 'running')
                    self.assertEqual(
                        recorder.recover_runs(),
                        [old_camt.id, young_camt.id])
        commit()
        self.assertEqual(Run(old_camt.id).state, 'aborted')
        self.assertEqual(Run(young_camt.id).state, 'aborted')
        self.assertEqual(Run(recorder.run_id).count_recovered, 2)
        self.assertEqual(Run(old_other.id).state, 'running')
        self.assertEqual(Run(young.id).state, 'running')

    # S08.2: Acknowledge and open errors

    def new_run(self, directory, state, start, direction='directories',
            function='check_directories', companies=None):
        "A run created like the recorder (internal)"
        Run = Pool().get('banking.run')
        if companies is None:
            companies = list(directory.companies) if directory else []
        with Transaction().set_user(0):
            run, = Run.create([{
                        'direction': direction,
                        'function': function,
                        'trigger': 'button',
                        'directory': directory.id if directory else None,
                        'start': start,
                        'end': start,
                        'state': state,
                        'summary': "Result %s" % state,
                        'history': 'step 1\nstep 2',
                        'companies': [('add', [c.id for c in companies])],
                        }])
        return run

    def acknowledge(self, runs, note="Befund geprüft, Ordner angelegt"):
        "Dialog Acknowledge for the runs"
        Acknowledge = Pool().get('banking.run.acknowledge', type='wizard')
        session_id, _, _ = Acknowledge.create()
        wizard = Acknowledge(session_id)
        with Transaction().set_context(
                active_model='banking.run', active_id=runs[0].id,
                active_ids=[r.id for r in runs]):
            defaults = wizard.default_start(None)
            self.assertEqual(defaults['runs'], [r.id for r in runs])
            wizard.start.note = note
            with self.assertLogs(LOGGER, 'INFO'):
                self.assertEqual(wizard.transition_acknowledge(), 'end')

    @with_transaction()
    def test_run_acknowledge(self):
        """S08.2: Acknowledge sets the three fields once; steps, state and
        result unchanged; only runs with errors; note required; the fields
        not writable otherwise"""
        pool = Pool()
        Run = pool.get('banking.run')
        User = pool.get('res.user')
        company, = self.run_companies(1)
        directory = self.create_directory([company], unique('Ack'))
        now = datetime.datetime.now()
        run = self.new_run(directory, 'error', now)
        aborted = self.new_run(directory, 'aborted', now)
        done = self.new_run(directory, 'done', now)
        invisible = Run._buttons['acknowledge']['invisible']

        def button_invisible(record):
            return PYSONDecoder({
                    'state': record.state,
                    'acknowledged_at': record.acknowledged_at,
                    }).decode(PYSONEncoder().encode(invisible))
        self.assertFalse(button_invisible(run))
        self.assertFalse(button_invisible(aborted))
        self.assertTrue(button_invisible(done))

        before = (run.history, run.state, run.summary, run.end)
        self.acknowledge([run])
        run = Run(run.id)
        self.assertIsNotNone(run.acknowledged_at)
        self.assertEqual(run.acknowledged_by, User(Transaction().user))
        self.assertEqual(
            run.acknowledge_note, "Befund geprüft, Ordner angelegt")
        self.assertTrue(run.acknowledged)
        self.assertTrue(button_invisible(run))
        self.assertEqual(
            (run.history, run.state, run.summary, run.end), before)
        self.assertIn(run, Run.search([('acknowledged', '=', True)]))
        self.assertNotIn(run, Run.search([('acknowledged', '=', False)]))

        # only once, not for Done, not without note
        for check, runs, note, expected in [
                ("again", [run], "zweite", 'already acknowledged'),
                ("done", [done], "x", 'only runs with errors'),
                ("mixed", [aborted, done], "x", 'only runs with errors'),
                ("no note", [aborted], "  ", 'enter a note'),
                ]:
            with self.subTest(check=check):
                with self.assertRaises(UserError) as cm:
                    self.acknowledge(runs, note=note)
                self.assertIn(expected, str(cm.exception))
        self.assertIsNone(Run(aborted.id).acknowledged_at)
        self.assertIsNone(Run(done.id).acknowledged_at)
        self.assertEqual(
            Run(run.id).acknowledge_note, "Befund geprüft, Ordner angelegt")
        # the button checks too
        with self.assertRaises(UserError):
            Run.acknowledge([done])

        # several marked runs at once
        other = self.new_run(directory, 'error', now)
        self.acknowledge([aborted, other], note="beide erledigt")
        self.assertEqual(
            {r.acknowledge_note for r in Run.browse([aborted, other])},
            {"beide erledigt"})

        # the fields only through Acknowledge (R-RUN-02, -03)
        fresh = self.new_run(directory, 'error', now)
        values = {
            'acknowledged_at': now, 'acknowledged_by': Transaction().user,
            'acknowledge_note': 'direkt'}
        user = create_user(unique('admin'), [company], [ADMIN])
        with as_user(user):
            with self.assertRaises(AccessError):
                Run.write([Run(fresh.id)], values)
        with Transaction().set_user(0):
            with self.assertRaises(AccessError):
                Run.write([fresh], values)
            ack = {'_banking_run_acknowledge': True}
            with Transaction().set_context(**ack):
                # once only, and nothing else
                with self.assertRaises(AccessError) as cm:
                    Run.write([run], values)
                self.assertIn('only once', str(cm.exception))
                with self.assertRaises(AccessError):
                    Run.write([fresh], dict(values, summary='x'))
            # R-RUN-01, -04 unchanged
            with self.assertRaises(AccessError):
                Run.delete([run])
            with self.assertRaises(AccessError):
                Run.copy([run])
        self.assertIsNone(Run(fresh.id).acknowledged_at)

    @with_transaction()
    def test_run_acknowledge_rights(self):
        """S08.2: administration acknowledges all runs, statement camt,
        payment pain; others refused"""
        pool = Pool()
        Run = pool.get('banking.run')
        company, = self.run_companies(1)
        directory = self.create_directory([company], unique('Ack'))
        now = datetime.datetime.now()
        for groups, allowed in [
                ([ADMIN], {'camt', 'pain', 'directories'}),
                (['account_statement.group_statement'], {'camt'}),
                (['account_payment.group_payment'], {'pain'}),
                (['account.group_account'], set()),
                ]:
            user = create_user(unique('user'), [company], groups)
            for direction in ['camt', 'pain', 'directories']:
                run = self.new_run(directory, 'error', now,
                    direction=direction)
                with self.subTest(groups=groups, direction=direction):
                    with as_user(user):
                        if direction in allowed:
                            self.acknowledge([Run(run.id)])
                        else:
                            with self.assertRaises(AccessError):
                                self.acknowledge([Run(run.id)])
                    self.assertEqual(
                        bool(Run(run.id).acknowledged_at),
                        direction in allowed)

    @with_transaction()
    def test_run_open_errors(self):
        """S08.2: tab Open Errors – latest run of directory, direction and
        function with errors or aborted, not acknowledged"""
        pool = Pool()
        Run = pool.get('banking.run')
        company1, company2 = self.run_companies(2)
        directory1 = self.create_directory([company1], unique('Open'))
        directory2 = self.create_directory([company2], unique('Open'))
        start = datetime.datetime.now() - datetime.timedelta(hours=1)
        minute = datetime.timedelta(minutes=1)
        created = []

        def run(directory, state, offset, **kwargs):
            record = self.new_run(
                directory, state, start + offset * minute, **kwargs)
            created.append(record)
            return record

        def open_errors():
            ids = [r.id for r in created]
            found = set(Run.search([
                        ('id', 'in', ids), ('is_open_error', '=', True)]))
            # getter and searcher agree, also the negation
            self.assertEqual(
                {r for r in Run.browse(ids) if r.is_open_error}, found)
            self.assertEqual(
                set(Run.search([
                            ('id', 'in', ids),
                            ('is_open_error', '=', False)])),
                set(Run.browse(ids)) - found)
            return found

        selection = Run.function.selection + [
            ('test_function', "Test Function")]
        with patch.object(Run.function, 'selection', selection):
            error = run(directory1, 'error', 0)
            self.assertEqual(open_errors(), {error})
            # other directory, direction, function: no change
            run(directory2, 'done', 1)
            run(directory1, 'done', 2, direction='camt')
            run(directory1, 'done', 3, function='test_function')
            # without directory: a combination of its own
            none_error = run(None, 'aborted', 4)
            self.assertEqual(open_errors(), {error, none_error})
            run(None, 'done', 5)
            self.assertEqual(open_errors(), {error})
            # a later run of the same combination without error
            run(directory1, 'done', 6)
            self.assertEqual(open_errors(), set())
            # a later aborted run is open until it is acknowledged
            aborted = run(directory1, 'aborted', 7)
            camt_error = run(directory1, 'error', 8, direction='camt')
            self.assertEqual(open_errors(), {aborted, camt_error})
            self.acknowledge([Run(aborted.id)])
            self.assertEqual(open_errors(), {camt_error})
            # the same start: the higher id is the latest
            same = run(directory2, 'error', 9)
            run(directory2, 'done', 9)
            self.assertNotIn(same, open_errors())
            # S08.2 (4): a later refused or running run does not hide it
            refused_error = run(directory2, 'error', 10)
            run(directory2, 'refused', 11)
            run(directory2, 'running', 12)
            self.assertEqual(open_errors(), {camt_error, refused_error})
            # only a later finished run does
            run(directory2, 'aborted', 13)
            self.assertNotIn(refused_error, open_errors())


del ModuleTestCase
