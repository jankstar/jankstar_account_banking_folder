# This file is part of the account_de_sfirm module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
import contextlib
import datetime
import os
import tempfile
from unittest.mock import patch

from sql import Column

from trytond import config
from trytond.exceptions import UserError
from trytond.model.exceptions import AccessError
from trytond.modules.account_de_sfirm.core import config as sfirm_config
from trytond.modules.account_de_sfirm.core import paths
from trytond.modules.company.tests import (
    CompanyTestMixin, create_company, set_company)
from trytond.pool import Pool
from trytond.tests.test_tryton import ModuleTestCase, with_transaction
from trytond.transaction import Transaction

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
def sfirm_settings(**values):
    """Set values of [account_de_sfirm] for the block and restore them
    afterwards; None clears a value (an empty value counts as missing)"""
    section = sfirm_config.SECTION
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


def create_user(login, companies, groups):
    pool = Pool()
    User = pool.get('res.user')
    ModelData = pool.get('ir.model.data')
    user, = User.create([{
                'name': login,
                'login': login,
                'companies': [('add', [c.id for c in companies])],
                'company': companies[0].id,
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


ADMIN = 'account.group_account_admin'


class AccountDeSfirmTestCase(CompanyTestMixin, ModuleTestCase):
    "Test Account DE SFirm module"
    module = 'account_de_sfirm'
    extras = ['account_statement_rule']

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
        Directory = Pool().get('sfirm.directory')
        directory, = Directory.create([
                directory_values(companies, prefix, **values)])
        return directory

    def archive(self, directories, reason="Test archive", confirm=True):
        pool = Pool()
        Archive = pool.get('sfirm.directory.archive', type='wizard')
        session_id, _, _ = Archive.create()
        wizard = Archive(session_id)
        with Transaction().set_context(
                active_model='sfirm.directory',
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
            with self.subTest(value=value), sfirm_settings(roots=value):
                with self.assertRaises(UserError) as cm:
                    sfirm_config.root()
                self.assertIn(message, str(cm.exception))
        for value in ['/mnt/FiBu_Banking', 'C:\\FiBu_Banking',
                '\\\\Server\\FiBu_Banking']:
            with self.subTest(value=value), sfirm_settings(roots=value):
                self.assertEqual(sfirm_config.root(), value)

    @with_transaction()
    def test_config_exchange(self):
        "exchange: missing = off, False, True, invalid"
        for value, expected in [
                (None, False), ('False', False), ('0', False),
                ('True', True), ('yes', True)]:
            with self.subTest(value=value), sfirm_settings(exchange=value):
                self.assertEqual(sfirm_config.exchange_enabled(), expected)
        with sfirm_settings(exchange='vielleicht'):
            with self.assertRaises(UserError) as cm:
                sfirm_config.exchange_enabled()
            self.assertIn('vielleicht', str(cm.exception))

        with tempfile.TemporaryDirectory() as root:
            with sfirm_settings(roots=root, exchange=None):
                with self.assertRaises(UserError) as cm:
                    sfirm_config.check_access()
                self.assertIn('switched off', str(cm.exception))
            with sfirm_settings(roots=None, exchange='True'):
                with self.assertRaises(UserError) as cm:
                    sfirm_config.check_access()
                self.assertIn('not configured', str(cm.exception))
            with sfirm_settings(roots=root, exchange='True'):
                self.assertEqual(sfirm_config.check_access(), root)

    @with_transaction()
    def test_config_display(self):
        "Function fields root and exchange_enabled"
        company1, *_ = self.setup_companies()
        with set_company(company1):
            directory = self.create_directory([company1], 'Ges1')
        with sfirm_settings(roots=None, exchange=None):
            directory = directory.__class__(directory.id)
            self.assertEqual(directory.root, 'not configured')
            self.assertFalse(directory.exchange_enabled)
        with sfirm_settings(roots='/mnt/FiBu_Banking', exchange='True'):
            directory = directory.__class__(directory.id)
            self.assertEqual(directory.root, '/mnt/FiBu_Banking')
            self.assertTrue(directory.exchange_enabled)
        with sfirm_settings(exchange='vielleicht'):
            directory = directory.__class__(directory.id)
            self.assertFalse(directory.exchange_enabled)

    # T3

    @with_transaction()
    def test_directory_defaults(self):
        "Defaults and conversion of backslashes"
        pool = Pool()
        Directory = pool.get('sfirm.directory')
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
            Directory = Pool().get('sfirm.directory')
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
                    'of the active exchange directory'),
                ("F-CONF-05 other nested",
                    {'first': {'companies': ['company2'], 'prefix': 'Ges2',
                            'pain_staging_path': 'Ges1/OUT_PAIN/tmp'}},
                    'of the active exchange directory'),
                ("F-CONF-05 other parent folder",
                    {'first': {'companies': ['company2'], 'prefix': 'Ges2',
                            'camt_error_path': 'GES1'}},
                    'of the active exchange directory'),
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
                    'is already in the active exchange directory'),
                ("F-CONF-06 bank account of other company (domain)",
                    {'bank_accounts': ['account2']},
                    'not valid according to its domain'),
                ("required camt path", {'camt_path': None}, None),
                ("required staging path", {'pain_staging_path': None}, None),
                ("required since", {'pain_export_since': None}, None),
                ("no direction",
                    {'camt_import': False, 'pain_export': False},
                    'must import statements or submit payments'),
                ("negative minimum age", {'camt_min_age': -1},
                    'must not be negative'),
                ("no company", {'companies': []}, None),
                ]:
            values = dict(values)
            if 'first' in values:
                values['first'] = dict(values['first'])
            if values.get('companies') == []:
                def action(values=values):
                    Directory = Pool().get('sfirm.directory')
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
        Directory = pool.get('sfirm.directory')
        company1, company2, account1, account2 = self.setup_companies()
        directory1 = self.create_directory([company1], 'Ges1')
        directory2 = self.create_directory([company2], 'Ges2')
        # a directory for a bank account in addition to the generic one
        directory3 = self.create_directory(
            [company1], 'Ges1_Konto', bank_accounts=[account1])
        self.assertEqual(
            Directory.search([], order=[('id', 'ASC')]),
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
            "same camt_path", action, 'of the active exchange directory')

    def test_bank_account_company_removed(self):
        "F-CONF-06: removing the company of a bank account is rejected"
        def action():
            Directory = Pool().get('sfirm.directory')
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
            Directory = Pool().get('sfirm.directory')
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
        Directory = pool.get('sfirm.directory')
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
        Directory = pool.get('sfirm.directory')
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

    # T7

    @with_transaction()
    def test_check_directories(self):
        "F-CONF-08, -09: findings; nothing created, written or deleted"
        pool = Pool()
        Directory = pool.get('sfirm.directory')
        company1, *_ = self.setup_companies()
        directory = self.create_directory([company1], 'Ges1')
        transaction = Transaction()

        def check(root):
            del transaction.user_notifications[:]
            before = snapshot(root)
            with sfirm_settings(roots=root, exchange='True'):
                Directory.check_directories([directory])
            self.assertEqual(snapshot(root), before)
            notification, = transaction.user_notifications
            # stored as at the commit (Char fields without new lines)
            notification.save()
            self.assertNotIn('\n', notification.description)
            return notification

        with tempfile.TemporaryDirectory() as root:
            # without root or with exchange off nothing is checked
            with sfirm_settings(roots=None, exchange='True'):
                with self.assertRaises(UserError):
                    Directory.check_directories([directory])
            with sfirm_settings(roots=root, exchange='False'):
                with self.assertRaises(UserError) as cm:
                    Directory.check_directories([directory])
                self.assertIn('switched off', str(cm.exception))

            # nothing exists: every folder is missing, none is created
            notification = check(root)
            self.assertEqual(notification.icon, 'tryton-warning')
            self.assertIn('5 folder(s) with findings', notification.label)
            self.assertEqual(
                notification.description.count('does not exist'), 5)
            self.assertEqual(os.listdir(root), [])

            os.mkdir(os.path.join(root, 'Ges1'))
            for name in ['IN_CAMT', 'camt_archiv', 'camt_fehler',
                    'OUT_PAIN', 'pain_staging']:
                os.mkdir(os.path.join(root, 'Ges1', name))
            notification = check(root)
            self.assertEqual(notification.icon, 'tryton-info')
            self.assertIn('all folders are ready', notification.label)
            self.assertEqual(notification.description.count('ready'), 5)

            # one folder missing
            os.rmdir(os.path.join(root, 'Ges1', 'camt_fehler'))
            notification = check(root)
            self.assertIn('1 folder(s) with findings', notification.label)
            self.assertIn(
                '"Ges1/camt_fehler": does not exist',
                notification.description)

            # a file instead of the folder
            with open(os.path.join(root, 'Ges1', 'camt_fehler'), 'wb') as fp:
                fp.write(b'test')
            notification = check(root)
            self.assertIn(
                '"Ges1/camt_fehler": is not a folder',
                notification.description)
            os.remove(os.path.join(root, 'Ges1', 'camt_fehler'))
            os.mkdir(os.path.join(root, 'Ges1', 'camt_fehler'))

            # not writable
            archive = os.path.join(root, 'Ges1', 'camt_archiv')
            os.chmod(archive, 0o500)
            try:
                if not os.access(archive, os.W_OK):
                    notification = check(root)
                    self.assertIn(
                        '"Ges1/camt_archiv": no access to write',
                        notification.description)
            finally:
                os.chmod(archive, 0o700)

            # staging on another device (simulated)
            def device(path):
                return 2 if path.endswith('pain_staging') else 1
            with patch.object(paths, 'device', side_effect=device):
                notification = check(root)
            self.assertIn(
                '"Ges1/pain_staging": not on the same share',
                notification.description)

            # symbolic link to outside of the root
            with tempfile.TemporaryDirectory() as outside:
                os.rmdir(os.path.join(root, 'Ges1', 'OUT_PAIN'))
                os.symlink(outside, os.path.join(root, 'Ges1', 'OUT_PAIN'))
                notification = check(root)
                self.assertIn(
                    '"Ges1/OUT_PAIN": lies outside the root',
                    notification.description)
                self.assertEqual(os.listdir(outside), [])

            # only the active directions are checked
            Directory.write([directory], {'pain_export': False})
            os.remove(os.path.join(root, 'Ges1', 'OUT_PAIN'))
            notification = check(root)
            self.assertIn('all folders are ready', notification.label)
            self.assertEqual(notification.description.count('ready'), 3)

    # T7a

    @with_transaction()
    def test_delete_rejected(self):
        "D7: no delete, also not for the administrator"
        pool = Pool()
        Directory = pool.get('sfirm.directory')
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
        Directory = pool.get('sfirm.directory')
        DirectoryCompany = pool.get('sfirm.directory-company.company')
        DirectoryBankAccount = pool.get('sfirm.directory-bank.account')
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
        Directory = pool.get('sfirm.directory')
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
        self.assertEqual(Directory.search([]), [])

        # the folders are free
        other = self.create_directory(
            [company2], 'Ges2', camt_path='Ges1/IN_CAMT')

        # reactivate with occupied folder is rejected
        with self.assertRaises(UserError) as cm:
            Directory.reactivate([directory])
        self.assertIn('of the active exchange directory', str(cm.exception))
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
        Directory = pool.get('sfirm.directory')
        View = pool.get('ir.ui.view')
        Translation = pool.get('ir.translation')
        self.assertNotIn('pain_archive_path', Directory._fields)
        self.assertNotIn('pain_archive_path', Directory.fields_get())
        for view in View.search([('model', '=', 'sfirm.directory')]):
            self.assertNotIn('pain_archive_path', view.arch or '')
        self.assertFalse(Translation.search([
                    ('module', '=', 'account_de_sfirm'),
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
        Directory = pool.get('sfirm.directory')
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
        self.assertEqual(Directory.search([]), [active])

    def test_copy_reactivate(self):
        "S02.2: Reactivate of the copy (F-CONF-05), history of the copy"
        def setup():
            Directory = Pool().get('sfirm.directory')
            company1, *_ = self.setup_companies()
            original = self.create_directory([company1], 'Ges1')
            copy, = Directory.copy([original])
            return Directory, original, copy

        def unchanged():
            Directory, original, copy = setup()
            Directory.reactivate([copy])
        self.assertRejected(
            "copy with the folders of the original", unchanged,
            'of the active exchange directory')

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


del ModuleTestCase
