# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Rights of the wizards called like the client (working paper S15 ch. 7):
RPC.convert as in the dispatcher, so Wizard.execute runs without access
check; mixed into AccountBankingFolderTestCase. Folders only in temporary
directories, invented test data only."""
import os
import tempfile

from trytond.exceptions import UserError
from trytond.model.exceptions import AccessError
from trytond.modules.account_banking_folder.tasks import exchange
from trytond.modules.account_banking_folder.tests import camt_data
from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction
from trytond.transaction import Transaction

LOGGER = 'trytond.modules.account_banking_folder'
ADMIN = 'account.group_account_admin'
STATEMENT = 'account_statement.group_statement'
PAYMENT = 'account_payment.group_payment'
ACCOUNT = 'account.group_account'
EXCHANGE = ('banking.exchange.run', 'run', 'wizard_exchange_run')
FETCH = ('banking.statement.file.collect', 'collect',
    'wizard_camt_file_collect_menu')
PREPARE = ('banking.payment.file.collect', 'collect',
    'wizard_pain_file_collect_menu')


def client_rpc(user, name, method, *args, type='wizard', **context):
    """Call of a method of a wizard or a model (type) by the client
    (protocols/dispatcher.py)"""
    pool = Pool()
    User = pool.get('res.user')
    Model = pool.get(name, type=type)
    rpc = Model.__rpc__[method]
    transaction = Transaction()
    with transaction.set_user(user.id):
        context = dict(User.get_preferences(context_only=True), **context)
        args, kwargs, context, _ = rpc.convert(Model, *args, context)
        with transaction.set_context(context):
            return rpc.result(getattr(Model, method)(*args, **kwargs))


def client_wizard(user, wizard, values=None, records=None):
    """The wizard from its menu entry, with records from the list, like the
    client: start, button, end; returns the defaults of the dialog"""
    name, button, xml_id = wizard
    action_id = Pool().get('ir.model.data').get_id(
        'account_banking_folder', xml_id)
    context = {'action_id': action_id}
    if records:
        context.update(
            active_model=records[0].__name__, active_id=records[0].id,
            active_ids=[r.id for r in records])
    session_id, start, _ = client_rpc(user, name, 'create', **context)
    result = client_rpc(
        user, name, 'execute', session_id, {}, start, **context)
    defaults = result['view']['defaults'] if 'view' in result else {}
    if button:
        client_rpc(
            user, name, 'execute', session_id,
            {start: values or {}}, button, **context)
    client_rpc(user, name, 'delete', session_id, **context)
    return defaults


def checked_wizard(user, wizard, values=None):
    "The same wizard with access check"
    from .test_module import as_user, wizard_rpc
    name, button, xml_id = wizard
    action_id = Pool().get('ir.model.data').get_id(
        'account_banking_folder', xml_id)
    with as_user(user), Transaction().set_context(action_id=action_id):
        views, _, _ = wizard_rpc(name, button=button, values=values)
    return views[0]['defaults']


class WizardRightsTestMixin:
    "Tests of block S15"

    def rights_folders(self, root):
        """Two companies with an exchange folder each for both directions
        and the folders on disk; committed"""
        from .test_module import commit, unique
        companies = self.run_companies(2)
        directories = []
        for company in companies:
            directory = self.create_directory(
                [company], unique('Rights'), camt_import=True,
                pain_export=True)
            for name in ['camt_path', 'camt_archive_path', 'camt_error_path',
                    'pain_path', 'pain_staging_path']:
                os.makedirs(self.folder(root, directory, name))
            directories.append(directory)
        commit()
        return companies, directories

    def rights_user(self, companies, groups, administrator=False, **values):
        from .test_module import commit, create_user, unique
        user = create_user(
            unique('rights'), companies, groups, administrator=administrator)
        if values:
            Pool().get('res.user').write([user], values)
        commit()
        return user

    def rights_call(self, call, user, wizard, values=None):
        "A wizard that runs, with captured logging; committed"
        from .test_module import commit
        with self.assertLogs(LOGGER, 'DEBUG'):
            defaults = call(user, wizard, values)
        commit()
        return defaults

    def new_functions(self, directories, call):
        """Functions of the runs call() creates per directory, and of the
        runs of other directories"""
        Run = Pool().get('banking.run')
        before = {r.id for r in Run.search([])}
        call()
        new = [r for r in Run.search([], order=[('id', 'ASC')])
            if r.id not in before]
        result = [[r.function for r in new if r.directory == d]
            for d in directories]
        self.assertEqual(
            [r for r in new if r.directory not in directories], [])
        return result

    @with_transaction()
    def test_rights_exchange(self):
        """T1, T3: Run Banking Exchange runs only the directions of the
        user's groups, in the user's companies, with and without access
        check"""
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            companies, directories = self.rights_folders(root)
            for groups, expected in [
                    ([PAYMENT], ['pain_process']),
                    ([STATEMENT], ['camt_process']),
                    ([STATEMENT, PAYMENT],
                        ['camt_process', 'pain_process']),
                    ([ADMIN], ['camt_process', 'pain_process']),
                    # an administrator without groups (S10)
                    (None, ['camt_process', 'pain_process']),
                    ]:
                user = self.rights_user(
                    companies[:1], groups or [], administrator=groups is None)
                for call in [client_wizard, checked_wizard]:
                    with self.subTest(groups=groups, call=call.__name__):
                        defaults = []
                        functions = self.new_functions(
                            directories, lambda: defaults.append(
                                self.rights_call(call, user, EXCHANGE)))
                        self.assertEqual(functions, [expected, []])
                        text = defaults[0]['directions']
                        self.assertEqual(
                            ('Statement files' in text,
                                'Payment files' in text),
                            ('camt_process' in expected,
                                'pain_process' in expected))

    @with_transaction()
    def test_rights_exchange_export(self):
        """T1: with Export Automatically a user of the group Statement does
        not export payments"""
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            env = self.pain_setup(
                root, camt_import=True, pain_auto_export=True)
            directory = env['directory']
            for name in ['camt_path', 'camt_archive_path', 'camt_error_path']:
                os.makedirs(self.folder(root, directory, name))
            _, message = self.payable_group(env)
            user = self.rights_user([env['company']], [STATEMENT, ACCOUNT])
            self.rights_call(client_wizard, user, EXCHANGE)
            self.assertEqual(self.pain_entries(directory), [])
            self.assertEqual(self.out_pain(root, env), [])
            self.assertEqual(message.state, 'waiting')
            user = self.rights_user([env['company']], [PAYMENT, ACCOUNT])
            self.rights_call(client_wizard, user, EXCHANGE)
            self.assertEqual(len(self.out_pain(root, env)), 1)

    @with_transaction()
    def test_rights_exchange_none(self):
        "T1: without rights message and no run, also for the button Run"
        Wizard = Pool().get('banking.exchange.run', type='wizard')
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            companies, directories = self.rights_folders(root)
            user = self.rights_user(companies[:1], [ACCOUNT])

            def call():
                with Transaction().set_user(user.id):
                    self.assertFalse(Transaction().check_access)
                    session_id, _, _ = Wizard.create()
                    wizard = Wizard(session_id)
                    for action in [
                            lambda: wizard.default_start(None),
                            wizard.transition_run]:
                        with self.assertRaises(UserError) as cm:
                            action()
                        self.assertIn('may not process', str(cm.exception))
            self.assertEqual(
                self.new_functions(directories, call), [[], []])
            # the client does not get so far
            with self.assertRaises(AccessError):
                client_wizard(user, EXCHANGE)
        # only the root user has all directions and companies
        with Transaction().set_user(0):
            self.assertEqual(exchange.allowed_directions(), ['camt', 'pain'])
            self.assertIsNone(exchange.user_companies())

    @with_transaction()
    def test_rights_no_company(self):
        "A user without companies selects no exchange folder (not all)"
        pool = Pool()
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            companies, directories = self.rights_folders(root)
            user = self.rights_user(companies[:1], [ADMIN])
            pool.get('res.user').write([user], {
                    'companies': [('remove', [companies[0].id])],
                    'company': None})
            with Transaction().set_user(user.id):
                self.assertEqual(exchange.user_companies(), [])
                for name in ['banking.statement.file', 'banking.payment.file']:
                    Model = pool.get(name)
                    self.assertEqual(Model.cron_directories([]), [])
                    self.assertEqual(Model.user_directories(), [])

    @with_transaction()
    def test_rights_collect_all(self):
        """T2, T3: Fetch and Prepare without exchange folder: only the
        folders of the user's companies, with and without access check"""
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            companies, directories = self.rights_folders(root)
            first, second = directories
            for wizard, function, groups in [
                    (FETCH, 'camt_collect', [STATEMENT]),
                    (FETCH, 'camt_collect', [ADMIN]),
                    (PREPARE, 'pain_collect', [PAYMENT]),
                    (PREPARE, 'pain_collect', [ADMIN]),
                    # an administrator without groups: own companies (S10)
                    (FETCH, 'camt_collect', None),
                    (PREPARE, 'pain_collect', None),
                    ]:
                administrator = groups is None
                one = self.rights_user(
                    companies[:1], groups or [], administrator=administrator)
                both = self.rights_user(
                    companies, groups or [], administrator=administrator,
                    company_filter='all')
                for user, expected in [
                        (one, [[function], []]),
                        (both, [[function], [function]])]:
                    for call in [client_wizard, checked_wizard]:
                        with self.subTest(wizard=wizard[0], groups=groups,
                                companies=len(user.companies),
                                call=call.__name__):
                            self.assertEqual(
                                self.new_functions(
                                    directories,
                                    lambda: self.rights_call(
                                        call, user, wizard,
                                        {'directory': None})),
                                expected)

    @with_transaction()
    def test_rights_collect_directory(self):
        """Fetch and Prepare with an exchange folder: one of another
        company is refused without run; a shared one (D4) is processed"""
        from .test_module import commit, create_bank_account, unique
        with tempfile.TemporaryDirectory() as root, self.exchange(root):
            companies, directories = self.rights_folders(root)
            own, foreign = directories
            third, = self.run_companies(1)
            account = create_bank_account(
                companies[0].party, camt_data.new_iban())
            shared = self.create_directory(
                [companies[0], third], unique('Rights'),
                bank_accounts=[account], camt_import=True, pain_export=True)
            for name in ['camt_path', 'camt_archive_path', 'camt_error_path',
                    'pain_path', 'pain_staging_path']:
                os.makedirs(self.folder(root, shared, name))
            commit()
            for wizard, function, group, message in [
                    (FETCH, 'camt_collect', STATEMENT, 'statement files of'),
                    (PREPARE, 'pain_collect', PAYMENT, 'payment files of'),
                    ]:
                user = self.rights_user(companies[:1], [group])
                for directory in [own, shared]:
                    with self.subTest(wizard=wizard[0], directory=directory):
                        functions = self.new_functions(
                            [directory],
                            lambda: self.rights_call(
                                client_wizard, user, wizard,
                                {'directory': directory.id}))
                        self.assertEqual(functions, [[function]])
                administrator = self.rights_user(
                    companies[:1], [], administrator=True)
                for stranger in [user, administrator]:
                    with self.subTest(wizard=wizard[0], directory='foreign',
                            administrator=stranger.administrator):
                        def call(stranger=stranger):
                            with self.assertRaises(AccessError) as cm:
                                client_wizard(
                                    stranger, wizard,
                                    {'directory': foreign.id})
                            self.assertIn(message, str(cm.exception))
                        self.assertEqual(
                            self.new_functions([foreign], call), [[]])
