# This file is part of the account_de_sfirm module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Cross-check of the user interface (working paper S06): rights matrix per
group (4.2, F5, F8) and terms of the translation (4.3, D13, F3, F7); mixed
into AccountDeSfirmTestCase."""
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
    }
R, RWC = 'r', 'rwc'
#: specification ch. 7 (rights), F8: model -> {user: permissions}; missing
#: user = no access; delete for nobody (D7)
MODELS = {
    'sfirm.directory': {'admin': RWC, 'statement': R, 'payment': R},
    'sfirm.directory-company.company': {
        'admin': R, 'statement': R, 'payment': R},
    'sfirm.directory-bank.account': {
        'admin': R, 'statement': R, 'payment': R},
    'sfirm.run': {'admin': R, 'statement': R, 'payment': R},
    'sfirm.run-company.company': {'admin': R, 'statement': R, 'payment': R},
    'sfirm.camt.file': {'admin': R, 'statement': R},
    'sfirm.camt.file-company.company': {'admin': R, 'statement': R},
    'sfirm.run-sfirm.camt.file': {'admin': R, 'statement': R},
    'sfirm.pain.file': {'admin': R, 'payment': R},
    'sfirm.run-sfirm.pain.file': {'admin': R, 'payment': R},
    }
CAMT = {'admin', 'statement'}
PAIN = {'admin', 'payment'}
OPERATE = {'admin', 'statement', 'payment'}
#: buttons: (model, name) -> users
BUTTONS = {
    ('sfirm.directory', 'check_directories'): {'admin'},
    ('sfirm.directory', 'archive'): {'admin'},
    ('sfirm.directory', 'reactivate'): {'admin'},
    ('sfirm.run', 'acknowledge'): OPERATE,
    }
BUTTONS.update({('sfirm.camt.file', name): CAMT for name in [
            'check', 'assign', 'import_', 'proceed', 'proceed_xsd', 'archive',
            'discard', 'reprocess']})
BUTTONS.update({('sfirm.pain.file', name): PAIN for name in [
            'check', 'submit', 'submit_xsd', 'check_pickup', 'confirm_pickup',
            'archive', 'discard', 'reprocess']})
#: wizards: (name, model of a call from the list or xml id of the menu
#: action) -> users; the client sends the action of a menu entry
WIZARDS = {
    ('sfirm.directory.check', 'sfirm.directory'): {'admin'},
    ('sfirm.directory.archive', 'sfirm.directory'): {'admin'},
    ('sfirm.run.acknowledge', 'sfirm.run'): OPERATE,
    ('sfirm.camt.file.collect', 'wizard_camt_file_collect_menu'): CAMT,
    ('sfirm.camt.file.collect', 'sfirm.camt.file'): CAMT,
    ('sfirm.camt.file.discard', 'sfirm.camt.file'): CAMT,
    ('sfirm.camt.file.reprocess', 'sfirm.camt.file'): CAMT,
    ('sfirm.pain.file.collect', 'wizard_pain_file_collect_menu'): PAIN,
    ('sfirm.pain.file.collect', 'sfirm.pain.file'): PAIN,
    ('sfirm.pain.file.submit', 'sfirm.pain.file'): PAIN,
    ('sfirm.pain.file.discard', 'sfirm.pain.file'): PAIN,
    ('sfirm.pain.file.reprocess', 'sfirm.pain.file'): PAIN,
    ('sfirm.exchange.run', 'wizard_exchange_run'): OPERATE,
    }
#: menus (xml id) -> users
MENUS = {
    'menu_sfirm_configuration': {'admin'},
    'menu_directory_form': {'admin'},
    'menu_sfirm': OPERATE,
    'menu_exchange_run': OPERATE,
    'menu_camt_file_form': CAMT,
    'menu_camt_file_collect': CAMT,
    'menu_pain_file_form': PAIN,
    'menu_pain_file_collect': PAIN,
    'menu_run_form': OPERATE,
    }

#: D13: binding German terms (exact entries of de.po)
TERMS = [
    "Austauschverzeichnis", "SFirm-Auszugsdateien (IN)",
    "Auszugsdateien abrufen (IN)", "Auszugsdateien verarbeiten",
    "Kontoauszüge importieren", "Importieren", "Importiert",
    "SFirm-Zahlungsdateien (OUT)", "Zahlungsdateien bereitstellen (OUT)",
    "Zahlungsdateien verarbeiten", "Zahlungen exportieren", "Exportieren",
    "Exportiert", "Bereit zum Export", "Zwischenordner Zahlungen (Staging)",
    "SFirm-Austausch ausführen", "Vormerkposten (camt.052)",
    "Sammlerauflösung (camt.054)", "Teilweise verbucht", "Abgeschlossen",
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


def po_path():
    return os.path.join(
        os.path.dirname(os.path.dirname(__file__)), 'locale', 'de.po')


class UiTestMixin:
    "Tests of block S06"

    def matrix_users(self):
        from .test_module import create_user, unique
        company, = self.run_companies(1)
        return {
            key: create_user(unique('ui' + key), [company], groups)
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
            ModelData.get_id('account_de_sfirm', xml_id): xml_id
            for xml_id in MENUS}
        for key, user in users.items():
            with as_user(user):
                groups = set(User.get_groups())
                access = ModelAccess.get_access(list(MODELS))
                for model, rows in MODELS.items():
                    expected = rows.get(key, '')
                    with self.subTest(user=key, model=model):
                        self.assertEqual(
                            {mode for mode in ['read', 'write', 'create',
                                    'delete'] if access[model][mode]},
                            {{'r': 'read', 'w': 'write', 'c': 'create'}[c]
                                for c in expected})
                for (model, name), allowed in BUTTONS.items():
                    with self.subTest(user=key, button=(model, name)):
                        button_groups = Button.get_groups(model, name)
                        self.assertTrue(button_groups)
                        self.assertEqual(
                            bool(button_groups & groups), key in allowed)
                for (name, model), allowed in WIZARDS.items():
                    Wizard = pool.get(name, type='wizard')
                    if model.startswith('sfirm.'):
                        context = {'active_model': model}
                    else:
                        context = {'action_id': ModelData.get_id(
                                'account_de_sfirm', model)}
                    with self.subTest(user=key, wizard=(name, model)), \
                            Transaction().set_context(**context):
                        try:
                            Wizard.check_access()
                        except AccessError:
                            granted = False
                        else:
                            granted = True
                        self.assertEqual(granted, key in allowed)
                visible = {
                    menus[m.id] for m in Menu.search(
                        [('id', 'in', list(menus))])}
                with self.subTest(user=key, menus=True):
                    self.assertEqual(
                        visible,
                        {m for m, allowed in MENUS.items() if key in allowed})

    @with_transaction()
    def test_rights_run_tabs(self):
        """F8: the run shows the statement files only to admin and
        statement, the payment files only to admin and payment (the
        standard removes relation fields without read access)"""
        from .test_module import as_user
        Run = Pool().get('sfirm.run')
        users = self.matrix_users()
        for key in ['admin', 'statement', 'payment']:
            with self.subTest(user=key), as_user(users[key]):
                fields = Run.fields_view_get(view_type='form')['fields']
                self.assertEqual('camt_files' in fields, key in CAMT)
                self.assertEqual('pain_files' in fields, key in PAIN)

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
                        'sfirm.camt.file' in entry.msgctxt
                        or ':msg_camt_' in entry.msgctxt, entry.msgctxt)
                self.assertIsNone(BRITISH.search(entry.msgid))
                self.assertTrue(entry.msgstr)
        titles = {
            e.msgctxt.rsplit(':', 1)[-1]: e.msgstr for e in po
            if e.msgctxt.endswith('_notify_label')}
        self.assertEqual(titles, {
                'msg_camt_notify_label': "SFirm-Auszugsdateien (IN)",
                'msg_pain_notify_label': "SFirm-Zahlungsdateien (OUT)",
                })
        exported = polib.pofile(Translation.translation_export(
                'en', 'account_de_sfirm').decode('utf-8'))
        keys = {(e.msgctxt, e.msgid) for e in po}
        missing = sorted(
            (e.msgctxt, e.msgid) for e in exported
            if (e.msgctxt, e.msgid) not in keys)
        self.assertEqual(missing, [])
