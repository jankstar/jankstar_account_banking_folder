# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Errors of the Tryton standard (working paper S13, T1-T4): a function of
the standard called by the module fails; the entry becomes Error with
"Error in the Tryton standard (<function>): ...", the step is rolled back.
Errors of the module itself stay "unexpected error". Mixed into
AccountBankingFolderTestCase."""
import tempfile
from unittest.mock import patch

from trytond.exceptions import UserError
from trytond.modules.account_banking_folder.camt import camt_file
from trytond.modules.account_banking_folder.tests import camt_data
from trytond.modules.account_statement.exceptions import ImportStatementError
from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction

LOGGER = 'trytond.modules.account_banking_folder'
IMPORT = "Error in the Tryton standard (Import Statement): "
RULES = "Error in the Tryton standard (Apply Statement Rules): "
DO = "Error in the Tryton standard (Do SEPA Message): "


class StandardTestMixin:
    "S13: errors of the Tryton standard"

    def camt_ready(self, root, **statement):
        """A directory with one entry Ready to Import (the journal of
        camt_setup validates by balance)"""
        directory, ((_, journal, _, iban),) = self.camt_setup(root)
        self.assertEqual(journal.validation, 'balance')
        self.put(root, directory, 'a.xml', camt_data.camt_xml(
                [camt_data.statement(iban, **statement)]))
        self.collect([directory])
        entry, = self.entries(directory)
        self.assertEqual(entry.state, 'ready')
        return directory, entry

    def assert_camt_error(self, root, directory, feedback, prefix):
        Statement = Pool().get('account.statement')
        entry, = self.entries(directory)
        self.assertEqual((entry.state, entry.error_step), ('error', 'import'))
        self.assertTrue(entry.message.startswith(prefix), entry.message)
        self.assertNotIn('unexpected error', entry.message)
        # rolled back: no statement, the file stays in IN_CAMT
        self.assertEqual(
            Statement.search([('banking_file', '=', entry.id)]), [])
        self.assertEqual(
            self.listing(root, directory, 'camt_path'), ['a.xml'])
        self.assertEqual(feedback.error, [entry.id])
        run = self.run_of(feedback)
        self.assertEqual(run.state, 'error')
        self.assertEqual(run.count_error, 1)
        self.assertIn('[Error] a.xml: ' + prefix, run.history)
        return entry

    @with_transaction()
    def test_standard_import_balance(self):
        """T1: camt.053 without <Bal> into a journal validating by balance:
        the refusal of the standard with its text only"""
        with tempfile.TemporaryDirectory() as root:
            with self.exchange(root):
                directory, entry = self.camt_ready(root, balance=False)
                feedback = self.call('import_', [entry])
            entry = self.assert_camt_error(root, directory, feedback, IMPORT)
            self.assertIn('Balance', entry.message)
            self.assertNotIn('Error:', entry.message[len(IMPORT):])

    @with_transaction()
    def test_standard_import_parse(self):
        """S10: the import wizard wraps any error of the parsing as
        ImportStatementError; a programming error keeps its kind and its
        traceback in the log, a refusal its text only"""
        Import = Pool().get('account.statement.import', type='wizard')
        for exception, expected, traceback in [
                (KeyError('parse'), IMPORT + "KeyError: 'parse'", True),
                (UserError("refused by the parser"),
                    IMPORT + "refused by the parser", False),
                (ImportStatementError("not a statement"),
                    IMPORT + "not a statement", False),
                ]:
            with self.subTest(exception=type(exception).__name__), \
                    tempfile.TemporaryDirectory() as root:
                with self.exchange(root):
                    directory, entry = self.camt_ready(root)
                    parse = 'parse_%s' % entry.file_format
                    self.assertTrue(hasattr(Import, parse))
                    with patch.object(
                            Import, parse, side_effect=exception), \
                            self.assertLogs(LOGGER, 'DEBUG') as logs:
                        feedback = camt_file_execute(entry)
                    from .test_module import commit
                    commit()
                entry = self.assert_camt_error(
                    root, directory, feedback, IMPORT)
                self.assertEqual(entry.message, expected)
                tracebacks = [r for r in logs.records
                    if r.exc_info and 'Tryton standard' in r.getMessage()]
                self.assertEqual(
                    [r.exc_info[1] for r in tracebacks],
                    [exception] if traceback else [])

    @with_transaction()
    def test_standard_apply_rules(self):
        """T2: apply_rules of account_statement_rule fails: function Apply
        Statement Rules, rollback of the import"""
        Statement = Pool().get('account.statement')
        with tempfile.TemporaryDirectory() as root:
            with self.exchange(root):
                directory, entry = self.camt_ready(root)
                self.assertTrue(directory.camt_apply_rules)
                with patch.object(Statement, 'apply_rules',
                        side_effect=UserError("rule refused")):
                    feedback = self.call('import_', [entry])
            entry = self.assert_camt_error(root, directory, feedback, RULES)
            self.assertEqual(entry.message, RULES + "rule refused")

    @with_transaction()
    def test_standard_do_message(self):
        """T3: Message.do fails with a refusal (UserError) and with a
        programming error (KeyError): function Do SEPA Message, the kind of
        a programming error and its traceback in the log; nothing in
        OUT_PAIN, staging empty, message still Waiting"""
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        PainFile = pool.get('banking.payment.file')
        from .test_module import commit
        for exception, expected, traceback in [
                (UserError("refused by the standard"),
                    DO + "refused by the standard", False),
                (KeyError('sepa'), DO + "KeyError: 'sepa'", True),
                ]:
            with self.subTest(exception=type(exception).__name__), \
                    tempfile.TemporaryDirectory() as root:
                env = self.pain_setup(root)
                directory = env['directory']
                _, message = self.payable_group(env)
                with self.exchange(root):
                    self.pain_collect([directory])
                    entry, = self.pain_entries(directory)
                    self.assertEqual(entry.state, 'ready')
                    with patch.object(Message, 'do', side_effect=exception), \
                            self.assertLogs(LOGGER, 'DEBUG') as logs:
                        feedback = PainFile.execute('submit', [entry])
                    commit()
                entry, = self.pain_entries(directory)
                self.assertEqual(entry.state, 'error')
                self.assertEqual(entry.message_text, expected)
                self.assertFalse(entry.filename)
                message = Message(message.id)
                self.assertEqual(message.state, 'waiting')
                self.assertFalse(message.banking_filename)
                self.assertEqual(self.out_pain(root, env), [])
                self.assertEqual(self.staging(root, env), [])
                self.assertEqual(feedback.error, [entry.id])
                run = self.run_of(feedback)
                self.assertEqual(run.state, 'error')
                self.assertIn(expected, run.history)
                tracebacks = [r for r in logs.records
                    if r.exc_info and 'Tryton standard' in r.getMessage()]
                self.assertEqual(bool(tracebacks), traceback)

    @with_transaction()
    def test_standard_module_error(self):
        """T4: an error of the module itself stays "unexpected error",
        with its traceback in the log"""
        with tempfile.TemporaryDirectory() as root:
            with self.exchange(root):
                directory, entry = self.camt_ready(root)
                with patch.object(camt_file.Processor, '_company_values',
                        side_effect=KeyError('module')), \
                        self.assertLogs(LOGGER, 'DEBUG') as logs:
                    feedback = camt_file_execute(entry)
                from .test_module import commit
                commit()
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'error')
            self.assertEqual(entry.message, "unexpected error: 'module'")
            self.assertNotIn('Tryton standard', entry.message)
            self.assertEqual(feedback.error, [entry.id])
            self.assertTrue(any(
                    r.exc_info and 'step import failed' in r.getMessage()
                    for r in logs.records))


def camt_file_execute(entry):
    CamtFile = Pool().get('banking.statement.file')
    return CamtFile.execute('import_', [entry])
