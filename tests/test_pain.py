# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Payment files banking.payment.file (working paper S05 ch. 7, T2 to T13,
T-W); mixed into AccountBankingFolderTestCase. Messages are created by the
standard (process_sepa) or get invented XML bytes; invented bank and IBANs
only; folders only in temporary directories."""
import datetime
import os
import re
import tempfile
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch

from trytond.exceptions import UserError, UserWarning
from trytond.model.exceptions import AccessError, ValidationError
from trytond.modules.account_banking_folder.core import files, lock
from trytond.modules.account_banking_folder.pain import documents, pain_file
from trytond.modules.account_banking_folder.tests import camt_data
from trytond.modules.company.tests import create_company, set_company
from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction
from trytond.transaction import Transaction

LOGGER = 'trytond.modules.account_banking_folder'
PAYMENT = 'account_payment.group_payment'
FILENAME = re.compile(r'^CCT_(DE\d{20})_(\d{8})_(\d{6})_(\d{2,})\.xml$')


def pain_xml(version='pain.001.001.03', msg_id=None, payment_info=None,
        end_to_end=None):
    "Invented SEPA message bytes of the family of version (only read)"
    root = ('CstmrCdtTrfInitn' if version.startswith('pain.001')
        else 'CstmrDrctDbtInitn')
    info = 'PmtInf'
    tx = 'CdtTrfTxInf' if root == 'CstmrCdtTrfInitn' else 'DrctDbtTxInf'
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:%(version)s">'
        '<%(root)s><GrpHdr><MsgId>%(msg)s</MsgId><NbOfTxs>1</NbOfTxs>'
        '</GrpHdr><%(info)s><PmtInfId>%(pmt)s</PmtInfId><%(tx)s><PmtId>'
        '<EndToEndId>%(e2e)s</EndToEndId></PmtId></%(tx)s></%(info)s>'
        '</%(root)s></Document>' % {
            'version': version, 'root': root, 'info': info, 'tx': tx,
            'msg': msg_id or 'MSG-%s' % uuid.uuid4().hex[:12],
            'pmt': payment_info or 'PMT-%s' % uuid.uuid4().hex[:12],
            'e2e': end_to_end or 'E2E-%s' % uuid.uuid4().hex[:12],
            }).encode('utf-8')


class PainTestMixin:
    "Tests of block S05 (pain files by hand, without cron)"

    # Setup

    def pain_setup(self, root, generic=False, **values):
        """Company with bank, payment journal (pain.001.001.03), customer
        with bank account, directory with the bank account of the journal
        and its pain folders below the root; committed"""
        from .test_module import commit, unique
        pool = Pool()
        Party = pool.get('party.party')
        Bank = pool.get('bank')
        BankAccount = pool.get('bank.account')
        Journal = pool.get('account.payment.journal')
        company = create_company(
            name=unique("Banking pain"), currency=self.eur())
        bank_party, = Party.create([{'name': "Testbank pain"}])
        bank, = Bank.create([{'party': bank_party.id, 'bic': 'TESTDEFFXXX'}])
        iban = camt_data.new_iban()
        account, customer_account = BankAccount.create([{
                    'bank': bank.id,
                    'owners': [('add', [company.party.id])],
                    'currency': company.currency.id,
                    'numbers': [('create', [{
                                    'type': 'iban', 'number': iban}])],
                    }, {
                    'bank': bank.id,
                    'currency': company.currency.id,
                    'numbers': [('create', [{
                                    'type': 'iban',
                                    'number': camt_data.new_iban()}])],
                    }])
        customer, = Party.create([{
                    'name': "Testkunde",
                    'addresses': [('create', [{
                                    'street': "Teststraße 1",
                                    'postal_code': '12345',
                                    'city': "Teststadt"}])],
                    }])
        BankAccount.write([customer_account], {
                'owners': [('add', [customer.id])]})
        with set_company(company):
            journal, = Journal.create([{
                        'name': "SEPA %s" % iban,
                        'company': company.id,
                        'currency': company.currency.id,
                        'process_method': 'sepa',
                        'sepa_bank_account_number': account.numbers[0].id,
                        'sepa_payable_flavor': 'pain.001.001.03',
                        'sepa_receivable_flavor': 'pain.008.001.02',
                        }])
        values.setdefault('camt_import', False)
        values.setdefault(
            'pain_export_since',
            datetime.datetime.now() - datetime.timedelta(days=1))
        directory = self.create_directory(
            [company], unique('Pain'),
            bank_accounts=None if generic else [account], **values)
        for name in ['pain_path', 'pain_staging_path']:
            os.makedirs(self.folder(root, directory, name))
        commit()
        return {
            'company': company,
            'journal': journal,
            'customer': customer,
            'customer_account': customer_account,
            'directory': directory,
            'iban': iban,
            }

    def sepa_mandate(self, env):
        "A validated mandate of the customer and the creditor ID (invented)"
        pool = Pool()
        Identifier = pool.get('party.identifier')
        Mandate = pool.get('account.payment.sepa.mandate')
        customer = env['customer']
        with set_company(env['company']):
            Identifier.create([{
                        'party': env['company'].party.id,
                        'type': 'eu_at_02',
                        'code': 'DE98ZZZ09999999999',
                        }])
            mandate, = Mandate.create([{
                        'company': env['company'].id,
                        'party': customer.id,
                        'address': customer.addresses[0].id,
                        'account_number': (
                            env['customer_account'].numbers[0].id),
                        'identification': 'M-%s' % uuid.uuid4().hex[:12],
                        'type': 'recurrent',
                        'sequence_type_rcur': False,
                        'signature_date': datetime.date.today(),
                        'state': 'validated',
                        }])
        return mandate

    def payable_group(
            self, env, data=None, amount=Decimal('100'), kind='payable'):
        """A payment group of the standard: payment processed, one waiting
        SEPA message (process_sepa); data replaces its bytes (draft, write,
        wait as a user would); committed"""
        from .test_module import commit
        pool = Pool()
        Payment = pool.get('account.payment')
        Group = pool.get('account.payment.group')
        Process = pool.get('account.payment.process', type='wizard')
        with set_company(env['company']):
            payment, = Payment.create([{
                        'company': env['company'].id,
                        'party': env['customer'].id,
                        'journal': env['journal'].id,
                        'kind': kind,
                        'amount': amount,
                        'state': ('approved' if kind == 'payable'
                            else 'submitted'),
                        'reference': 'TEST',
                        'date': datetime.date.today(),
                        }])
            session_id, _, _ = Process.create()
            with Transaction().set_context(
                    active_model='account.payment',
                    active_ids=[payment.id], active_id=payment.id):
                _, data_ = Process(session_id).do_process(None)
        group, = Group.browse(data_['res_id'])
        message, = group.sepa_messages
        if data is not None:
            self.set_message(message, data)
        commit()
        return group, message

    def set_message(self, message, data):
        "New bytes through the standard (draft, write, wait)"
        Message = Pool().get('account.payment.sepa.message')
        Message.draft([message])
        Message.write([message], {'message': data})
        Message.wait([message])

    def pain_entries(self, directory, **domain):
        PainFile = Pool().get('banking.payment.file')
        clause = [('directory', '=', directory.id)]
        clause.extend((k, '=', v) for k, v in domain.items())
        return list(PainFile.search(clause, order=[('id', 'ASC')]))

    def pain_collect(self, directories):
        "Collect Payment Files (F8) with captured logging; committed"
        from .test_module import commit
        PainFile = Pool().get('banking.payment.file')
        with self.assertLogs(LOGGER, 'DEBUG'):
            feedback = PainFile.collect_new(directories)
        commit()
        return feedback

    def pain_call(self, function, records, **kwargs):
        "A function of the list with captured logging; committed"
        from .test_module import commit
        PainFile = Pool().get('banking.payment.file')
        with self.assertLogs(LOGGER, 'DEBUG'):
            feedback = PainFile.execute(function, records, **kwargs)
        commit()
        return feedback

    def out_pain(self, root, env):
        return sorted(os.listdir(
                self.folder(root, env['directory'], 'pain_path')))

    def staging(self, root, env):
        return sorted(os.listdir(
                self.folder(root, env['directory'], 'pain_staging_path')))

    # Tests

    @with_transaction()
    def test_pain_directory_fields(self):
        "S05 4.6: defaults and checks of the new directory fields"
        from .test_module import unique
        Directory = Pool().get('banking.folder')
        company, = self.run_companies(1)
        directory = self.create_directory([company], unique('PainFields'))
        self.assertEqual(
            (directory.pain_auto_export, directory.pain_software_deletes,
                directory.pain_pickup_days, directory.pain_archive_days),
            (False, False, 1, 30))
        for name in ['pain_pickup_days', 'pain_archive_days']:
            with self.subTest(name=name):
                with self.assertRaises(ValidationError) as cm:
                    Directory.write([directory], {name: -1})
                self.assertIn('must not be negative', str(cm.exception))
                Directory.write([directory], {name: 0})

    def test_pain_documents(self):
        "P2-P4 without database: family from the namespace, any version"
        for version, family in [
                ('pain.001.001.03', 'pain.001'),
                ('pain.001.001.09', 'pain.001'),
                ('pain.001.003.03', 'pain.001'),
                ('pain.008.001.02', 'pain.008'),
                ]:
            with self.subTest(version=version):
                info = documents.analyse(pain_xml(
                        version, 'M1', 'P1', 'E1'))
                self.assertEqual(info['family'], family)
                self.assertEqual(
                    (info['message_id'], info['payment_info_ids'],
                        info['end_to_end_ids']), ('M1', ['P1'], ['E1']))
        for data, code in [
                (b'<Document', documents.MALFORMED),
                (b'<Other xmlns="urn:iso:std:iso:20022:tech:xsd:'
                    b'pain.001.001.03"/>', documents.NO_DOCUMENT),
                (b'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:'
                    b'camt.053.001.08"/>', documents.UNKNOWN_FAMILY),
                (b'<Document/>', documents.UNKNOWN_FAMILY),
                ]:
            with self.subTest(code=code):
                with self.assertRaises(documents.DocumentError) as cm:
                    documents.analyse(data)
                self.assertEqual(cm.exception.code, code)
        # entities are not resolved
        info = documents.analyse(
            b'<!DOCTYPE d [<!ENTITY x "X">]>'
            b'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:'
            b'pain.001.001.03"><GrpHdr><MsgId>&x;</MsgId></GrpHdr>'
            b'</Document>')
        self.assertIsNone(info['message_id'])

    @with_transaction()
    def test_pain_collect(self):
        """T2: collect twice gives one entry per message; no entry for a
        message without payment group, created before Submit Since or of a
        company without directory"""
        from .test_module import commit
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        Directory = pool.get('banking.folder')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            directory = env['directory']
            group, message = self.payable_group(env)
            # without payment group (F9)
            lone, = Message.create([{
                        'type': 'out', 'state': 'waiting',
                        'company': env['company'].id,
                        'message': pain_xml()}])
            # company without directory
            other = self.pain_setup(root)
            Directory.write([other['directory']], {
                    'pain_export': False, 'camt_import': True})
            _, foreign = self.payable_group(other)
            commit()
            with self.exchange(root):
                feedback = self.pain_collect([directory])
                entry, = self.pain_entries(directory)
                self.assertEqual(entry.message, message)
                self.assertEqual(entry.group, group)
                self.assertEqual(entry.state, 'ready')
                self.assertEqual(entry.kind, 'payable')
                self.assertEqual(entry.family, 'pain.001')
                self.assertEqual(entry.bank_account_number, env['iban'])
                self.assertEqual(entry.payment_count, 1)
                self.assertEqual(entry.total_amount, Decimal('100'))
                self.assertEqual(entry.sha256, files.sha256(message.message))
                self.assertEqual(feedback.new, [entry.id])
                self.assertEqual(self.run_of(feedback).state, 'done')
                self.assertEqual(
                    self.run_of(feedback).function, 'pain_collect')
                self.assertIn(entry, self.run_of(feedback).pain_files)

                feedback = self.pain_collect([directory])
                self.assertEqual(len(self.pain_entries(directory)), 1)
                self.assertEqual(feedback.new, [])

                # created before Submit Since
                Directory.write([directory], {
                        'pain_export_since': (datetime.datetime.now()
                            + datetime.timedelta(days=1))})
                commit()
                self.payable_group(env)
                self.pain_collect([directory])
                self.assertEqual(len(self.pain_entries(directory)), 1)
            PainFile = pool.get('banking.payment.file')
            self.assertEqual(PainFile.search([
                        ('message', 'in', [lone.id, foreign.id])]), [])
            # nothing written into the folders by collect and check
            self.assertEqual(self.out_pain(root, env), [])
            self.assertEqual(self.staging(root, env), [])

    @with_transaction()
    def test_pain_check_formats(self):
        """T3: format neutral; the family must fit the kind of the payment
        group; not well-formed is an error"""
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            cases = [
                (pain_xml('pain.001.001.03'), 'ready', None),
                (pain_xml('pain.001.001.09'), 'ready', None),
                (pain_xml('pain.008.001.02'), 'error',
                    'does not fit the kind'),
                (b'<Document xmlns="urn:iso:std:iso:20022:tech:xsd:'
                    b'pain.001.001.03"><open>', 'error',
                    'not well-formed'),
                ]
            messages = [self.payable_group(env, data)[1]
                for data, _, _ in cases]
            with self.exchange(root):
                self.pain_collect([env['directory']])
            entries = self.pain_entries(env['directory'])
            self.assertEqual(
                [e.message for e in entries], messages)
            for entry, (_, state, text) in zip(entries, cases):
                with self.subTest(state=state, text=text):
                    self.assertEqual(entry.state, state)
                    if text:
                        self.assertIn(text, entry.message_text)

    @with_transaction()
    def test_pain_standard_formats(self):
        """S10 (T5): pain.001.001.09 and pain.008.001.08 created by the
        standard (flavor of the payment journal): check, XSD check (the
        schemas of the tests of account_payment_sepa, only read; an
        invented one for the deviation), duplicates (a)-(e), export byte
        for byte"""
        from trytond.modules import account_payment_sepa

        from .test_module import commit
        from .test_xsd import ANY, STRICT, schema
        pool = Pool()
        Group = pool.get('account.payment.group')
        Journal = pool.get('account.payment.journal')
        Message = pool.get('account.payment.sepa.message')
        from .test_module import banking_settings
        schemas = os.path.join(
            os.path.dirname(account_payment_sepa.__file__), 'tests')
        for kind, flavor, family, prefix in [
                ('payable', 'pain.001.001.09', 'pain.001', 'CCT_'),
                ('receivable', 'pain.008.001.08', 'pain.008', 'CDD_'),
                ]:
            namespace = 'urn:iso:std:iso:20022:tech:xsd:' + flavor
            with self.subTest(flavor=flavor), \
                    tempfile.TemporaryDirectory() as root, \
                    self.exchange(root):
                env = self.pain_setup(root)
                directory = env['directory']
                with set_company(env['company']):
                    Journal.write([env['journal']], {
                            'sepa_%s_flavor' % kind: flavor})
                if kind == 'receivable':
                    self.sepa_mandate(env)
                group, message = self.payable_group(env, kind=kind)
                content = bytes(message.message)
                with banking_settings(xsd_dir=schemas):
                    self.pain_collect([directory])
                first, = self.pain_entries(directory)
                self.assertEqual(
                    (first.state, first.family, first.kind, first.namespace,
                        first.message_text),
                    ('ready', family, kind, namespace, None))
                self.assertTrue(first.message_id)
                self.assertTrue(first.payment_info_ids)
                self.assertTrue(first.end_to_end_ids)
                self.assertEqual(first.sha256, files.sha256(content))
                if os.path.exists(
                        os.path.join(schemas, flavor + '.xsd')):
                    self.assertEqual(
                        (first.xsd_state, first.xsd_schema),
                        ('valid', flavor + '.xsd'))

                self.pain_call('submit', [first])
                first, = self.pain_entries(directory)
                self.assertEqual(first.state, 'submitted')
                self.assertTrue(first.filename.startswith(prefix))
                with open(os.path.join(
                            self.folder(root, directory, 'pain_path'),
                            first.filename), 'rb') as file_:
                    self.assertEqual(file_.read(), content)

                # (a) exported already, (b) a new message of the group
                outcome = pain_file.Processor._duplicate(
                    None, first, {'sha256': None, 'message_id': None,
                        'payment_info_ids': None, 'end_to_end_ids': None})
                self.assertIn(first.filename, outcome.text)
                Group.sepa_generate_message([Group(group.id)])
                # (c) the payments in the group exported already
                _, moved = self.payable_group(env, kind=kind)
                # (d) the same bytes, (e) the same MsgId, PmtInfId, E2E
                self.payable_group(env, content, kind=kind)
                for values in [
                        {'msg_id': first.message_id},
                        {'payment_info': first.payment_info_ids},
                        {'end_to_end': first.end_to_end_ids}]:
                    self.payable_group(
                        env, pain_xml(flavor, **values), kind=kind)
                commit()
                self.pain_collect([directory])
                entries = self.pain_entries(directory)[1:]
                other = entries.pop(1)
                self.assertEqual(other.message, moved)
                self.assertEqual(
                    [(e.state, e.message_text.split(' ')[1:3])
                        for e in entries], [
                        ('duplicate', ['payment', 'group']),
                        ('duplicate', ['same', 'file']),
                        ('duplicate', ['message', 'ID']),
                        ('duplicate', ['payment', 'information']),
                        ('duplicate', ['end', 'to']),
                        ])
                self.assertEqual(other.state, 'ready')
                payment, = other.group.payments
                with Transaction().set_context(_check_access=False), \
                        patch.object(type(other.group), 'payments',
                            [p for p in first.group.payments]):
                    outcome = pain_file.Processor._duplicate(
                        None, other, {'sha256': None, 'message_id': None,
                            'payment_info_ids': None,
                            'end_to_end_ids': None})
                self.assertEqual(outcome.state, 'duplicate')
                self.assertIn(
                    "a payment", outcome.text)
                self.assertEqual(len(self.out_pain(root, env)), 1)
                self.assertEqual(Message(moved.id).state, 'waiting')

                # XSD of the namespace: valid and deviation
                for body, state in [(ANY, 'valid'), (STRICT, 'deviation')]:
                    _, message = self.payable_group(env, kind=kind)
                    with self.xsd_folder(**{
                                'own.xsd': schema(namespace, body)}):
                        self.pain_collect([directory])
                    entry = self.pain_entries(directory)[-1]
                    self.assertEqual(entry.message, message)
                    self.assertEqual(
                        (entry.state, entry.xsd_state), ('ready', state))

    @with_transaction()
    def test_pain_duplicates(self):
        """T4: duplicate (a)-(e) including EndToEndId; several waiting
        messages of a payment group; nothing submitted"""
        from .test_module import commit
        pool = Pool()
        Group = pool.get('account.payment.group')
        Message = pool.get('account.payment.sepa.message')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            directory = env['directory']
            data = pain_xml(msg_id='M-1', payment_info='P-1', end_to_end='E-1')
            group, message = self.payable_group(env, data)
            with self.exchange(root):
                self.pain_collect([directory])
                first, = self.pain_entries(directory)
                self.pain_call('submit', [first])
                self.assertEqual(len(self.out_pain(root, env)), 1)

                # (b) a new message of the submitted group
                Group.sepa_generate_message([group])
                # (d) the same bytes, (e) the same MsgId, PmtInfId, E2E
                self.payable_group(env, data)
                self.payable_group(env, pain_xml(msg_id='M-1'))
                self.payable_group(env, pain_xml(payment_info='P-1'))
                self.payable_group(env, pain_xml(end_to_end='E-1'))
                # several waiting messages of one group
                several, _ = self.payable_group(env)
                Group.sepa_generate_message([several])
                commit()
                feedback = self.pain_collect([directory])
            entries = self.pain_entries(directory)[1:]
            self.assertEqual(
                [(e.state, e.message_text) for e in entries[:5]], [
                    ('duplicate', "the payment group has already been "
                        "exported in %s" % first.filename),
                    ('duplicate', "the same file has already been "
                        "exported as %s" % first.filename),
                    ('duplicate', "the message ID has already been "
                        "exported in %s" % first.filename),
                    ('duplicate', "the payment information IDs P-1 have "
                        "already been exported in %s" % first.filename),
                    ('duplicate', "the end to end IDs E-1 have already been "
                        "exported in %s" % first.filename),
                    ])
            self.assertEqual(
                [e.state for e in entries[5:]], ['error', 'error'])
            self.assertIn('has 2 waiting messages', entries[5].message_text)
            self.assertEqual(
                sorted(feedback.duplicate), [e.id for e in entries[:5]])
            # (a) the message is already submitted
            Message.write([entries[0].message], {'banking_filename': 'X.xml'})
            commit()
            processor = pain_file.Processor
            outcome = processor._duplicate(
                None, entries[0], {'sha256': None, 'message_id': None,
                    'payment_info_ids': None, 'end_to_end_ids': None})
            self.assertEqual(outcome.state, 'duplicate')
            self.assertIn('X.xml', outcome.text)
            # nothing submitted besides the first
            self.assertEqual(len(self.out_pain(root, env)), 1)
            self.assertEqual(Message.search([
                        ('id', 'in', [e.message.id for e in entries]),
                        ('state', '=', 'done')]), [])

    @with_transaction()
    def test_pain_submit(self):
        """T5, T8: file in OUT_PAIN with name and number, exactly the bytes
        of the message, staging empty, message Done, payments Processing;
        a second submission is refused"""
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        Group = pool.get('account.payment.group')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            directory = env['directory']
            group1, message1 = self.payable_group(env)
            group2, message2 = self.payable_group(env)
            with self.exchange(root):
                self.pain_collect([directory])
                entry1, entry2 = self.pain_entries(directory)
                feedback = self.pain_call('submit', [entry1, entry2])
            run = self.run_of(feedback)
            self.assertEqual(run.state, 'done')
            self.assertEqual(run.function, 'pain_submit')
            names = self.out_pain(root, env)
            self.assertEqual(len(names), 2)
            numbers = []
            for entry, message in [(entry1, message1), (entry2, message2)]:
                entry = type(entry)(entry.id)
                message = Message(message.id)
                match = FILENAME.match(entry.filename)
                self.assertTrue(match, entry.filename)
                self.assertEqual(match.group(1), env['iban'])
                numbers.append(match.group(4))
                path = os.path.join(
                    self.folder(root, directory, 'pain_path'),
                    entry.filename)
                with open(path, 'rb') as file_:
                    content = file_.read()
                # D12: exactly the bytes of the message
                self.assertEqual(
                    files.sha256(content), files.sha256(message.message))
                self.assertEqual(content, bytes(message.message))
                self.assertEqual(entry.state, 'submitted')
                self.assertTrue(entry.moved_at)
                self.assertEqual(message.state, 'done')
                self.assertEqual(message.banking_filename, entry.filename)
                self.assertEqual(message.banking_sha256, entry.sha256)
                self.assertEqual(message.banking_file, entry)
                self.assertTrue(message.banking_exported_at)
                self.assertIn(entry.filename, message.banking_status)
                group = Group(entry.group.id)
                self.assertIn(entry.filename, group.banking_status)
                self.assertEqual(
                    {p.state for p in group.payments}, {'processing'})
            self.assertEqual(sorted(numbers), ['01', '02'])
            self.assertEqual(self.staging(root, env), [])

            # T8: a second submission of the entry and of the group
            with self.exchange(root):
                self.pain_call('submit', [entry1])
                Group.sepa_generate_message([Group(entry1.group.id)])
                from .test_module import commit
                commit()
                self.pain_collect([directory])
            self.assertEqual(len(self.out_pain(root, env)), 2)
            self.assertEqual(
                self.pain_entries(directory)[-1].state, 'duplicate')
            # a copy of the message does not carry the banking fields
            copy, = Message.copy([Message(message1.id)])
            self.assertEqual(
                (copy.banking_filename, copy.banking_file, copy.banking_sha256,
                    copy.banking_exported_at), (None, None, None, None))

    @with_transaction()
    def test_pain_filename_number(self):
        """4.3: the number skips names in OUT_PAIN and in the staging
        folder; an existing target is never overwritten"""
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            directory = env['directory']
            self.payable_group(env)
            self.payable_group(env)
            out = self.folder(root, directory, 'pain_path')
            day = datetime.datetime.now().strftime('%Y%m%d')
            foreign = 'CCT_%s_%s_000000_01.xml' % (env['iban'], day)
            with open(os.path.join(out, foreign), 'wb') as file_:
                file_.write(b'foreign')
            with self.exchange(root):
                self.pain_collect([directory])
                first, second = self.pain_entries(directory)

                # a file of the next number appears between commit and
                # rename: new number, the foreign file stays
                original = files.rename_staged

                def appear(staging, temp, target, name, expected):
                    if name.endswith('_02.xml') and not os.path.exists(
                            os.path.join(target, name)):
                        with open(os.path.join(target, name), 'wb') as f:
                            f.write(b'other')
                    return original(staging, temp, target, name, expected)
                with patch.object(files, 'rename_staged', appear):
                    feedback = self.pain_call('submit', [first])
            first = type(first)(first.id)
            self.assertTrue(first.filename.endswith('_03.xml'))
            self.assertEqual(first.message.banking_filename, first.filename)
            self.assertTrue(first.moved_at)
            self.assertEqual(self.run_of(feedback).count_warning, 1)
            with open(os.path.join(out, foreign), 'rb') as file_:
                self.assertEqual(file_.read(), b'foreign')
            names = self.out_pain(root, env)
            self.assertEqual(len(names), 3)
            self.assertEqual(self.staging(root, env), [])

    @with_transaction()
    def test_pain_rollback(self):
        """T6: rollback before the commit: nothing in OUT_PAIN, staging
        empty, message Waiting, entry Error"""
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            _, message = self.payable_group(env)
            with self.exchange(root):
                self.pain_collect([env['directory']])
                entry, = self.pain_entries(env['directory'])

                def broken(cls, messages):
                    self.assertEqual(len(self.staging(root, env)), 1)
                    raise RuntimeError("server stopped")
                with patch.object(Message, 'do', classmethod(broken)):
                    feedback = self.pain_call('submit', [entry])
            entry = type(entry)(entry.id)
            self.assertEqual(entry.state, 'error')
            self.assertIn('server stopped', entry.message_text)
            self.assertEqual(feedback.error, [entry.id])
            self.assertEqual(self.out_pain(root, env), [])
            self.assertEqual(self.staging(root, env), [])
            message = Message(message.id)
            self.assertEqual(message.state, 'waiting')
            self.assertIsNone(message.banking_filename)

    @with_transaction()
    def test_pain_restart(self):
        """T7, T-W: abort after the commit before the rename: the next run
        renames once (Recovery); a different staging file is an error and
        nothing is submitted; a staging file without committed submission
        is removed"""
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            directory = env['directory']
            self.payable_group(env)
            self.payable_group(env)
            self.payable_group(env)
            staging = self.folder(root, directory, 'pain_staging_path')
            with self.exchange(root):
                self.pain_collect([directory])
                a, b, c = self.pain_entries(directory)
                with patch.object(pain_file.Processor, 'move',
                        lambda self, entry_id, recovery=False: None):
                    self.pain_call('submit', [a, b])
                self.assertEqual(self.out_pain(root, env), [])
                self.assertEqual(len(self.staging(root, env)), 2)
                a, b = type(a).browse([a.id, b.id])
                self.assertEqual((a.state, a.moved_at), ('submitted', None))
                # b: the staging file differs
                temp_b = files.staged_temp(staging, b.id)
                with open(os.path.join(staging, temp_b), 'ab') as file_:
                    file_.write(b' ')
                # c: staging file of a submission not committed
                files.write_staged(staging, 'CCT_X.xml', c.id, b'<x/>')

                feedback = self.pain_collect([directory])
                run = self.run_of(feedback)
                self.assertTrue(run.history)
                self.assertIn('Recovery', run.history)
                a, b, c = type(a).browse([a.id, b.id, c.id])
                self.assertEqual(self.out_pain(root, env), [a.filename])
                self.assertTrue(a.moved_at)
                self.assertEqual(b.state, 'error')
                self.assertIn('differs', b.message_text)
                self.assertEqual(c.state, 'ready')
                # b stays in the staging folder for the user, c is removed
                self.assertEqual(self.staging(root, env), [temp_b])

                # the next run does not submit a again
                feedback = self.pain_collect([directory])
                self.assertEqual(self.out_pain(root, env), [a.filename])

    @unittest.skipUnless(
        os.environ.get('TRYTOND_DATABASE_URI', '').startswith('postgresql'),
        "advisory locks need PostgreSQL")
    @with_transaction()
    def test_pain_lock(self):
        "T9: a second run for the same directory is refused"
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            self.payable_group(env)
            with self.exchange(root):
                with lock.directory_lock(
                        env['directory'].id, 'pain') as locked:
                    self.assertTrue(locked)
                    feedback = self.pain_collect([env['directory']])
                    self.assertEqual(self.run_of(feedback).state, 'refused')
                    self.assertEqual(
                        self.pain_entries(env['directory']), [])
                feedback = self.pain_collect([env['directory']])
                self.assertEqual(self.run_of(feedback).state, 'done')

    @with_transaction()
    def test_pain_pickup(self):
        """T10: the banking software deletes: file removed -> Picked up;
        still there after the days -> warning; setting off -> only confirm;
        archive"""
        from .test_module import commit
        Directory = Pool().get('banking.folder')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root, pain_software_deletes=True)
            directory = env['directory']
            self.payable_group(env)
            self.payable_group(env)
            with self.exchange(root):
                self.pain_collect([directory])
                a, b = self.pain_entries(directory)
                self.pain_call('submit', [a, b])
                a, b = type(a).browse([a.id, b.id])
                out = self.folder(root, directory, 'pain_path')
                os.remove(os.path.join(out, a.filename))
                # confirm by hand is not possible with the setting on
                self.pain_call('confirm', [b])
                self.assertEqual(type(b)(b.id).state, 'submitted')
                feedback = self.pain_call('pickup', [a, b])
                a, b = type(a).browse([a.id, b.id])
                self.assertEqual(a.state, 'collected')
                self.assertTrue(a.collected_at)
                self.assertEqual((b.state, b.not_collected),
                    ('submitted', False))
                self.assertEqual(feedback.not_collected, [])

                # after the days still there: warning, flag, notification
                Directory.write([directory], {'pain_pickup_days': 0})
                commit()
                feedback = self.pain_call('pickup', [b])
                b = type(b)(b.id)
                self.assertEqual(b.state, 'submitted')
                self.assertTrue(b.not_collected)
                self.assertIn('not picked up', b.message_text)
                self.assertEqual(feedback.not_collected, [b.id])
                self.assertEqual(self.run_of(feedback).count_warning, 1)
                # the file is never touched
                self.assertEqual(self.out_pain(root, env), [b.filename])

                # setting off: only confirm
                Directory.write([directory], {'pain_software_deletes': False})
                commit()
                self.pain_call('pickup', [b])
                self.assertEqual(type(b)(b.id).state, 'submitted')
                self.pain_call('confirm', [b])
                b = type(b)(b.id)
                self.assertEqual((b.state, b.not_collected),
                    ('collected', False))
                self.pain_call('archive', [a, b])
                a, b = type(a).browse([a.id, b.id])
                self.assertEqual((a.state, b.state), ('archived', 'archived'))
                self.assertEqual(self.out_pain(root, env), [b.filename])

    @with_transaction()
    def test_pain_done_by_hand(self):
        """T11, T12: Done by hand warns when a directory is responsible;
        after the confirmation the entry becomes Error; in display mode no
        warning and no change"""
        from .test_module import as_user, commit, create_user, unique
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        Warning = pool.get('res.user.warning')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            _, message = self.payable_group(env)
            _, display = self.payable_group(env)
            user = create_user(
                unique('pain'), [env['company']], [PAYMENT])
            commit()
            with self.exchange(root):
                self.pain_collect([env['directory']])
                entry, other = self.pain_entries(env['directory'])
                with as_user(user):
                    with self.assertRaises(UserWarning) as cm:
                        Message.do([Message(message.id)])
                    self.assertIn('not been exported to the banking software',
                        str(cm.exception))
                    # the client skips the warning by RPC without access
                    # check
                    with Transaction().set_context(_check_access=False):
                        Warning.skip(cm.exception.name, True)
                    Message.do([Message(message.id)])
                commit()
            entry = type(entry)(entry.id)
            self.assertEqual(entry.state, 'error')
            self.assertEqual(entry.message_text, 'done by hand, not exported')
            self.assertEqual(Message(message.id).state, 'done')

            # T12: display mode, the standard unchanged
            from .test_module import banking_settings
            with banking_settings(roots=root, exchange='False'):
                with as_user(user):
                    Message.do([Message(display.id)])
                PainFile = pool.get('banking.payment.file')
                for function in ['check', 'submit', 'archive']:
                    with self.subTest(function=function):
                        with self.assertRaises(UserError):
                            PainFile.execute(function, [other])
                with self.assertRaises(UserError):
                    PainFile.collect_new([env['directory']])
            self.assertEqual(Message(display.id).state, 'done')
            self.assertEqual(type(other)(other.id).state, 'ready')
            self.assertEqual(type(other)(other.id).exchange_enabled, False)

    @with_transaction()
    def test_pain_changed(self):
        """T13: the message changed after the check: error; Reprocess checks
        again with the new checksum and submits the new content"""
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            _, message = self.payable_group(env)
            with self.exchange(root):
                self.pain_collect([env['directory']])
                entry, = self.pain_entries(env['directory'])
                old = entry.sha256
                new = pain_xml()
                self.set_message(Message(message.id), new)
                from .test_module import commit
                commit()
                self.pain_call('submit', [entry])
                entry = type(entry)(entry.id)
                self.assertEqual(entry.state, 'error')
                self.assertIn('changed since the check', entry.message_text)
                self.assertEqual(self.out_pain(root, env), [])

                self.pain_call('reprocess', [entry])
                entry = type(entry)(entry.id)
                self.assertEqual(entry.state, 'ready')
                self.assertNotEqual(entry.sha256, old)
                self.pain_call('submit', [entry])
                entry = type(entry)(entry.id)
                self.assertEqual(entry.state, 'submitted')
            path = os.path.join(
                self.folder(root, env['directory'], 'pain_path'),
                entry.filename)
            with open(path, 'rb') as file_:
                self.assertEqual(file_.read(), new)

    @with_transaction()
    def test_pain_discard(self):
        "Discard with reason, Reprocess needs a reason, Archive"
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            _, message = self.payable_group(env)
            with self.exchange(root):
                self.pain_collect([env['directory']])
                entry, = self.pain_entries(env['directory'])
                self.pain_call('discard', [entry], reason="Test")
                entry = type(entry)(entry.id)
                self.assertEqual((entry.state, entry.reason),
                    ('discarded', "Test"))
                self.assertEqual(message.state, 'waiting')
                self.pain_call('submit', [entry])
                self.assertEqual(type(entry)(entry.id).state, 'discarded')
                self.pain_call('reprocess', [entry], reason="Again")
                entry = type(entry)(entry.id)
                self.assertEqual(entry.state, 'ready')
                self.pain_call('discard', [entry], reason="Test")
                self.pain_call('archive', [entry])
                self.assertEqual(type(entry)(entry.id).state, 'archived')
            self.assertEqual(self.out_pain(root, env), [])

    @with_transaction()
    def test_pain_rights(self):
        """F12: read for payment and administration, nothing for
        accounting; written only by the system; never deleted"""
        from .test_module import as_user, create_user, unique
        PainFile = Pool().get('banking.payment.file')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            self.payable_group(env)
            with self.exchange(root):
                self.pain_collect([env['directory']])
            entry, = self.pain_entries(env['directory'])
            payment = create_user(unique('pay'), [env['company']], [PAYMENT])
            account = create_user(
                unique('acc'), [env['company']], ['account.group_account'])
            with as_user(payment):
                self.assertEqual(PainFile.search(
                        [('id', '=', entry.id)]), [entry])
                with self.assertRaises(AccessError):
                    PainFile.write([entry], {'state': 'new'})
                with self.assertRaises(AccessError):
                    PainFile.delete([entry])
            with as_user(account):
                with self.assertRaises(AccessError):
                    PainFile.search([('id', '=', entry.id)])
            with self.assertRaises(AccessError):
                PainFile.delete([entry])

    @with_transaction()
    def test_pain_names(self):
        """S05.2 (F13): labels Prepare Payment Files (OUT), Export, Ready to
        Export, Exported, Export Automatically, lists (IN) / (OUT) in the
        code and in de.po; technical names and stored values unchanged"""
        pool = Pool()
        ModelData = pool.get('ir.model.data')
        Menu = pool.get('ir.ui.menu')
        Run = pool.get('banking.run')
        PainFile = pool.get('banking.payment.file')
        Directory = pool.get('banking.folder')
        for xml_id, name in [
                ('menu_camt_file_form', "Statement Files (IN)"),
                ('menu_camt_file_collect', "Fetch Statement Files (IN)"),
                ('menu_pain_file_form', "Payment Files (OUT)"),
                ('menu_pain_file_collect', "Prepare Payment Files (OUT)"),
                ]:
            with self.subTest(xml_id=xml_id):
                self.assertEqual(Menu(ModelData.get_id(
                            'account_banking_folder', xml_id)).name, name)
        states = dict(PainFile.fields_get(['state'])['state']['selection'])
        self.assertEqual(
            (states['ready'], states['submitted']),
            ("Ready to Export", "Exported"))
        functions = dict(
            Run.fields_get(['function'])['function']['selection'])
        self.assertEqual(
            (functions['pain_collect'], functions['pain_submit']),
            ("Prepare Payment Files (OUT)", "Export"))
        strings = Directory.fields_get(
            ['pain_auto_export', 'pain_export', 'camt_import'])
        self.assertEqual(
            [strings[n]['string'] for n in [
                    'pain_auto_export', 'pain_export', 'camt_import']],
            ["Export Automatically", "Export Payments", "Import Statements"])
        # F14: run function of camt with "(IN)"
        self.assertEqual(
            functions['camt_collect'], "Fetch Statement Files (IN)")
        path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), 'locale', 'de.po')
        with open(path, encoding='utf-8') as file_:
            po = file_.read()
        for msgstr in [
                'Auszugsdateien (IN)', 'Auszugsdateien abrufen (IN)',
                'Zahlungsdateien (OUT)',
                'Zahlungsdateien bereitstellen (OUT)', 'Exportieren',
                'Bereit zum Export', 'Exportiert',
                'Automatisch exportieren', 'Zahlungen exportieren',
                'Kontoauszüge importieren',
                'Zwischenordner Zahlungen (Staging)',
                'Banking-Austausch ausführen',
                'Zahlungen für die Banking-Software verarbeiten (pain)']:
            with self.subTest(msgstr=msgstr):
                self.assertIn('msgstr "%s"' % msgstr, po)
        for old in [
                'Bereit zur Übergabe', 'Zahlungsdateien erfassen',
                'Automatisch übergeben', 'msgstr "Übergeben"',
                'Zahlungen übergeben', 'Kontoauszüge einlesen',
                'Bereitstellungsordner', 'Staging-Ordner',
                # S05.3 (F16): camt "importiert/importieren"
                'eingelesen', 'einlesen', 'Einlesen']:
            with self.subTest(old=old):
                self.assertNotIn(old, po)
        # S05.3 (F16): hints of the notifications
        self.assertIn(
            'msgstr ""\n"exportiert: %(count)s – bitte in der '
            'Banking-Software autorisieren und "\n"senden"', po)
        self.assertIn(
            'msgstr "importiert: %(count)s – bitte Kontoauszug prüfen und '
            'buchen"', po)
