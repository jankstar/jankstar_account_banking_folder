# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Optional XSD check (working paper S11, T1-T9, T11): the schemas are
small invented XSD files written into temporary folders, nothing from the
network. XsdFilesTestCase runs without database, XsdTestMixin is mixed
into AccountBankingFolderTestCase."""
import contextlib
import os
import tempfile
import time
import unittest

from trytond.modules.account_banking_folder.core import xsd
from trytond.modules.account_banking_folder.tests import camt_data
from trytond.pool import Pool
from trytond.pyson import PYSONDecoder
from trytond.tests.test_tryton import with_transaction
from trytond.transaction import Transaction

LOGGER = 'trytond.modules.account_banking_folder'
CAMT_NS = 'urn:iso:std:iso:20022:tech:xsd:camt.053.001.08'
PAIN_NS = 'urn:iso:std:iso:20022:tech:xsd:pain.001.001.03'
#: any content below Document
ANY = (
    '<xs:element name="Document"><xs:complexType><xs:sequence>'
    '<xs:any namespace="##any" processContents="skip" minOccurs="0" '
    'maxOccurs="unbounded"/></xs:sequence></xs:complexType></xs:element>')
#: Document must hold the element Required (no invented file has it)
STRICT = (
    '<xs:element name="Document"><xs:complexType><xs:sequence>'
    '<xs:element name="Required" type="xs:string"/>'
    '</xs:sequence></xs:complexType></xs:element>')


def schema(namespace, body, before=''):
    "Bytes of an invented XSD with the targetNamespace"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>%s'
        '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" '
        'targetNamespace="%s" xmlns="%s" elementFormDefault="qualified">'
        '%s</xs:schema>' % (before, namespace, namespace, body)).encode()


def write(folder, name, data):
    with open(os.path.join(folder, name), 'wb') as file_:
        file_.write(data)


class XsdFilesTestCase(unittest.TestCase):
    "core/xsd.py without database"

    def test_valid_one_of_two(self):
        "T4 (F1): valid when it passes at least one schema of the namespace"
        with tempfile.TemporaryDirectory() as folder:
            write(folder, 'a_strict.xsd', schema(CAMT_NS, STRICT))
            write(folder, 'b_any.xsd', schema(CAMT_NS, ANY))
            schemas = xsd.load(folder)
            self.assertEqual(schemas.count, 2)
            self.assertEqual(schemas.namespaces, [CAMT_NS])
            data = camt_data.camt_xml([camt_data.statement(
                        camt_data.iban(4711))])
            result = xsd.validate(schemas, data)
            self.assertEqual(
                (result.state, result.schema), (xsd.VALID, 'b_any.xsd'))
            os.remove(os.path.join(folder, 'b_any.xsd'))
            result = xsd.validate(xsd.load(folder), data)
            self.assertEqual(result.state, xsd.DEVIATION)
            (name, messages), = result.errors
            self.assertEqual(name, 'a_strict.xsd')
            self.assertTrue(messages)
            self.assertTrue(all(isinstance(line, int) for line, _ in messages))

    def test_no_schema(self):
        "X1 (F4): no schema for the namespace, or not XML: not checked"
        with tempfile.TemporaryDirectory() as folder:
            write(folder, 'pain.xsd', schema(PAIN_NS, ANY))
            schemas = xsd.load(folder)
            data = camt_data.camt_xml([camt_data.statement(
                        camt_data.iban(4711))])
            result = xsd.validate(schemas, data)
            self.assertEqual(
                (result.state, result.namespace), (xsd.NOT_CHECKED, CAMT_NS))
            self.assertEqual(
                xsd.validate(schemas, b'<Document').state, xsd.NOT_CHECKED)

    def test_messages_limited(self):
        "F6: at most 5 messages per schema; text cut at 2000 characters"
        with tempfile.TemporaryDirectory() as folder:
            body = (
                '<xs:element name="Document"><xs:complexType><xs:sequence>'
                '<xs:element name="A" type="xs:int" maxOccurs="unbounded"/>'
                '</xs:sequence></xs:complexType></xs:element>')
            write(folder, 'int.xsd', schema('urn:example:int', body))
            data = ('<Document xmlns="urn:example:int">%s</Document>' % (
                    ''.join('<A>x%s</A>' % i for i in range(9)))).encode()
            result = xsd.validate(xsd.load(folder), data)
            (_, messages), = result.errors
            self.assertEqual(len(messages), xsd.MAX_PER_SCHEMA)
        self.assertEqual(len(xsd.truncate('x' * 3000)), xsd.MAX_ENTRY)
        self.assertEqual(xsd.truncate('short'), 'short')

    def test_folder_unusable(self):
        "T2 (F2): missing, relative, a file: FolderError"
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'file.xsd')
            write(folder, 'file.xsd', schema(CAMT_NS, ANY))
            for value, code in [
                    (os.path.join(folder, 'missing'), xsd.MISSING),
                    ('relative/xsd', xsd.NOT_ABSOLUTE),
                    (path, xsd.NOT_FOLDER),
                    ]:
                with self.subTest(value=value):
                    with self.assertRaises(xsd.FolderError) as cm:
                        xsd.load(value)
                    self.assertEqual(cm.exception.code, code)

    def test_not_loaded(self):
        """T7: an XSD that cannot be loaded is noted and ignored; the others
        are loaded; only *.xsd, not recursive"""
        with tempfile.TemporaryDirectory() as folder:
            write(folder, 'good.xsd', schema(CAMT_NS, ANY))
            write(folder, 'broken.xsd', b'<xs:schema')
            write(folder, 'other.xsd', b'<root/>')
            write(folder, 'invalid.xsd', schema(
                    CAMT_NS, '<xs:element name="X" type="unknown"/>'))
            write(folder, 'readme.txt', b'no schema')
            os.mkdir(os.path.join(folder, 'sub'))
            write(os.path.join(folder, 'sub'), 'deep.xsd',
                schema('urn:deep', ANY))
            schemas = xsd.load(folder)
            self.assertEqual(
                {n: [s for s, _ in v]
                    for n, v in schemas.by_namespace.items()},
                {CAMT_NS: ['good.xsd']})
            self.assertEqual(
                sorted((n, c) for n, c, _ in schemas.failed), [
                    ('broken.xsd', xsd.SYNTAX),
                    ('invalid.xsd', xsd.INVALID),
                    ('other.xsd', xsd.NOT_SCHEMA),
                    ])

    def test_no_network(self):
        """T8: an XSD with an external import, an include outside the
        folder or entities is not loaded and nothing is fetched; an include
        from the same folder is loaded"""
        with tempfile.TemporaryDirectory() as base:
            folder = os.path.join(base, 'xsd')
            os.mkdir(folder)
            write(base, 'outside.xsd', schema('urn:outside', ANY))
            write(folder, 'part.xsd', schema('urn:part', ANY))
            write(folder, 'main.xsd', schema(
                    'urn:part', '<xs:include schemaLocation="part.xsd"/>'))
            write(folder, 'net.xsd', schema('urn:net', (
                        '<xs:import namespace="urn:remote" schemaLocation='
                        '"http://example.invalid/remote.xsd"/>') + ANY))
            write(folder, 'up.xsd', schema('urn:outside', (
                        '<xs:include schemaLocation="../outside.xsd"/>')))
            write(folder, 'entity.xsd', schema(
                    'urn:entity', '<xs:annotation><xs:documentation>&e;'
                    '</xs:documentation></xs:annotation>' + ANY,
                    before='<!DOCTYPE xs:schema [<!ENTITY e SYSTEM '
                    '"http://example.invalid/e.txt">]>'))
            write(folder, 'dtd.xsd', schema(
                    'urn:dtd', ANY, before='<!DOCTYPE xs:schema SYSTEM '
                    '"http://example.invalid/schema.dtd">'))
            start = time.monotonic()
            schemas = xsd.load(folder)
            # no network wait (an attempt would at least resolve the name)
            self.assertLess(time.monotonic() - start, 5)
            self.assertEqual(
                {n: [s for s, _ in v]
                    for n, v in schemas.by_namespace.items()},
                {'urn:part': ['main.xsd', 'part.xsd']})
            failed = {n: (c, d) for n, c, d in schemas.failed}
            self.assertEqual(failed['net.xsd'][0], xsd.OUTSIDE)
            self.assertIn('http://example.invalid/remote.xsd',
                failed['net.xsd'][1])
            self.assertEqual(failed['up.xsd'][0], xsd.OUTSIDE)
            self.assertEqual(failed['entity.xsd'][0], xsd.DTD)
            self.assertEqual(failed['dtd.xsd'][0], xsd.DTD)


class XsdTestMixin:
    "S11 tests with database"

    @contextlib.contextmanager
    def xsd_folder(self, **files):
        """A temporary XSD folder with the files {name: bytes} as option
        xsd_dir for the block"""
        from .test_module import banking_settings
        with tempfile.TemporaryDirectory() as folder:
            for name, data in files.items():
                write(folder, name, data)
            with banking_settings(xsd_dir=folder):
                yield folder

    def history(self, feedback):
        return self.run_of(feedback).history

    def review(self, model, xml_id, ids):
        "ids of the entries in the tab To Review"
        pool = Pool()
        ModelData = pool.get('ir.model.data')
        ActionDomain = pool.get('ir.action.act_window.domain')
        Model = pool.get(model)
        action = ActionDomain(
            ModelData.get_id('account_banking_folder', xml_id))
        domain = PYSONDecoder({}).decode(action.domain)
        return [r.id for r in Model.search(
                [('id', 'in', ids), domain])]

    def camt_entry(self, root, **values):
        "A directory with one invented camt.053 file in IN_CAMT"
        directory, ((_, _, _, iban),) = self.camt_setup(root, **values)
        data = camt_data.camt_xml([camt_data.statement(iban)])
        self.put(root, directory, 'a.xml', data)
        return directory, data

    @with_transaction()
    def test_xsd_off(self):
        "T1: without xsd_dir as before, not checked"
        from .test_module import banking_settings
        with tempfile.TemporaryDirectory() as root:
            directory, _ = self.camt_entry(root)
            with self.exchange(root), banking_settings(xsd_dir=None):
                feedback = self.collect([directory])
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'ready')
            self.assertEqual(entry.xsd_state, 'not_checked')
            self.assertIsNone(entry.xsd_schema)
            self.assertNotIn('XSD', self.history(feedback))
            self.assertEqual(feedback.xsd, [])

    @with_transaction()
    def test_xsd_folder_unusable(self):
        """T2 (F2): xsd_dir missing or not absolute: no check, warning in
        the run and in the log"""
        from .test_module import banking_settings, commit
        CamtFile = Pool().get('banking.statement.file')
        with tempfile.TemporaryDirectory() as root:
            for value, reason in [
                    (os.path.join(root, 'no_xsd'), 'it does not exist'),
                    ('xsd', 'not an absolute path'),
                    ]:
                with self.subTest(value=value):
                    directory, _ = self.camt_entry(root)
                    with self.exchange(root), \
                            banking_settings(xsd_dir=value), \
                            self.assertLogs(LOGGER, 'DEBUG') as logs:
                        feedback = CamtFile.collect_new([directory])
                    commit()
                    entry, = self.entries(directory)
                    self.assertEqual(entry.state, 'ready')
                    self.assertEqual(entry.xsd_state, 'not_checked')
                    history = self.history(feedback)
                    self.assertIn('[Warning]', history)
                    self.assertIn(
                        'cannot be used (%s); no XSD check' % reason,
                        history)
                    self.assertTrue(any(
                            line.startswith('WARNING') and 'XSD folder' in line
                            for line in logs.output))

    @with_transaction()
    def test_xsd_valid(self):
        """T3, T4: valid against one of two schemas, name at the entry;
        X1 (F4): no schema for the namespace = note in the run only"""
        with tempfile.TemporaryDirectory() as root:
            directory, _ = self.camt_entry(root)
            with self.exchange(root), self.xsd_folder(**{
                        'camt_strict.xsd': schema(CAMT_NS, STRICT),
                        'camt_any.xsd': schema(CAMT_NS, ANY),
                        }):
                feedback = self.collect([directory])
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'ready')
            self.assertEqual(
                (entry.xsd_state, entry.xsd_schema, entry.xsd_message),
                ('valid', 'camt_any.xsd', None))
            self.assertIn(
                'XSD: valid according to "camt_any.xsd"',
                self.history(feedback))
            self.assertEqual(feedback.xsd, [])

            directory, _ = self.camt_entry(root)
            with self.exchange(root), self.xsd_folder(**{
                        'pain.xsd': schema(PAIN_NS, ANY)}):
                feedback = self.collect([directory])
            entry, = self.entries(directory)
            self.assertEqual(
                (entry.state, entry.xsd_state), ('ready', 'not_checked'))
            self.assertIn(
                'without XSD check (no schema for the namespace "%s")'
                % CAMT_NS, self.history(feedback))
            self.assertEqual(feedback.xsd, [])
            self.assertEqual(self.run_of(feedback).count_warning, 0)

    @with_transaction()
    def test_xsd_camt_deviation(self):
        """T5: Checked with deviation, no automatic Assign or Import (also
        with Import Automatically), tab To Review, notification; Assign
        and Continue by hand hold it; Continue despite XSD Deviation
        imports"""
        from .test_module import commit
        pool = Pool()
        CamtFile = pool.get('banking.statement.file')
        with tempfile.TemporaryDirectory() as root:
            directory, data = self.camt_entry(root, camt_auto_import=True)
            transaction = Transaction()
            with self.exchange(root), self.xsd_folder(**{
                        'camt_strict.xsd': schema(CAMT_NS, STRICT)}):
                del transaction.user_notifications[:]
                with self.assertLogs(LOGGER, 'DEBUG'):
                    feedback, = CamtFile.process_directories(
                        [directory], trigger='list')
                notification, = transaction.user_notifications
                self.assertEqual(notification.icon, 'tryton-warning')
                self.assertEqual(
                    notification.description, "new: 1, XSD deviation: 1")
                commit()
                entry, = self.entries(directory)
                self.assertEqual(entry.state, 'checked')
                self.assertEqual(entry.xsd_state, 'deviation')
                self.assertIsNone(entry.xsd_schema)
                self.assertIn('camt_strict.xsd, line ', entry.xsd_message)
                self.assertIn('XSD deviation: valid against none of the 1 '
                    'schema(s)', entry.message)
                self.assertEqual(list(entry.statements), [])
                self.assertEqual(feedback.xsd, [entry.id])
                history = self.history(feedback)
                self.assertIn('[Warning]', history)
                self.assertIn('camt_strict.xsd, line ', history)
                self.assertEqual(self.review(
                        'banking.statement.file',
                        'act_camt_file_form_domain_review',
                        [entry.id]), [entry.id])
                self.assertEqual(self.listing(root, directory, 'camt_path'),
                    ['a.xml'])

                # by hand without confirmation: held
                for function in ['assign', 'proceed']:
                    feedback = self.call(function, [entry])
                    entry, = self.entries(directory)
                    self.assertEqual(entry.state, 'checked')
                    self.assertIn('XSD deviation: not processed further',
                        self.history(feedback))
                # the next tick does not process it again
                with self.assertLogs(LOGGER, 'DEBUG'):
                    feedback, = CamtFile.process_directories(
                        [directory], trigger='cron')
                commit()
                self.assertEqual(feedback.xsd, [])
                self.assertEqual(
                    self.entries(directory)[0].state, 'checked')

                # Continue despite XSD Deviation (confirmed)
                feedback = self.call('proceed', [entry], xsd_confirmed=True)
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'imported')
            self.assertEqual(entry.xsd_state, 'deviation')
            self.assertEqual(len(entry.statements), 1)
            history = self.history(feedback)
            self.assertEqual(history.count(
                    'continued despite the XSD deviation'), 1)
            self.assertEqual(
                self.listing(root, directory, 'camt_archive_path'),
                ['a.xml'])
            with open(os.path.join(root, entry.target_path), 'rb') as file_:
                self.assertEqual(file_.read(), data)
            self.assertEqual(self.review(
                    'banking.statement.file',
                    'act_camt_file_form_domain_review', [entry.id]), [])

    @with_transaction()
    def test_xsd_pain_deviation(self):
        """T6 (F3): Ready to Export with deviation, the cron does not
        export it with Export Automatically, Export by hand holds it,
        Export despite XSD Deviation writes exactly the bytes of the
        message"""
        from .test_module import commit
        pool = Pool()
        PainFile = pool.get('banking.payment.file')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root, pain_auto_export=True)
            directory = env['directory']
            _, message = self.payable_group(env)
            with self.exchange(root), self.xsd_folder(**{
                        'pain_strict.xsd': schema(PAIN_NS, STRICT)}):
                with self.assertLogs(LOGGER, 'DEBUG'):
                    feedback, = PainFile.process_directories(
                        [directory], trigger='cron')
                commit()
                entry, = self.pain_entries(directory)
                self.assertEqual(entry.state, 'ready')
                self.assertEqual(entry.xsd_state, 'deviation')
                self.assertIn('pain_strict.xsd, line ', entry.xsd_message)
                self.assertIn('XSD deviation', entry.message_text)
                self.assertEqual(feedback.xsd, [entry.id])
                self.assertEqual(feedback.action, [])
                self.assertEqual(
                    [m for m, c in feedback._parts(0, 0) if c], [
                        'account_banking_folder.msg_notify_new',
                        'account_banking_folder.msg_notify_xsd'])
                self.assertEqual(self.out_pain(root, env), [])
                self.assertEqual(self.review(
                        'banking.payment.file',
                        'act_pain_file_form_domain_review',
                        [entry.id]), [entry.id])

                feedback = self.pain_call('submit', [entry])
                entry, = self.pain_entries(directory)
                self.assertEqual(entry.state, 'ready')
                self.assertIn('XSD deviation: not exported',
                    self.history(feedback))
                self.assertEqual(self.out_pain(root, env), [])

                self.pain_call('submit', [entry], xsd_confirmed=True)
            entry, = self.pain_entries(directory)
            self.assertEqual(entry.state, 'submitted')
            self.assertEqual(self.out_pain(root, env), [entry.filename])
            message = Pool().get('account.payment.sepa.message')(message.id)
            self.assertEqual(message.state, 'done')
            path = os.path.join(
                self.folder(root, directory, 'pain_path'), entry.filename)
            with open(path, 'rb') as file_:
                self.assertEqual(file_.read(), message.message)

    def reprocess_visible(self, Model, state, xsd_state):
        "PYSON of the button Reprocess for the state and the XSD mark"
        from trytond.pyson import PYSONEncoder
        decoder = PYSONDecoder({
                'state': state, 'xsd_state': xsd_state,
                'exchange_enabled': True})
        return not decoder.decode(PYSONEncoder().encode(
                Model._buttons['reprocess']['invisible']))

    @with_transaction()
    def test_xsd_reprocess(self):
        """T9, S11.1 (F11): Reprocess from Checked with an XSD deviation,
        without reason, checks against the current content of the XSD
        folder; without deviation Reprocess from Checked stays refused"""
        pool = Pool()
        CamtFile = pool.get('banking.statement.file')
        with tempfile.TemporaryDirectory() as root:
            directory, _ = self.camt_entry(root)
            with self.exchange(root), self.xsd_folder(**{
                        'camt.xsd': schema(CAMT_NS, STRICT)}) as folder:
                self.collect([directory])
                entry, = self.entries(directory)
                self.assertEqual(
                    (entry.state, entry.xsd_state), ('checked', 'deviation'))
                self.assertTrue(self.reprocess_visible(
                        CamtFile, 'checked', 'deviation'))
                # still the same XSD: checked again, still held
                self.call('reprocess', [entry])
                entry, = self.entries(directory)
                self.assertEqual(
                    (entry.state, entry.xsd_state), ('checked', 'deviation'))
                # the XSD is replaced: valid, then on by the rules
                write(folder, 'camt.xsd', schema(CAMT_NS, ANY))
                feedback = self.call('reprocess', [entry])
            entry, = self.entries(directory)
            self.assertEqual(
                (entry.state, entry.xsd_state, entry.xsd_schema,
                    entry.xsd_message, entry.message, entry.reason),
                ('ready', 'valid', 'camt.xsd', None, None, None))
            self.assertIn('XSD: valid according to "camt.xsd"',
                self.history(feedback))

            # without deviation: not from Checked
            directory, _ = self.camt_entry(root)
            with self.exchange(root), self.xsd_folder(**{
                        'camt.xsd': schema(CAMT_NS, ANY)}):
                self.collect([directory])
                entry, = self.entries(directory)
                self.assertEqual(
                    (entry.state, entry.xsd_state), ('ready', 'valid'))
            for state, xsd_state in [
                    ('checked', 'valid'), ('checked', 'not_checked'),
                    ('ready', 'deviation'), ('new', 'deviation')]:
                with self.subTest(state=state, xsd_state=xsd_state):
                    self.assertFalse(self.reprocess_visible(
                            CamtFile, state, xsd_state))
            self.assertTrue(self.reprocess_visible(
                    CamtFile, 'error', 'valid'))
            with self.exchange(root):
                feedback = self.call('reprocess', [entry])
            entry, = self.entries(directory)
            self.assertEqual(entry.state, 'ready')
            self.assertIn('state Ready to Import', self.history(feedback))

    @with_transaction()
    def test_xsd_pain_reprocess(self):
        """S11.1 (F11): Reprocess from Ready to Export with an XSD deviation
        checks against the current XSD folder; without deviation refused"""
        pool = Pool()
        PainFile = pool.get('banking.payment.file')
        with tempfile.TemporaryDirectory() as root:
            env = self.pain_setup(root)
            directory = env['directory']
            self.payable_group(env)
            with self.exchange(root), self.xsd_folder(**{
                        'pain.xsd': schema(PAIN_NS, STRICT)}) as folder:
                self.pain_collect([directory])
                entry, = self.pain_entries(directory)
                self.assertEqual(
                    (entry.state, entry.xsd_state), ('ready', 'deviation'))
                self.assertTrue(self.reprocess_visible(
                        PainFile, 'ready', 'deviation'))
                write(folder, 'pain.xsd', schema(PAIN_NS, ANY))
                self.pain_call('reprocess', [entry])
                entry, = self.pain_entries(directory)
                self.assertEqual(
                    (entry.state, entry.xsd_state, entry.xsd_schema,
                        entry.xsd_message, entry.message_text),
                    ('ready', 'valid', 'pain.xsd', None, None))
                # without deviation: not from Ready to Export
                self.assertFalse(self.reprocess_visible(
                        PainFile, 'ready', 'valid'))
                feedback = self.pain_call('reprocess', [entry])
                self.assertIn('state Ready to Export', self.history(feedback))
            entry, = self.pain_entries(directory)
            self.assertEqual(entry.state, 'ready')
            self.assertEqual(self.out_pain(root, env), [])

    @with_transaction()
    def test_xsd_reprocess_wizard(self):
        """S11.1 (F11): the wizard Reprocess takes a checked entry with
        deviation without reason, not one without deviation"""
        from .test_module import (
            as_user, commit, create_user, unique, wizard_rpc)
        with tempfile.TemporaryDirectory() as root:
            directory, _ = self.camt_entry(root)
            with self.exchange(root), self.xsd_folder(**{
                        'camt.xsd': schema(CAMT_NS, STRICT)}):
                self.collect([directory])
            entry, = self.entries(directory)
            self.put(root, directory, 'b.xml', camt_data.camt_xml([
                        camt_data.statement(entry.account_numbers)]))
            with self.exchange(root):
                self.collect([directory])
            entry, valid = self.entries(directory)
            self.assertEqual(
                (entry.state, valid.state), ('checked', 'ready'))
            user = create_user(
                unique('xsdre'), list(directory.companies),
                ['account_statement.group_statement'])
            commit()
            with self.exchange(root), as_user(user):
                views, _, _ = wizard_rpc(
                    'banking.statement.file.reprocess',
                    records=[entry, valid], model='banking.statement.file')
            defaults = views[0]['defaults']
            self.assertEqual(defaults['files'], [entry.id])
            self.assertFalse(defaults['reason_required'])

    @with_transaction()
    def test_xsd_check_directories(self):
        """T11 (F7): Check Folders reports the XSD folder (readable,
        schemas, namespaces, XSD not loaded); nothing written"""
        from .test_module import banking_settings, commit, snapshot, unique
        company, = self.run_companies(1)
        directory = self.create_directory([company], unique('ChkXsd'))
        commit()
        with tempfile.TemporaryDirectory() as root, \
                self.xsd_folder(**{
                    'camt.xsd': schema(CAMT_NS, ANY),
                    'pain.xsd': schema(PAIN_NS, ANY),
                    'broken.xsd': b'<xs:schema',
                    }) as folder:
            before = snapshot(folder)
            with banking_settings(roots=root, exchange='True'):
                result = self.check_wizard([directory])
            self.assertEqual(snapshot(folder), before)
        paragraph = result['result'].split('\n\n')[-1]
        self.assertEqual(paragraph.splitlines(), [
                "XSD check",
                '- XSD folder "%s": readable, 2 schema(s), namespaces: '
                '%s, %s' % (folder, CAMT_NS, PAIN_NS),
                paragraph.splitlines()[2],
                ])
        self.assertIn('XSD "broken.xsd" not loaded and ignored',
            paragraph.splitlines()[2])
        run, = [Pool().get('banking.run')(r) for r in result['runs']]
        self.assertIn('readable, 2 schema(s)', run.history)
        self.assertEqual(run.count_warning, 1)
