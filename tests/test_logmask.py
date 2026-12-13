# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""S17: no complete IBAN in the server log (working paper S17, T1-T4).
Invented IBANs with valid check digits only; folders only in temporary
directories."""
import hashlib
import logging
import tempfile
import unittest
from unittest.mock import patch

from trytond.modules.account_banking_folder.core import logmask
from trytond.modules.account_banking_folder.pain import pain_file
from trytond.modules.account_banking_folder.tests import camt_data
from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction

LOGGER = 'trytond.modules.account_banking_folder'


def masked(iban):
    "F2: country code, check digits, ****, last 4"
    return iban[:4] + '****' + iban[-4:]


def spaced(iban):
    return ' '.join(iban[i:i + 4] for i in range(0, len(iban), 4))


class LogmaskTestCase(unittest.TestCase):
    "T1: the filter alone, without database"

    def setUp(self):
        self.iban = camt_data.iban(4711)
        self.other = camt_data.iban(815)

    def test_mask_iban(self):
        "compact, in groups, in a file name, several, lower case"
        iban, other = self.iban, self.other
        for text, expected in [
                (iban, masked(iban)),
                ("account %s." % spaced(iban),
                    "account %s." % masked(iban)),
                ("CCT_%s_20261207_093000_01.xml" % iban,
                    "CCT_%s_20261207_093000_01.xml" % masked(iban)),
                ("%s, %s" % (iban, other),
                    "%s, %s" % (masked(iban), masked(other))),
                ("(%s)" % iban.lower(), "(%s)" % masked(iban.lower())),
                ('"%s"' % spaced(other), '"%s"' % masked(other)),
                ]:
            with self.subTest(text=text):
                self.assertEqual(logmask.mask(text), expected)
                self.assertNotIn(iban, logmask.mask(text).upper())

    def test_mask_no_iban(self):
        "counter checks: run numbers, dates, checksums, versions stay"
        sha = hashlib.sha256(b'x').hexdigest()
        for text in [
                "banking run 1234: 2 collected, 1 done",
                "2026-12-07 09:30:00 [Error] a.xml: not ready",
                "same file (SHA-256) %s" % sha,
                "pain.001.001.09, camt.053.001.08",
                "MSG-1a2b3c4d5e, STMT-0123456789",
                "AB12 and some text in the line",
                "temporary file .a.xml.banking-42.tmp",
                ]:
            with self.subTest(text=text):
                self.assertEqual(logmask.mask(text), text)

    def test_mask_values(self):
        "F3: account numbers without IBAN only where given; IBAN to F2"
        text = "no journal for the account 1234567890 (run 1234567)"
        self.assertEqual(
            logmask.mask_values(text, ['1234567890']),
            "no journal for the account ****7890 (run 1234567)")
        self.assertEqual(logmask.mask_values(text, []), text)
        self.assertEqual(logmask.mask_values('x 123', ['123']), 'x ****')
        self.assertEqual(
            logmask.mask(logmask.mask_values(self.iban, [self.iban])),
            masked(self.iban))

    def test_filter(self):
        """message with arguments, exception text and traceback (F6);
        attached once; other loggers are not filtered (F7)"""
        iban = self.iban
        logmask.install()
        logmask.install()
        log = logging.getLogger(LOGGER)
        self.assertEqual(
            len([f for f in log.filters if getattr(f, 'banking_mask', False)]),
            1)
        with self.assertLogs(LOGGER, 'DEBUG') as logs:
            log.info("file %s of %s", 'CCT_%s_01.xml' % iban, spaced(iban))
            try:
                raise KeyError("account %s" % iban)
            except KeyError:
                log.exception("failed for %s", iban)
        output = '\n'.join(logs.output)
        self.assertNotIn(iban, output)
        self.assertNotIn(spaced(iban), output)
        self.assertIn('CCT_%s_01.xml of %s' % (masked(iban), masked(iban)),
            output)
        self.assertIn('Traceback', output)
        self.assertIn("KeyError: 'account %s'" % masked(iban), output)
        with self.assertLogs('trytond.modules', 'INFO') as logs:
            logging.getLogger('trytond.modules').info("%s", iban)
        self.assertIn(iban, logs.output[0])


class LogmaskTestMixin:
    "T2-T4: runs of the module with captured log (mixed into the module test)"

    def assertMasked(self, output, *ibans):
        "no complete IBAN in the log, compact or in groups"
        text = '\n'.join(output)
        for iban in ibans:
            self.assertNotIn(iban, text)
            self.assertNotIn(spaced(iban), text)
            self.assertNotIn(iban.lower(), text)

    @with_transaction()
    def test_logmask_camt(self):
        """T2: Error "no journal" for an IBAN and for an account without
        IBAN (F3), a file with the IBAN in its name: masked in the log,
        complete in the run and the entry (F4)"""
        from .test_module import commit
        CamtFile = Pool().get('banking.statement.file')
        with tempfile.TemporaryDirectory() as root:
            directory, ((_, _, _, iban),) = self.camt_setup(root)
            foreign = camt_data.new_iban()
            name = 'statement_%s.xml' % foreign
            self.put(root, directory, name, camt_data.camt_xml(
                    [camt_data.statement(foreign)]))
            other = camt_data.camt_xml([camt_data.statement(iban)]).replace(
                b'<IBAN>%s</IBAN>' % iban.encode(),
                b'<Othr><Id>9876543210</Id></Othr>')
            self.put(root, directory, 'other.xml', other)
            with self.exchange(root), \
                    self.assertLogs(LOGGER, 'DEBUG') as logs:
                feedback = CamtFile.collect_new([directory])
            commit()
            self.assertMasked(logs.output, foreign)
            self.assertNotIn('9876543210', '\n'.join(logs.output))
            text = '\n'.join(logs.output)
            self.assertIn(masked(foreign), text)
            self.assertIn('****3210', text)
            history = self.run_of(feedback).history
            self.assertIn(name, history)
            self.assertIn('account %s' % foreign, history)
            self.assertIn('9876543210', history)
            entries = {e.filename: e for e in self.entries(directory)}
            self.assertEqual(entries[name].state, 'error')
            self.assertIn(foreign, entries[name].message)
            self.assertIn('9876543210', entries['other.xml'].message)

    @with_transaction()
    def test_logmask_pain(self):
        """T3: Prepare, Export and the restart of a pending rename: the
        file names (CCT_<IBAN>_...) are masked in the log, complete in the
        entry, the run and OUT_PAIN"""
        from .test_module import commit
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            iban = env['iban']
            directory = env['directory']
            self.payable_group(env)
            self.payable_group(env)
            with self.exchange(root):
                PainFile = Pool().get('banking.payment.file')
                with self.assertLogs(LOGGER, 'DEBUG') as logs:
                    PainFile.collect_new([directory])
                    commit()
                    a, b = self.pain_entries(directory)
                    PainFile.execute('submit', [a])
                    with patch.object(pain_file.Processor, 'move',
                            lambda self, entry_id, recovery=False: None):
                        PainFile.execute('submit', [b])
                    commit()
                    self.assertEqual(len(self.staging(root, env)), 1)
                    feedback = PainFile.collect_new([directory])
            commit()
            a, b = type(a).browse([a.id, b.id])
            self.assertEqual(self.out_pain(root, env), sorted(
                    [a.filename, b.filename]))
            for entry in [a, b]:
                self.assertIn(iban, entry.filename)
                self.assertEqual(
                    entry.message.banking_filename, entry.filename)
            run = self.run_of(feedback)
            self.assertIn('Recovery', run.history)
            self.assertIn(b.filename, run.history)
            self.assertMasked(logs.output, iban)
            text = '\n'.join(logs.output)
            self.assertIn(b.filename.replace(iban, masked(iban)), text)

    @with_transaction()
    def test_logmask_standard(self):
        """T4: an error of the standard with traceback: the exception text
        and the traceback are masked in the log, the message of the entry
        is complete"""
        from .test_module import commit
        Import = Pool().get('account.statement.import', type='wizard')
        CamtFile = Pool().get('banking.statement.file')
        iban = camt_data.new_iban()
        with tempfile.TemporaryDirectory() as root:
            with self.exchange(root):
                directory, entry = self.camt_ready(root)
                with patch.object(Import, 'do_import_',
                            side_effect=KeyError("account %s" % iban)), \
                        self.assertLogs(LOGGER, 'DEBUG') as logs:
                    CamtFile.execute('import_', [entry])
                commit()
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'error')
            self.assertIn(iban, entry.message)
            text = '\n'.join(logs.output)
            self.assertIn('Traceback', text)
            self.assertIn(masked(iban), text)
            self.assertMasked(logs.output, iban)
