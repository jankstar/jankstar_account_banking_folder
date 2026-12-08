# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Payment files banking.payment.file (working paper S05, D9, D12): every
outgoing SEPA message waiting in Tryton gets an entry with a state; each
step is a function of its own, started from the list for one or several
entries. Transport only (D12): the file in OUT_PAIN holds exactly the bytes
of the field message of the SEPA message, the module only chooses its name.
Per exchange directory a run under the advisory lock of the directory and
pain (D6); one transaction per entry and step; the file goes into the
staging folder before the commit and is renamed into OUT_PAIN after it
(D6 (4), N-11)."""
import datetime
import logging
import os
import re

from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.model import Index, ModelSQL, ModelView, Unique, fields
from trytond.modules.currency.fields import Monetary
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Bool, Eval, If
from trytond.tools import escape_wildcard
from trytond.tools import timezone as tz
from trytond.transaction import Transaction, without_check_access
from trytond.wizard import Button, StateTransition, StateView, Wizard

from ..core import config, files, process
from ..core.history import HistoryMixin
from ..core.process import NO_XSD_DEVIATION, Outcome, SystemMixin, XsdMixin
from ..log.run import LockedMixin
from . import documents

logger = logging.getLogger('trytond.modules.account_banking_folder')

#: 4.1
STATES = [
    ('new', "New"),
    ('ready', "Ready to Export"),
    ('submitted', "Exported"),
    ('collected', "Picked up"),
    ('archived', "Archived"),
    ('error', "Error"),
    ('duplicate', "Duplicate"),
    ('discarded', "Discarded"),
    ]
#: tab "To Review" (4.1)
REVIEW_STATES = ['error', 'duplicate', 'discarded']
KINDS = [
    (None, ""),
    ('payable', "Credit Transfer"),
    ('receivable', "Direct Debit"),
    ]
FAMILIES = [
    (None, ""),
    ('pain.001', "pain.001"),
    ('pain.008', "pain.008"),
    ]
#: functions of the direction pain in the run log (S08 F2)
FUNCTIONS = [
    ('pain_collect', "Prepare Payment Files (OUT)"),
    ('pain_check', "Check"),
    ('pain_submit', "Export"),
    ('pain_pickup', "Check Pickup"),
    ('pain_confirm', "Confirm Pickup"),
    ('pain_archive', "Archive"),
    ('pain_discard', "Discard"),
    ('pain_reprocess', "Reprocess"),
    ('pain_process', "Process Payment Files"),
    ]
#: states each function works on (4.2)
FUNCTION_STATES = {
    'check': ['new'],
    'submit': ['ready'],
    'pickup': ['submitted'],
    'confirm': ['submitted'],
    'archive': ['collected'] + REVIEW_STATES,
    'discard': ['new', 'ready', 'error'],
    'reprocess': ['error', 'discarded'],
    }
#: functions of the buttons -> functions of the processor
BUTTON_FUNCTIONS = {
    'check': 'check',
    'submit': 'submit',
    'check_pickup': 'pickup',
    'confirm_pickup': 'confirm',
    'archive': 'archive',
    }
#: context key of the module's own Done of the SEPA message (D9 (7)); keys
#: with "_" are removed from the context of a client call
SUBMIT_CONTEXT = '_banking_pain_submit'
#: S11.1 (F11): Reprocess also from this state with an XSD deviation
XSD_REPROCESS_STATE = 'ready'
#: S05.1: cron of the payment files
CRON_METHOD = 'banking.payment.file|cron_process_pain'
_DOCUMENT_ERRORS = {
    documents.MALFORMED: 'msg_pain_malformed',
    documents.NO_DOCUMENT: 'msg_pain_no_document',
    documents.UNKNOWN_FAMILY: 'msg_pain_unknown_family',
    }


def responsible_directory(message):
    """D4, F-PAIN-03: the active exchange directory with pain_export that
    holds the bank account of the payment journal, otherwise the one of the
    company of the message without bank accounts; None without payment
    group (F9) or directory"""
    pool = Pool()
    Group = pool.get('account.payment.group')
    Directory = pool.get('banking.folder')
    with without_check_access():
        group = message.origin
        if not isinstance(group, Group) or not message.company:
            return None
        number = group.journal.sepa_bank_account_number
        account = number.account if number else None
        directories = Directory.search([
                ('pain_export', '=', True),
                ('companies', '=', message.company.id),
                ], order=[('id', 'ASC')])
        if account:
            for directory in directories:
                if account in directory.bank_accounts:
                    return directory
        for directory in directories:
            if not directory.bank_accounts:
                return directory
    return None


class PainFile(
        SystemMixin, process.ProcessMixin, XsdMixin, HistoryMixin, ModelSQL,
        ModelView):
    __name__ = 'banking.payment.file'
    __string__ = "Payment File"
    _msg_access = 'account_banking_folder.msg_pain_access'

    directory = fields.Many2One(
        'banking.folder', "Exchange Folder", required=True,
        readonly=True, ondelete='RESTRICT')
    company = fields.Many2One(
        'company.company', "Company", required=True, readonly=True,
        ondelete='RESTRICT')
    message = fields.Many2One(
        'account.payment.sepa.message', "SEPA Message", required=True,
        readonly=True, ondelete='RESTRICT')
    group = fields.Many2One(
        'account.payment.group', "Payment Group", readonly=True,
        ondelete='RESTRICT')
    journal = fields.Many2One(
        'account.payment.journal', "Payment Journal", readonly=True,
        ondelete='RESTRICT')
    bank_account_number = fields.Char("Account", readonly=True)
    kind = fields.Selection(KINDS, "Kind", readonly=True, sort=False)
    family = fields.Selection(
        FAMILIES, "Family", readonly=True, sort=False,
        help="Message family from the namespace (format neutral, D12).")
    namespace = fields.Char("Namespace", readonly=True)
    payment_count = fields.Integer("Payments", readonly=True)
    currency = fields.Many2One(
        'currency.currency', "Currency", readonly=True, ondelete='RESTRICT')
    total_amount = Monetary(
        "Total Amount", currency='currency', digits='currency',
        readonly=True)
    message_id = fields.Char(
        "Message ID", readonly=True, help="GrpHdr/MsgId of the message.")
    payment_info_ids = fields.Text(
        "Payment Information IDs", readonly=True,
        help="PmtInf/PmtInfId of the message, one per line.")
    end_to_end_ids = fields.Text(
        "End to End IDs", readonly=True,
        help="EndToEndId of the message, one per line.")
    sha256 = fields.Char("SHA-256", readonly=True)
    size = fields.Integer("Size", readonly=True)
    filename = fields.Char(
        "File Name", readonly=True, help="Name of the file in OUT_PAIN.")
    state = fields.Selection(
        STATES, "State", required=True, readonly=True, sort=False)
    message_text = fields.Text("Message", readonly=True)
    reason = fields.Text(
        "Reason", readonly=True,
        help="Reason of the last Discard or Reprocess.")
    not_collected = fields.Boolean(
        "Not Picked up", readonly=True,
        help="The file is still in the payment folder after the days until "
        "the pickup warning.")
    detected_at = fields.DateTime("Prepared at", readonly=True)
    checked_at = fields.DateTime("Checked at", readonly=True)
    exported_at = fields.DateTime("Exported at", readonly=True)
    moved_at = fields.DateTime(
        "In Payment Folder since", readonly=True,
        help="When the file was renamed from the staging folder into the "
        "payment folder.")
    collected_at = fields.DateTime("Picked up at", readonly=True)
    archived_at = fields.DateTime("Archived at", readonly=True)
    runs = fields.Many2Many(
        'banking.run-banking.payment.file', 'file', 'run', "Runs",
        readonly=True)
    exchange_enabled = fields.Function(
        fields.Boolean("File Exchange"), 'get_exchange_enabled')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order = [
            ('detected_at', 'DESC'),
            ('id', 'DESC'),
            ]
        table = cls.__table__()
        cls._sql_constraints += [
            ('message_unique', Unique(table, table.message),
                'account_banking_folder.msg_pain_message_unique'),
            ]
        cls._sql_indexes.update({
                Index(table, (table.state, Index.Equality())),
                Index(table, (table.group, Index.Equality())),
                Index(table, (table.sha256, Index.Equality())),
                Index(table, (table.filename, Index.Equality())),
                })
        enabled = Eval('exchange_enabled', False)
        deviation = Eval('xsd_state') == 'deviation'

        def invisible(function, extra=None):
            states = ~Eval('state').in_(FUNCTION_STATES[function]) | ~enabled
            if extra is not None:
                states |= extra
            return states
        depends = ['state', 'exchange_enabled']
        cls._buttons.update({
                'check': {
                    'invisible': invisible('check'),
                    'depends': depends,
                    },
                'submit': {
                    'invisible': invisible('submit', deviation),
                    'depends': depends + ['xsd_state'],
                    },
                'submit_xsd': {
                    'invisible': invisible('submit', ~deviation),
                    'depends': depends + ['xsd_state'],
                    },
                'check_pickup': {
                    'invisible': invisible(
                        'pickup', ~Eval('software_deletes', False)),
                    'depends': depends + ['software_deletes'],
                    },
                'confirm_pickup': {
                    'invisible': invisible(
                        'confirm', Eval('software_deletes', False)),
                    'depends': depends + ['software_deletes'],
                    },
                'archive': {
                    'invisible': invisible('archive'),
                    'depends': depends,
                    },
                'discard': {
                    'invisible': invisible('discard'),
                    'depends': depends,
                    },
                'reprocess': {
                    'invisible': (
                        invisible('reprocess')
                        & ~((Eval('state') == XSD_REPROCESS_STATE)
                            & deviation & enabled)),
                    'depends': depends + ['xsd_state'],
                    },
                })

    software_deletes = fields.Function(
        fields.Boolean("Banking Software Deletes Picked up Files"),
        'get_software_deletes')

    @classmethod
    def default_state(cls):
        return 'new'

    @classmethod
    def default_not_collected(cls):
        return False

    state_string = state.translated('state')

    def get_rec_name(self, name):
        if self.filename:
            return self.filename
        if self.group:
            return self.group.rec_name
        return '(%s)' % self.id

    @classmethod
    def search_rec_name(cls, name, clause):
        _, operator, value = clause[:3]
        if operator.startswith('!') or operator.startswith('not '):
            bool_op = 'AND'
        else:
            bool_op = 'OR'
        return [bool_op,
            ('filename', operator, value),
            ('group.rec_name', operator, value),
            ]

    @classmethod
    def view_attributes(cls):
        return super().view_attributes() + [
            ('/tree', 'visual',
                If(Eval('state') == 'error', 'danger',
                    If(Eval('state').in_(REVIEW_STATES)
                        | Eval('not_collected', False)
                        | ((Eval('state') == 'ready')
                            & (Eval('xsd_state') == 'deviation')),
                        'warning', ''))),
            ]

    @classmethod
    def get_exchange_enabled(cls, records, name):
        try:
            config.check_access()
        except UserError:
            enabled = False
        else:
            enabled = True
        return {r.id: enabled for r in records}

    def get_software_deletes(self, name):
        with without_check_access():
            return bool(self.directory.pain_software_deletes)

    @classmethod
    def _processor(cls):
        return Processor

    @classmethod
    def _feedback(cls):
        return Feedback

    # Functions of the list (4.2); each opens one run per directory

    @classmethod
    @ModelView.button
    def check(cls, records):
        "New -> Ready to Export / Duplicate / Error"
        cls.execute('check', records)

    @classmethod
    @ModelView.button
    def submit(cls, records):
        "Ready to Export -> Exported / Error"
        cls.execute('submit', records)

    @classmethod
    @ModelView.button
    def submit_xsd(cls, records):
        """S11 (F3): Export despite the XSD deviation, confirmed by the
        user; the file holds the bytes of the message (D12)"""
        cls.execute('submit', records, xsd_confirmed=True)

    @classmethod
    @ModelView.button
    def check_pickup(cls, records):
        "Exported -> Picked up when the banking software deleted the file"
        cls.execute('pickup', records)

    @classmethod
    @ModelView.button
    def confirm_pickup(cls, records):
        "Exported -> Picked up, by hand"
        cls.execute('confirm', records)

    @classmethod
    @ModelView.button
    def archive(cls, records):
        "Picked up, Error, Duplicate, Discarded -> Archived (only the state)"
        cls.execute('archive', records)

    @classmethod
    @ModelView.button_action('account_banking_folder.wizard_pain_file_discard')
    def discard(cls, records):
        "New, Ready to Export, Error -> Discarded, with reason"
        cls.check_exchange()

    @classmethod
    @ModelView.button_action(
        'account_banking_folder.wizard_pain_file_reprocess')
    def reprocess(cls, records):
        "Error, Discarded -> checked again"
        cls.check_exchange()

    @classmethod
    def cron_process_pain(cls, companies=None):
        """S05.1 cron "Process Payments for the Banking Software (pain)" (D9
        (4)): all active exchange directories with payment export, restricted
        to the companies of the job if it has any; one call per tick (ir.cron
        run_once of tasks/cron.py). Display mode (D10): ends at once without
        run and without error, one line in the server log."""
        if cls._cron_display_mode(CRON_METHOD):
            return []
        return cls.process_directories(
            cls.cron_directories(companies), trigger='cron')

    @classmethod
    def cron_directories(cls, companies=None):
        """Active exchange directories with payment export; with companies
        only those with at least one of them (D4); without the record
        rules (the system processes all entries)"""
        pool = Pool()
        Directory = pool.get('banking.folder')
        domain = [('pain_export', '=', True)]
        if companies:
            domain.append(('companies', 'in', list(companies)))
        with without_check_access():
            return Directory.search(
                domain, order=[('name', 'ASC'), ('id', 'ASC')])

    @classmethod
    def process_directories(cls, directories, trigger='cron'):
        """S05.1: per exchange directory one run "Process Payment Files"
        under the lock (D6) with restart (N-11): prepare and check new
        messages, export the entries Ready to Export only with Export
        Automatically, check the pickup when the banking software deletes
        the files (warning after the days), archive picked up entries after the
        grace period. An error in one directory does not stop the others
        (N-03). Notification (D10): for the scheduler to the subscribers of
        the job per directory, by hand to the user. Returns the feedback per
        directory."""
        return cls._process_directories(
            directories, 'process', trigger,
            'account_banking_folder.msg_pain_no_directory')

    @classmethod
    def collect_new(cls, directories, trigger='list'):
        """F8: Collect Payment Files: collect and check for the directories
        (one run per directory)"""
        return cls.run_directories(directories, 'collect', trigger)


class RunPainFile(LockedMixin, ModelSQL):
    "Entries a run has processed; protected like the run"
    __name__ = 'banking.run-banking.payment.file'
    __string__ = "Banking Run - Payment File"

    run = fields.Many2One(
        'banking.run', "Run", required=True, ondelete='CASCADE')
    file = fields.Many2One(
        'banking.payment.file', "Payment File", required=True,
        ondelete='CASCADE')


class Run(metaclass=PoolMeta):
    __name__ = 'banking.run'

    pain_files = fields.Many2Many(
        'banking.run-banking.payment.file', 'run', 'file', "Payment Files",
        readonly=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.add_functions(FUNCTIONS)


class Feedback(process.Feedback):
    """Entries for the notification (D10): new entries, duplicates,
    errors, not picked up, refused runs"""
    _model = 'banking.payment.file'
    _msg_notify = 'account_banking_folder.msg_pain_notify'
    _msg_notify_label = 'account_banking_folder.msg_pain_notify_label'
    _msg_notify_directory = 'account_banking_folder.msg_pain_notify_directory'
    #: S05.3 (F16): exported into OUT_PAIN (authorize and send in the
    #: banking software), Ready to Export without Export Automatically
    _msg_part_done = 'account_banking_folder.msg_notify_exported'
    _msg_part_action = 'account_banking_folder.msg_notify_to_export'
    _lists = process.Feedback._lists + ['not_collected']

    def __init__(self, trigger='list', directory=None):
        super().__init__(trigger, directory=directory)
        #: F6: submitted files still in OUT_PAIN after the days
        self.not_collected = []

    def _news(self):
        return super()._news() + [self.not_collected]

    def _attention(self):
        return self.not_collected + self.xsd

    def _warning(self, error, refused):
        return super()._warning(error, refused) or bool(self.not_collected)

    def _parts(self, error, refused):
        parts = super()._parts(error, refused)
        parts.insert(3, (
                'account_banking_folder.msg_notify_not_collected',
                self._count(self.not_collected)))
        return parts


class StagingDataManager:
    """D6 (4): removes the own staging files of a transaction that is rolled
    back (also when the commit fails); joined to the transaction of the
    step Submit"""

    def __init__(self):
        self.files = []

    def put(self, folder, name, key):
        self.files.append((folder, name, key))

    def __eq__(self, other):
        if not isinstance(other, StagingDataManager):
            return NotImplemented
        return True

    def abort(self, trans):
        self._remove()

    def tpc_begin(self, trans):
        pass

    def commit(self, trans):
        pass

    def tpc_vote(self, trans):
        pass

    def tpc_finish(self, trans):
        self.files = []

    def tpc_abort(self, trans):
        self._remove()

    def _remove(self):
        for folder, name, key in self.files:
            try:
                if files.remove_staged(folder, name, key):
                    logger.info(
                        "payment file %s: staging file %s removed "
                        "(rollback)", key, name)
            except OSError:
                logger.critical(
                    "payment file %s: staging file %s not removed",
                    key, name, exc_info=True)
        self.files = []


class Processor(process.Processor):
    """One run of a function for one exchange directory, direction pain (not
    a model)"""
    direction = 'pain'
    model = 'banking.payment.file'
    action_state = 'ready'
    auto_field = 'pain_auto_export'
    relation = 'banking.run-banking.payment.file'
    enabled_field = 'pain_export'
    folder_fields = ('pain_path', 'pain_staging_path')
    message_field = 'message_text'
    error_step_field = None
    function_states = FUNCTION_STATES
    review_states = REVIEW_STATES
    _msg_locked = 'account_banking_folder.msg_pain_locked'
    _msg_inactive = 'account_banking_folder.msg_pain_directory_inactive'
    _msg_xsd_held = 'account_banking_folder.msg_pain_xsd_held'
    xsd_hold_state = 'ready'
    #: S06 (D13): pain entries are prepared, not collected
    _msg_summary = 'account_banking_folder.msg_pain_summary'

    def _entry_name(self, entry):
        return entry.rec_name

    # Collect (– -> New)

    def collect(self, ids=None):
        "F8: Prepare Payment Files (OUT): collect, then check the new entries"
        self.collect_messages()
        self.check(self._read([('state', '=', 'new')]))

    def collect_messages(self):
        """Outgoing SEPA messages Waiting with a payment group (F9), created
        from pain_export_since, for which this directory is responsible
        (D4); at most one entry per message"""
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        PainFile = pool.get('banking.payment.file')
        directory = self.directory
        since = directory.pain_export_since
        if since is None:
            self.recorder.step(gettext(
                    'account_banking_folder.msg_pain_no_since',
                    directory=directory.rec_name), 'warning')
            return []
        created = []
        with self._transaction(), without_check_access():
            messages = Message.search([
                    ('type', '=', 'out'),
                    ('state', '=', 'waiting'),
                    ('company', 'in', [c.id for c in directory.companies]),
                    ('create_date', '>=', since),
                    ('origin', 'like', 'account.payment.group,%'),
                    ], order=[('id', 'ASC')])
            candidates = [
                m.id for m in messages
                if responsible_directory(m) == directory]
        for message_id in candidates:
            with self._transaction(), without_check_access(), \
                    Transaction().set_context(_log=True):
                if PainFile.search([('message', '=', message_id)], limit=1):
                    continue
                message = Message(message_id)
                entry, = PainFile.create([dict(
                            self._message_values(message),
                            directory=directory.id,
                            company=message.company.id,
                            message=message.id,
                            state='new',
                            detected_at=process.now())])
                self._link(entry.id)
                entry_id, name = entry.id, entry.rec_name
            created.append(entry_id)
            self.collected += 1
            self.recorder.step(gettext(
                    'account_banking_folder.msg_pain_collected', file=name))
        self.feedback.new.extend(created)
        if not created:
            self.recorder.step(
                gettext('account_banking_folder.msg_pain_no_files'))
        return created

    def _message_values(self, message):
        "Values of the payment group (4.4), shown in the list"
        group = message.origin
        journal = group.journal
        number = journal.sepa_bank_account_number
        return {
            'group': group.id,
            'journal': journal.id,
            'kind': group.kind,
            'bank_account_number': (
                number.number_compact if number else None),
            'payment_count': group.payment_count,
            'total_amount': group.payment_amount,
            'currency': group.currency.id if group.currency else None,
            }

    # Check (New -> Ready to Submit / Duplicate / Error)

    def check(self, ids):
        for entry_id in ids:
            self.step(entry_id, 'check', self._check)

    def _check(self, entry):
        skip = self._skip(entry, 'check')
        if skip:
            return skip
        message = entry.message
        # P1 (F5)
        failed = self._waiting(entry)
        if failed:
            return failed
        group = message.origin
        # P2-P4 (D12: family only)
        data = message.message
        try:
            info = documents.analyse(data)
        except documents.DocumentError as exception:
            return Outcome('error', gettext(
                    'account_banking_folder.'
                    + _DOCUMENT_ERRORS[exception.code],
                    detail=exception.detail), 'error')
        if documents.KINDS[info['family']] != group.kind:
            return Outcome('error', gettext(
                    'account_banking_folder.msg_pain_family_kind',
                    family=info['family'],
                    kind=dict(KINDS).get(group.kind, group.kind)), 'error')
        values = dict(self._message_values(message))
        # P5
        values.update({
                'family': info['family'],
                'namespace': info['namespace'],
                'message_id': info['message_id'],
                'payment_info_ids': '\n'.join(
                    info['payment_info_ids']) or None,
                'end_to_end_ids': '\n'.join(info['end_to_end_ids']) or None,
                'sha256': files.sha256(data),
                'size': len(data),
                'checked_at': process.now(),
                'not_collected': False,
                })
        # S11 (4.3): optional XSD check of the bytes of the message
        check = self.xsd_check(data)
        values.update(check.values)
        # P6 (D4): the directory is determined again
        directory = responsible_directory(message)
        if directory is None:
            return Outcome('error', gettext(
                    'account_banking_folder'
                    '.msg_pain_no_directory_responsible'),
                'error', values=values)
        text = None
        if directory != entry.directory:
            values['directory'] = directory.id
            text = gettext(
                'account_banking_folder.msg_pain_directory_changed',
                directory=directory.rec_name)
        # P7
        several = self._several(entry)
        if several:
            several.values.update(values)
            return several
        # P8
        duplicate = self._duplicate(entry, values)
        if duplicate:
            duplicate.values.update(values)
            if check.text:
                duplicate.details = [check.text] + check.details
            return duplicate
        return self.xsd_outcome('ready', check, values, text)

    def _waiting(self, entry):
        """P1 (F5): the message is still Waiting; done by hand without
        submission (D9 (7)) or otherwise not waiting = error"""
        message = entry.message
        if message.state == 'waiting':
            return None
        if message.state == 'done' and not message.banking_filename:
            return Outcome('error', gettext(
                    'account_banking_folder.msg_pain_done_by_hand'), 'error')
        return Outcome('error', gettext(
                'account_banking_folder.msg_pain_not_waiting',
                state=message.state_string), 'error')

    def _several(self, entry):
        """P7: a payment group with several waiting messages is not
        submitted (D9 (3))"""
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        group = entry.message.origin
        waiting = Message.search([
                ('origin', '=', str(group)),
                ('type', '=', 'out'),
                ('state', '=', 'waiting'),
                ])
        if len(waiting) > 1:
            return Outcome('error', gettext(
                    'account_banking_folder.msg_pain_several_messages',
                    group=group.rec_name, count=len(waiting)), 'error')
        return None

    def _duplicate(self, entry, values):
        """P8, D9 (3) (a)-(e), F11: already submitted message, payment
        group, payment, checksum, MsgId, PmtInfId or EndToEndId of a
        submitted file"""
        pool = Pool()
        PainFile = pool.get('banking.payment.file')
        Payment = pool.get('account.payment')
        message = entry.message
        group = message.origin

        def found(key, other):
            return Outcome('duplicate', gettext(
                    'account_banking_folder.msg_pain_duplicate_' + key,
                    other=other), 'warning')
        # (a)
        if message.banking_filename or entry.exported_at:
            return found('message', message.banking_filename or entry.filename)
        submitted = [
            ('id', '!=', entry.id),
            ('exported_at', '!=', None),
            ]
        # (b)
        others = PainFile.search(submitted + [('group', '=', group.id)],
            limit=1)
        if others:
            return found('group', others[0].rec_name)
        # (c) in Tryton 8.0 a payment belongs to one group, so this is (b)
        # for the payments; kept for D9 (3)
        payments = [p.id for p in group.payments]
        if payments:
            submitted_groups = [
                o.group.id for o in PainFile.search(submitted)
                if o.group and o.group != group]
            if submitted_groups and Payment.search([
                        ('id', 'in', payments),
                        ('group', 'in', submitted_groups),
                        ], limit=1):
                return found('payment', group.rec_name)
        # (d)
        others = PainFile.search(
            submitted + [('sha256', '=', values['sha256'])], limit=1)
        if others:
            return found('checksum', others[0].rec_name)
        # (e), F11
        if values['message_id']:
            others = PainFile.search(
                submitted + [('message_id', '=', values['message_id'])],
                limit=1)
            if others:
                return found('message_id', others[0].rec_name)
        for field in ['payment_info_ids', 'end_to_end_ids']:
            own = set((values[field] or '').split('\n')) - {''}
            if not own:
                continue
            clause = ['OR']
            for value in sorted(own):
                clause.append(
                    (field, 'like', '%' + escape_wildcard(value) + '%'))
            for other in PainFile.search(submitted + [clause]):
                common = own & set((getattr(other, field) or '').split('\n'))
                if common:
                    return Outcome('duplicate', gettext(
                            'account_banking_folder.msg_pain_duplicate_'
                            + field,
                            other=other.rec_name,
                            values=', '.join(sorted(common))), 'warning')
        return None

    # Submit (Ready to Submit -> Submitted / Error)

    def submit(self, ids, xsd_confirmed=False):
        """S11 (F3): an entry with an XSD deviation only when the user
        confirmed"""
        self.xsd_confirmed = xsd_confirmed
        for entry_id in ids:
            self.step(entry_id, 'submit', self._submit)

    def _submit(self, entry):
        """Under the lock (D6): P1, P6-P8 again, the same checksum as at the
        check (F5), file name (4.3), exactly the bytes of the message into
        the staging folder with fsync, fields at entry and message, Done
        through the standard transition; the rename into OUT_PAIN follows
        after the commit"""
        pool = Pool()
        Message = pool.get('account.payment.sepa.message')
        skip = self._skip(entry, 'submit') or self.xsd_held(entry)
        if skip:
            return skip
        message = entry.message
        failed = self._waiting(entry)
        if failed:
            return failed
        if responsible_directory(message) != self.directory:
            return Outcome('error', gettext(
                    'account_banking_folder'
                    '.msg_pain_directory_not_responsible',
                    directory=self.directory.rec_name), 'error')
        several = self._several(entry)
        if several:
            return several
        data = message.message
        checksum = files.sha256(data or b'')
        if checksum != entry.sha256:
            return Outcome('error', gettext(
                    'account_banking_folder.msg_pain_changed'), 'error')
        values = {
            'sha256': entry.sha256,
            'message_id': entry.message_id,
            'payment_info_ids': entry.payment_info_ids,
            'end_to_end_ids': entry.end_to_end_ids,
            }
        duplicate = self._duplicate(entry, values)
        if duplicate:
            return duplicate
        now = process.now()
        filename = self.filename(entry, now)
        staging = self.folders['pain_staging_path']
        manager = Transaction().join(StagingDataManager())
        manager.put(staging, filename, entry.id)
        files.write_staged(staging, filename, entry.id, data)
        Message.write([message], {
                'banking_file': entry.id,
                'banking_filename': filename,
                'banking_exported_at': now,
                'banking_sha256': checksum,
                })
        with Transaction().set_context(**{SUBMIT_CONTEXT: True}), \
                process.standard_call('msg_standard_do_message'):
            Message.do([message])
        return Outcome('submitted', gettext(
                'account_banking_folder.msg_pain_submitted',
                filename=filename),
            values={
                'filename': filename,
                'exported_at': now,
                'moved_at': None,
                'not_collected': False,
                }, move=True)

    def filename(self, entry, now):
        """4.3, F7: CCT|CDD_IBAN_YYYYMMDD_HHMMSS_NN.xml in the time zone of
        the company; NN the smallest number from 01 per prefix, IBAN and day
        that is used neither in the database nor in OUT_PAIN nor in the
        staging folder"""
        pool = Pool()
        PainFile = pool.get('banking.payment.file')
        Message = pool.get('account.payment.sepa.message')
        company = entry.company
        zone = (tz.get_tzinfo(company.timezone) if company.timezone
            else tz.SERVER)
        local = now.replace(tzinfo=tz.UTC).astimezone(zone)
        prefix = documents.PREFIXES[entry.family]
        iban = (entry.bank_account_number or '').replace(' ', '').upper()
        day = local.strftime('%Y%m%d')
        stem = '%s_%s_%s_' % (prefix, iban, day)
        pattern = re.compile(
            r'^%s\d{6}_(\d+)\.xml$' % re.escape(stem), re.IGNORECASE)
        like = escape_wildcard(stem) + '%'
        names = [f.filename for f in PainFile.search(
                [('filename', 'ilike', like)])]
        names += [m.banking_filename for m in Message.search(
                [('banking_filename', 'ilike', like)])]
        names += os.listdir(self.folders['pain_path'])
        names += [n for n, _, _ in files.staged_files(
                self.folders['pain_staging_path'])]
        used = set()
        for name in names:
            match = pattern.match(name or '')
            if match:
                used.add(int(match.group(1)))
        number = 1
        while number in used:
            number += 1
        return '%s%s_%02d.xml' % (stem, local.strftime('%H%M%S'), number)

    # Rename after the commit (D6 (4)) and recovery (N-11)

    def recover(self):
        """Remove own staging files without committed submission (rollback
        not finished), then rename the submitted files still in the staging
        folder (critical log entry, D6 (4))"""
        pool = Pool()
        PainFile = pool.get('banking.payment.file')
        staging = self.folders['pain_staging_path']
        pending = self._read([
                ('state', '=', 'submitted'),
                ('moved_at', '=', None),
                ])
        with self._transaction(), without_check_access():
            own = {e.id for e in PainFile.search([
                        ('directory', '=', self.directory.id)])}
        for name, key, temp in files.staged_files(staging):
            if key not in own or key in pending:
                continue
            files.remove_staged(staging, name, key)
            logger.warning(
                "payment file %s: staging file %s of a submission "
                "not committed removed", key, temp)
            self.recorder.recovery(gettext(
                    'account_banking_folder.msg_pain_staging_removed',
                    file=name))
        for entry_id in pending:
            self.move(entry_id, recovery=True)

    def move(self, entry_id, recovery=False):
        """Rename the staging file into OUT_PAIN, never overwriting (an
        existing target gives a new number, F-CAMT-17, N-02); the SHA-256 of
        the staging file must be that of the entry; the file is never
        written again"""
        pool = Pool()
        PainFile = pool.get('banking.payment.file')
        with self._transaction(), without_check_access():
            entry = PainFile(entry_id)
            name, checksum = entry.filename, entry.sha256
            if entry.state != 'submitted' or entry.moved_at or not name:
                return
        staging = self.folders['pain_staging_path']
        target = self.folders['pain_path']
        texts, level, values = [], 'info', None
        try:
            for _ in range(3):
                temp = files.staged_temp(staging, entry_id)
                result = files.rename_staged(
                    staging, temp, target, name, checksum)
                if result != files.TARGET_EXISTS:
                    break
                # first the new name in the database, then the rename: a
                # restart finds the staging file by its key
                new_name = self._rename_entry(entry_id)
                texts.append(gettext(
                        'account_banking_folder.msg_pain_target_exists',
                        file=name, new=new_name))
                level = 'warning'
                name = new_name
        except OSError as exception:
            result = None
            level = 'error'
            texts.append(gettext(
                    'account_banking_folder.msg_pain_rename_failed', file=name,
                    error=exception))
        if result == files.RENAMED:
            values = {'moved_at': process.now()}
            # S05.3 (F16): the file is in OUT_PAIN, the banking software
            # transfers it
            self.feedback.done.append(entry_id)
            texts.append(
                gettext('account_banking_folder.msg_pain_moved', file=name))
            if recovery:
                logger.critical(
                    "payment file %s: %s renamed into OUT_PAIN by the "
                    "restart", entry_id, name)
        elif result in {files.STAGED_MISSING, files.STAGED_CHANGED}:
            # the staging file is missing or differs: nothing submitted, the
            # user decides (N-11)
            level = 'error'
            texts.append(gettext(
                    'account_banking_folder.msg_pain_staged_missing'
                    if result == files.STAGED_MISSING
                    else 'account_banking_folder.msg_pain_staged_changed',
                    file=name))
            values = {'state': 'error'}
        elif result is not None:
            # still a target of the same name: left for the next run
            level = 'error'
        text = ' '.join(texts) or gettext(
            'account_banking_folder.msg_pain_target_exists', file=name,
            new='-')
        if level != 'info':
            logger.critical("payment file %s: %s", entry_id, text)
            values = dict(values or {}, message_text=text)
        if values:
            with self._transaction(), without_check_access(), \
                    Transaction().set_context(_log=True):
                PainFile.write([PainFile(entry_id)], values)
                self._link(entry_id)
        if recovery:
            self.recorder.recovery(text)
            if level in {'warning', 'error'}:
                self.recorder.count(**{level: 1})
        else:
            self.recorder.step(text, level)
        if level != 'info':
            self.results[entry_id] = level
        if level == 'error':
            self.feedback.error.append(entry_id)

    def _rename_entry(self, entry_id):
        """New file name for entry and message, committed before the
        rename"""
        pool = Pool()
        PainFile = pool.get('banking.payment.file')
        Message = pool.get('account.payment.sepa.message')
        with self._transaction(), without_check_access(), \
                Transaction().set_context(_log=True):
            entry = PainFile(entry_id)
            name = self.filename(entry, entry.exported_at)
            PainFile.write([entry], {'filename': name})
            Message.write([entry.message], {'banking_filename': name})
            self._link(entry_id)
        return name

    # Process (S05.1, cron and Run Banking Exchange)

    def process(self, ids=None):
        """D9 (4): prepare and check; export only with Export
        Automatically; check the pickup; archive after the grace period"""
        directory = self.directory
        self.collect()
        if directory.pain_auto_export:
            # S11 (F3): not with an XSD deviation
            self.submit(self._read([
                        ('state', '=', 'ready'), NO_XSD_DEVIATION]))
        if directory.pain_software_deletes:
            self.pickup(self._read([
                        ('state', '=', 'submitted'),
                        ('moved_at', '!=', None),
                        ]), quiet=True)
        self.archive_due()

    def archive_due(self):
        """Picked up -> Archived after pain_archive_days, only the
        state (D9 (2), (9)); problem entries are archived only by hand"""
        days = self.directory.pain_archive_days
        if days is None:
            return
        limit = process.now() - datetime.timedelta(days=days)
        for entry_id in self._read([
                    ('state', '=', 'collected'),
                    ('collected_at', '<=', limit),
                    ]):
            self.step(entry_id, 'archive', self._archive_due, days)

    def _archive_due(self, entry, days):
        if entry.state != 'collected':
            return Outcome(skipped=True)
        return Outcome('archived', gettext(
                'account_banking_folder.msg_camt_archived_due', days=days),
            values={'archived_at': process.now()})

    # Pickup (D9 (8))

    def pickup(self, ids, quiet=False):
        for entry_id in ids:
            self.step(entry_id, 'pickup', self._pickup, quiet)

    def _pickup(self, entry, quiet=False):
        """Only when the banking software deletes the picked up files: the file
        is no longer in OUT_PAIN -> Picked up; still there after the days ->
        warning (F6). The file is only looked at, never touched. quiet (the
        cron): no step for a file still there and no repeated warning."""
        skip = self._skip(entry, 'pickup')
        if skip:
            return skip
        directory = self.directory
        if not directory.pain_software_deletes:
            return Outcome(skipped=True, text=gettext(
                    'account_banking_folder.msg_pain_pickup_by_hand'))
        if not entry.moved_at:
            return Outcome(skipped=True, text=gettext(
                    'account_banking_folder.msg_pain_not_moved'))
        path = os.path.join(self.folders['pain_path'], entry.filename)
        if not os.path.lexists(path):
            return Outcome('collected', gettext(
                    'account_banking_folder.msg_pain_picked_up'), values={
                    'collected_at': process.now(),
                    'not_collected': False,
                    })
        days = directory.pain_pickup_days
        if (days is not None and entry.exported_at
                and entry.exported_at + datetime.timedelta(days=days)
                <= process.now()):
            text = gettext(
                'account_banking_folder.msg_pain_not_picked_up', days=days)
            if entry.not_collected and quiet:
                return Outcome(skipped=True)
            if not entry.not_collected:
                self.feedback.not_collected.append(entry.id)
            return Outcome(text=text, level='warning', values={
                    'not_collected': True,
                    'message_text': text,
                    })
        if quiet:
            return Outcome(skipped=True)
        return Outcome(skipped=True, text=gettext(
                'account_banking_folder.msg_pain_still_there'))

    def confirm(self, ids):
        for entry_id in ids:
            self.step(entry_id, 'confirm', self._confirm)

    def _confirm(self, entry):
        "Only when the banking software does not delete the files (D9 (8))"
        skip = self._skip(entry, 'confirm')
        if skip:
            return skip
        if self.directory.pain_software_deletes:
            return Outcome(skipped=True, text=gettext(
                    'account_banking_folder.msg_pain_pickup_automatic'))
        if not entry.moved_at:
            return Outcome(skipped=True, text=gettext(
                    'account_banking_folder.msg_pain_not_moved'))
        return Outcome('collected', gettext(
                'account_banking_folder.msg_pain_pickup_confirmed'), values={
                'collected_at': process.now(),
                'not_collected': False,
                'message_text': None,
                })

    # Archive, Discard, Reprocess

    def archive(self, ids):
        for entry_id in ids:
            self.step(entry_id, 'archive', self._archive)

    def _archive(self, entry):
        "Only the state; no archive folder for pain (D9 (9))"
        skip = self._skip(entry, 'archive')
        if skip:
            return skip
        values = {'archived_at': process.now()}
        if entry.state in REVIEW_STATES:
            values['message_text'] = entry.message_text
        return Outcome('archived', values=values)

    def discard(self, ids, reason=None):
        for entry_id in ids:
            self.step(entry_id, 'discard', self._discard, reason)

    def _discard(self, entry, reason):
        "The SEPA message stays unchanged in the standard"
        skip = self._skip(entry, 'discard')
        if skip:
            return skip
        return Outcome('discarded', gettext(
                'account_banking_folder.msg_camt_discarded', reason=reason),
            values={'reason': reason, 'message_text': None})

    def reprocess(self, ids, reason=None):
        """Error, Discarded -> checked again (new checksum) up to Ready to
        Submit"""
        for entry_id in ids:
            self.step(entry_id, 'reprocess', self._reprocess, reason)
        self.check(self._filter(ids, 'new'))

    def _reprocess(self, entry, reason):
        skip = self._skip_reprocess(entry)
        if skip:
            return skip
        values = {'message_text': None}
        if reason:
            values['reason'] = reason
        return Outcome('new', gettext(
                'account_banking_folder.msg_camt_reprocess',
                state=entry.state_string), values=values)


class PainFileCollectStart(ModelView):
    __name__ = 'banking.payment.file.collect.start'
    __string__ = "Prepare Payment Files (OUT)"

    directory = fields.Many2One(
        'banking.folder', "Exchange Folder",
        domain=[('pain_export', '=', True)],
        help="Leave empty for all exchange folders.")


class PainFileCollect(Wizard):
    "F8: Collect and check for one or all exchange directories"
    __name__ = 'banking.payment.file.collect'

    start = StateView(
        'banking.payment.file.collect.start',
        'account_banking_folder.pain_file_collect_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Prepare", 'collect', 'tryton-ok', default=True),
            ])
    collect = StateTransition()

    def default_start(self, fields):
        PainFile = Pool().get('banking.payment.file')
        PainFile.check_exchange()
        return {}

    def transition_collect(self):
        pool = Pool()
        PainFile = pool.get('banking.payment.file')
        Directory = pool.get('banking.folder')
        if self.start.directory:
            directories = [self.start.directory]
            if not directories[0].pain_export:
                directories = []
        else:
            directories = Directory.search([
                    ('pain_export', '=', True),
                    ], order=[('name', 'ASC'), ('id', 'ASC')])
        PainFile.collect_new(directories)
        return 'end'

    def end(self):
        # reload the list only when started from it (S03.2)
        if self.model:
            return 'reload'


class PainFileSubmit(Wizard):
    """F8: Submit the selected entries that are Ready to Submit (action of
    the list)"""
    __name__ = 'banking.payment.file.submit'

    start = StateTransition()

    def transition_start(self):
        PainFile = Pool().get('banking.payment.file')
        PainFile.check_exchange()
        records = [r for r in self.records if r.state == 'ready']
        if not records:
            raise UserError(
                gettext('account_banking_folder.msg_pain_none_ready'))
        PainFile.execute('submit', records)
        return 'end'

    def end(self):
        return 'reload'


class PainFileReasonStart(ModelView):
    __name__ = 'banking.payment.file.reason.start'
    __string__ = "Payment File Reason"

    files = fields.Many2Many(
        'banking.payment.file', None, None, "Payment Files", readonly=True)
    reason_required = fields.Boolean("Reason Required", readonly=True)
    reason = fields.Text(
        "Reason", states={
            'required': Bool(Eval('reason_required')),
            })


class _ReasonWizard(Wizard):
    "Discard and Reprocess with a reason"
    _function = None

    start = StateView(
        'banking.payment.file.reason.start',
        'account_banking_folder.pain_file_reason_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("OK", 'apply', 'tryton-ok', default=True, states={
                    'readonly': (Bool(Eval('reason_required'))
                        & ~Eval('reason')),
                    }),
            ])
    apply = StateTransition()

    def _reason_required(self, records):
        raise NotImplementedError

    def _records(self):
        return [r for r in self.records
            if r.state in FUNCTION_STATES[self._function]
            or (self._function == 'reprocess'
                and r.state == XSD_REPROCESS_STATE
                and r.xsd_state == 'deviation')]

    def default_start(self, fields):
        PainFile = Pool().get('banking.payment.file')
        PainFile.check_exchange()
        records = self._records()
        return {
            'files': [r.id for r in records],
            'reason_required': self._reason_required(records),
            }

    def transition_apply(self):
        PainFile = Pool().get('banking.payment.file')
        records = self._records()
        reason = (self.start.reason or '').strip() or None
        if self._reason_required(records) and not reason:
            raise UserError(gettext('account_banking_folder.msg_camt_reason'))
        if records:
            PainFile.execute(self._function, records, reason=reason)
        return 'end'

    def end(self):
        return 'reload'


class PainFileDiscard(_ReasonWizard):
    "Discard with a required reason (4.2)"
    __name__ = 'banking.payment.file.discard'
    _function = 'discard'

    def _reason_required(self, records):
        return True


class PainFileReprocess(_ReasonWizard):
    "Reprocess; reason required for discarded entries (4.2)"
    __name__ = 'banking.payment.file.reprocess'
    _function = 'reprocess'

    def _reason_required(self, records):
        return any(r.state == 'discarded' for r in records)
