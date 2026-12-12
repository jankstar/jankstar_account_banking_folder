# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Cross-check of the user interface (working paper S06): rights matrix per
group (4.2, F5, F8) and terms of the translation (4.3, D13, F3, F7); mixed
into AccountBankingFolderTestCase."""
import os
import re

import polib

from trytond.model.exceptions import AccessError
from trytond.pool import Pool
from trytond.tests.test_tryton import with_transaction
from trytond.transaction import Transaction

ADMIN = 'account.group_account_admin'
STATEMENT = 'account_statement.group_statement'
PAYMENT = 'account_payment.group_payment'
ACCOUNT = 'account.group_account'

#: users of the matrix: the group of the row; statement and payment users
#: also have Accounting, which the standard needs for the menu Financial
#: (Accounting itself grants nothing of the module, see the row account)
USERS = {
    'admin': [ADMIN],
    'statement': [STATEMENT, ACCOUNT],
    'payment': [PAYMENT, ACCOUNT],
    'account': [ACCOUNT],
    'none': [],
    'administrator': [],
    }
#: user with the mark Administrator and without groups (S10): everything
#: the standard allows; deleting is refused by the models (D7)
ADMINISTRATOR = 'administrator'
MODES = {'r': 'read', 'w': 'write', 'c': 'create', 'd': 'delete'}
R, RWC = 'r', 'rwc'
#: specification ch. 7 (rights), F8: model -> {user: permissions}; missing
#: user = no access; delete for nobody (D7)
MODELS = {
    'banking.folder': {'admin': RWC, 'statement': R, 'payment': R},
    'banking.folder-company.company': {
        'admin': R, 'statement': R, 'payment': R},
    'banking.folder-bank.account': {
        'admin': R, 'statement': R, 'payment': R},
    'banking.run': {'admin': R, 'statement': R, 'payment': R},
    'banking.run-company.company': {'admin': R, 'statement': R, 'payment': R},
    'banking.statement.file': {'admin': R, 'statement': R},
    'banking.statement.file-company.company': {'admin': R, 'statement': R},
    'banking.run-banking.statement.file': {'admin': R, 'statement': R},
    'banking.payment.file': {'admin': R, 'payment': R},
    'banking.run-banking.payment.file': {'admin': R, 'payment': R},
    }
CAMT = {'admin', 'statement'}
PAIN = {'admin', 'payment'}
OPERATE = {'admin', 'statement', 'payment'}
#: buttons: (model, name) -> users
BUTTONS = {
    ('banking.folder', 'check_directories'): {'admin'},
    ('banking.folder', 'archive'): {'admin'},
    ('banking.folder', 'reactivate'): {'admin'},
    ('banking.run', 'acknowledge'): OPERATE,
    }
BUTTONS.update({('banking.statement.file', name): CAMT for name in [
            'check', 'assign', 'import_', 'proceed', 'proceed_xsd', 'archive',
            'discard', 'reprocess']})
BUTTONS.update({('banking.payment.file', name): PAIN for name in [
            'check', 'submit', 'submit_xsd', 'check_pickup', 'confirm_pickup',
            'archive', 'discard', 'reprocess']})
#: wizards: (name, model of a call from the list or xml id of the menu
#: action) -> users; the client sends the action of a menu entry
WIZARDS = {
    ('banking.folder.check', 'banking.folder'): {'admin'},
    ('banking.folder.archive', 'banking.folder'): {'admin'},
    ('banking.run.acknowledge', 'banking.run'): OPERATE,
    ('banking.statement.file.collect', 'wizard_camt_file_collect_menu'): CAMT,
    ('banking.statement.file.collect', 'banking.statement.file'): CAMT,
    ('banking.statement.file.discard', 'banking.statement.file'): CAMT,
    ('banking.statement.file.reprocess', 'banking.statement.file'): CAMT,
    ('banking.payment.file.collect', 'wizard_pain_file_collect_menu'): PAIN,
    ('banking.payment.file.collect', 'banking.payment.file'): PAIN,
    ('banking.payment.file.submit', 'banking.payment.file'): PAIN,
    ('banking.payment.file.discard', 'banking.payment.file'): PAIN,
    ('banking.payment.file.reprocess', 'banking.payment.file'): PAIN,
    ('banking.exchange.run', 'wizard_exchange_run'): OPERATE,
    }
#: menus (xml id) -> users
MENUS = {
    'menu_banking_configuration': {'admin'},
    'menu_directory_form': {'admin'},
    'menu_banking': OPERATE,
    'menu_exchange_run': OPERATE,
    'menu_camt_file_form': CAMT,
    'menu_camt_file_collect': CAMT,
    'menu_pain_file_form': PAIN,
    'menu_pain_file_collect': PAIN,
    'menu_run_form': OPERATE,
    }

#: D13: binding German terms (exact entries of de.po)
TERMS = [
    "Austauschverzeichnis", "Auszugsdateien (IN)",
    "Auszugsdateien abrufen (IN)", "Auszugsdateien verarbeiten",
    "Kontoauszüge importieren", "Importieren", "Importiert",
    "Zahlungsdateien (OUT)", "Zahlungsdateien bereitstellen (OUT)",
    "Zahlungsdateien verarbeiten", "Zahlungen exportieren", "Exportieren",
    "Exportiert", "Bereit zum Export", "Zwischenordner Zahlungen (Staging)",
    "Banking-Austausch ausführen", "Vormerkposten (camt.052)",
    "Sammlerauflösung (camt.054)", "Teilweise verbucht", "Abgeschlossen",
    # S12 (4.2)
    "Banking", "Austauschverzeichnisse", "Banking-Läufe", "Abgeholt",
    "Banking-Software löscht übernommene Dateien", "Banking-Status",
    ]
#: 4.3: remains with the meaning of pain or replaced terms (case ignored)
FORBIDDEN = [
    'übergeb', 'übergab', 'übergabe', 'eingelesen', 'einlesen',
    'bereitstellungsordner', 'staging-ordner', 'ausgewählt',
    ]
#: F3: British spellings; the Tryton standard writes American English
BRITISH = re.compile(
    r'authoris|recognis|organis|summaris|initialis|normalis|colour|'
    r'behaviour|acknowledgement|centre\b|licence', re.I)


#: S12 (F6, T2, T3): the name of the banking software the module was first
#: written for, in two parts so that this file does not hold it either
FORMER_NAME = 'sf' + 'irm'
#: S12 (F6): at most one example sentence in doc/ may name it
DOC_EXAMPLES = 1
#: S12 (T2): not checked: the specification (not part of the module),
#: version control, caches and build results
UNCHECKED = {'specs', '__pycache__', 'build', 'dist', '_build'}
#: S09 (4.3): modules of the standard whose German labels the
#: documentation quotes
DOC_PO_MODULES = [
    'ir', 'res', 'modules/party', 'modules/account',
    'modules/account_statement', 'modules/account_payment',
    'modules/account_payment_sepa']
#: S09 (4.3): "(German *label*)", also over line breaks
GERMAN = re.compile(r'German\s+\*([^*]+)\*')


def module_path(*parts):
    return os.path.join(os.path.dirname(os.path.dirname(__file__)), *parts)


def po_path():
    return module_path('locale', 'de.po')


def doc_files():
    "S09: the pages of the documentation and the README"
    folder = module_path('doc')
    return [os.path.join(folder, n) for n in sorted(os.listdir(folder))
        if n.endswith('.rst')] + [module_path('README.rst')]


def module_files():
    "S12 (T2): the text files of the module with their path below it"
    root = module_path()
    for base, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs
            if d not in UNCHECKED and not d.startswith('.')
            and not d.endswith('.egg-info'))
        for name in sorted(names):
            path = os.path.join(base, name)
            try:
                with open(path, encoding='utf-8') as file:
                    text = file.read()
            except (UnicodeDecodeError, OSError):
                continue
            yield os.path.relpath(path, root), text


def german_labels():
    """S09: German labels of the module and of the standard modules quoted
    in the documentation, "%(count)s" written as N"""
    import trytond
    paths = [po_path()] + [
        os.path.join(os.path.dirname(trytond.__file__), m, 'locale', 'de.po')
        for m in DOC_PO_MODULES]
    labels = set()
    for path in paths:
        for entry in polib.pofile(path):
            labels.add(' '.join(
                    entry.msgstr.replace('%(count)s', 'N').split()))
    return labels


class UiTestMixin:
    "Tests of block S06"

    def matrix_users(self):
        from .test_module import create_user, unique
        company, = self.run_companies(1)
        return {
            key: create_user(
                unique('ui' + key), [company], groups,
                administrator=key == ADMINISTRATOR)
            for key, groups in USERS.items()}

    @with_transaction()
    def test_rights_matrix(self):
        """S06 4.2 (F5, F8): per group the menus, the access per model, the
        buttons and the wizards as in specification ch. 7"""
        from .test_module import as_user
        pool = Pool()
        ModelAccess = pool.get('ir.model.access')
        Button = pool.get('ir.model.button')
        User = pool.get('res.user')
        Menu = pool.get('ir.ui.menu')
        ModelData = pool.get('ir.model.data')
        users = self.matrix_users()
        menus = {
            ModelData.get_id('account_banking_folder', xml_id): xml_id
            for xml_id in MENUS}
        for key, user in users.items():
            with as_user(user):
                groups = set(User.get_groups())
                administrator = User.is_administrator()
                self.assertEqual(administrator, key == ADMINISTRATOR)
                if administrator:
                    self.assertEqual(groups, set())
                access = ModelAccess.get_access(list(MODELS))
                for model, rows in MODELS.items():
                    expected = 'rwcd' if administrator else rows.get(key, '')
                    with self.subTest(user=key, model=model):
                        self.assertEqual(
                            {mode for mode in ['read', 'write', 'create',
                                    'delete'] if access[model][mode]},
                            {MODES[c] for c in expected})
                for (model, name), allowed in BUTTONS.items():
                    with self.subTest(user=key, button=(model, name)):
                        button_groups = Button.get_groups(model, name)
                        self.assertTrue(button_groups)
                        self.assertEqual(
                            administrator or bool(button_groups & groups),
                            administrator or key in allowed)
                for (name, model), allowed in WIZARDS.items():
                    Wizard = pool.get(name, type='wizard')
                    if model.startswith('banking.'):
                        context = {'active_model': model}
                    else:
                        context = {'action_id': ModelData.get_id(
                                'account_banking_folder', model)}
                    with self.subTest(user=key, wizard=(name, model)), \
                            Transaction().set_context(**context):
                        try:
                            Wizard.check_access()
                        except AccessError:
                            granted = False
                        else:
                            granted = True
                        self.assertEqual(
                            granted, administrator or key in allowed)
                visible = {
                    menus[m.id] for m in Menu.search(
                        [('id', 'in', list(menus))])}
                with self.subTest(user=key, menus=True):
                    self.assertEqual(
                        visible,
                        {m for m, allowed in MENUS.items()
                            if administrator or key in allowed})

    @with_transaction()
    def test_rights_run_tabs(self):
        """F8: the run shows the statement files only to admin and
        statement, the payment files only to admin and payment (the
        standard removes relation fields without read access)"""
        from .test_module import as_user
        Run = Pool().get('banking.run')
        users = self.matrix_users()
        for key in ['admin', 'statement', 'payment', ADMINISTRATOR]:
            with self.subTest(user=key), as_user(users[key]):
                fields = Run.fields_view_get(view_type='form')['fields']
                administrator = key == ADMINISTRATOR
                self.assertEqual(
                    'camt_files' in fields, administrator or key in CAMT)
                self.assertEqual(
                    'pain_files' in fields, administrator or key in PAIN)

    @with_transaction()
    def test_terms(self):
        """S06 4.3 (D13, F3, F7): binding terms present, no forbidden
        remains, camt "erfasst" only for camt, American spelling of the
        English sources, notification titles with (IN)/(OUT), de.po
        complete"""
        pool = Pool()
        Translation = pool.get('ir.translation')
        po = polib.pofile(po_path())
        strings = {e.msgstr for e in po}
        for term in TERMS:
            with self.subTest(term=term):
                self.assertIn(term, strings)
        for entry in po:
            text = entry.msgstr.lower()
            with self.subTest(msgctxt=entry.msgctxt, msgid=entry.msgid):
                for word in FORBIDDEN:
                    self.assertNotIn(word, text)
                if 'erfass' in text:
                    self.assertTrue(
                        'banking.statement.file' in entry.msgctxt
                        or ':msg_camt_' in entry.msgctxt, entry.msgctxt)
                self.assertIsNone(BRITISH.search(entry.msgid))
                self.assertTrue(entry.msgstr)
        titles = {
            e.msgctxt.rsplit(':', 1)[-1]: e.msgstr for e in po
            if e.msgctxt.endswith('_notify_label')}
        self.assertEqual(titles, {
                'msg_camt_notify_label': "Auszugsdateien (IN)",
                'msg_pain_notify_label': "Zahlungsdateien (OUT)",
                })
        exported = polib.pofile(Translation.translation_export(
                'en', 'account_banking_folder').decode('utf-8'))
        keys = {(e.msgctxt, e.msgid) for e in po}
        missing = sorted(
            (e.msgctxt, e.msgid) for e in exported
            if (e.msgctxt, e.msgid) not in keys)
        self.assertEqual(missing, [])

    @with_transaction()
    def test_view_terms(self):
        """S09.1 (F10): every label of the forms and lists of the module
        (tabs, groups, column titles, help texts) is translated in de.po,
        and de.po holds no label that the views no longer have; the
        view strings are exported only after "Set Translations"
        (ir.translation.set, set_view), as in the standard"""
        pool = Pool()
        Translation = pool.get('ir.translation')
        TranslationSet = pool.get('ir.translation.set', type='wizard')
        session_id, _, _ = TranslationSet.create()
        TranslationSet(session_id).set_view()
        exported = {
            (e.msgctxt, e.msgid) for e in polib.pofile(
                Translation.translation_export(
                    'en', 'account_banking_folder').decode('utf-8'))
            if e.msgctxt.startswith('view:')}
        self.assertTrue(exported)
        po = {
            (e.msgctxt, e.msgid): e.msgstr for e in polib.pofile(po_path())
            if e.msgctxt.startswith('view:')}
        self.assertEqual(sorted(exported - set(po)), [])
        self.assertEqual(sorted(set(po) - exported), [])
        for key, msgstr in po.items():
            with self.subTest(view=key):
                self.assertTrue(msgstr)
                self.assertNotEqual(msgstr, key[1])

    def test_doc_terms(self):
        """S09 (T2, 4.3): the documentation in doc/ and the README hold no
        forbidden term (D13), no British
        spelling, and every German label in parentheses is a label of
        de.po of the module or of the standard"""
        labels = german_labels()
        for path in doc_files():
            with open(path, encoding='utf-8') as file:
                text = file.read()
            name = os.path.basename(path)
            for word in FORBIDDEN:
                with self.subTest(file=name, word=word):
                    self.assertNotIn(word, text.lower())
            with self.subTest(file=name, spelling='American'):
                self.assertIsNone(BRITISH.search(text))
            for match in GERMAN.finditer(text):
                label = ' '.join(match.group(1).split())
                for part in label.split(' › '):
                    with self.subTest(file=name, label=part):
                        self.assertIn(part, labels)

    def test_former_name(self):
        """S12 (F6, T2, T3): the name of the former banking software is
        nowhere in the module (file names, code, views, messages, de.po,
        tests, README, CLAUDE.md) except at most one example sentence in
        doc/; the specification is not checked"""
        examples = []
        for name, text in module_files():
            with self.subTest(file=name):
                self.assertNotIn(FORMER_NAME, name.lower())
            lines = [n for n, line in enumerate(text.splitlines(), 1)
                if FORMER_NAME in line.lower()]
            if name.startswith('doc' + os.sep):
                examples.extend((name, n) for n in lines)
            else:
                with self.subTest(file=name):
                    self.assertEqual(lines, [])
        self.assertLessEqual(len(examples), DOC_EXAMPLES, examples)
