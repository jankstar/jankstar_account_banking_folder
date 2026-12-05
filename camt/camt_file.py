# This file is part of the account_de_sfirm module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Statement files sfirm.camt.file (working paper S03, D8): every file in
IN_CAMT gets an entry with a state; each step is a function of its own,
started from the list for one or several entries. Per exchange directory a
run (S08) under the advisory lock of the directory and camt (D6); one
transaction per entry and step, file actions only after the commit
(N-11)."""
import datetime
import logging
import os
import posixpath
from collections import OrderedDict

from sql import Null

from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.model import Index, ModelSQL, ModelView, fields
from trytond.model.exceptions import AccessError
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Bool, Eval, If
from trytond.transaction import Transaction, without_check_access
from trytond.wizard import Button, StateTransition, StateView, Wizard

from ..core import config, files, lock, paths
from ..core.history import HistoryMixin
from ..log.run import LockedMixin
from . import documents

logger = logging.getLogger('trytond.modules.account_de_sfirm')

#: 4.1
STATES = [
    ('new', "New"),
    ('checked', "Checked"),
    ('ready', "Ready to Import"),
    ('imported', "Imported"),
    ('archived', "Archived"),
    ('ignored', "Ignored"),
    ('duplicate', "Duplicate"),
    ('error', "Error"),
    ('discarded', "Discarded"),
    ]
#: tab "To Review" (4.1)
REVIEW_STATES = ['ignored', 'duplicate', 'error', 'discarded']
#: S03.2: entries still in work (duplicate check level 1)
WORK_STATES = ['new', 'checked', 'ready']
#: the file is (still) in IN_CAMT and belongs to the entry
OPEN_STATES = ['new', 'checked', 'ready'] + REVIEW_STATES
#: step of the last error; Reprocess starts there (4.2)
ERROR_STEPS = [
    (None, ""),
    ('check', "Check"),
    ('assign', "Assign"),
    ('import', "Import"),
    ]
FILE_FORMATS = [
    (None, ""),
    ('camt_052_001', "camt.052"),
    ('camt_053_001', "camt.053"),
    ('camt_054_001', "camt.054"),
    ]
#: format -> field of the directory that activates it
FORMAT_FIELDS = {
    'camt_052_001': 'camt_052',
    'camt_053_001': 'camt_053',
    'camt_054_001': 'camt_054',
    }
PROCESSING_STATES = [
    (None, ""),
    ('open', "Open"),
    ('partially', "Partially Posted"),
    ('done', "Completed"),
    ]
#: functions of the direction camt in the run log (S08 F2)
FUNCTIONS = [
    ('camt_collect', "Fetch Statement Files"),
    ('camt_check', "Check"),
    ('camt_assign', "Assign"),
    ('camt_import', "Import"),
    ('camt_archive', "Archive"),
    ('camt_discard', "Discard"),
    ('camt_reprocess', "Reprocess"),
    ('camt_proceed', "Continue"),
    ('camt_process', "Process Statement Files"),
    ]
#: triggers of the cron (S03.1): no notification for a refused run (S03.2)
CRON_TRIGGERS = {'cron', 'cron_manual'}
#: S03.1 (F9): cron method of the statement files
CRON_METHOD = 'sfirm.camt.file|cron_process_camt'
#: states each function works on (4.2)
FUNCTION_STATES = {
    'check': ['new'],
    'assign': ['checked'],
    'import_': ['ready'],
    'archive': ['imported'] + REVIEW_STATES,
    'discard': ['checked', 'ready', 'error'],
    'reprocess': ['error', 'ignored', 'discarded'],
    'proceed': ['new', 'checked', 'ready'],
    }
#: D8 (5): features of the duplicate check, level 2
#: (field of the directory, key of documents.analyse, field of the statement)
DUPLICATE_FEATURES = [
    ('camt_dup_stmt_id', 'id', 'name'),
    ('camt_dup_sequence', 'sequence', 'camt_sequence_number'),
    ('camt_dup_to_date', 'to_date', 'camt_to_date'),
    ]
_DOCUMENT_ERRORS = {
    documents.MALFORMED: 'msg_camt_malformed',
    documents.UNKNOWN_FORMAT: 'msg_camt_unknown_format',
    documents.ZIP_EMPTY: 'msg_camt_zip_empty',
    documents.ZIP_INVALID: 'msg_camt_zip_invalid',
    }
_NOT_READY = {
    files.EMPTY: 'msg_camt_not_ready_empty',
    files.TOO_YOUNG: 'msg_camt_not_ready_young',
    files.CHANGING: 'msg_camt_not_ready_changing',
    files.LOCKED: 'msg_camt_not_ready_locked',
    files.NOT_FILE: 'msg_camt_not_ready_not_file',
    }


def _external():
    "True for a client call with access check"
    transaction = Transaction()
    return bool(transaction.user and transaction.check_access)


def _now():
    return datetime.datetime.now()


def _message(exception):
    return getattr(exception, 'message', None) or str(exception)


class SystemMixin:
    """Written only by the system (4.3, D7): no create, write or delete
    from outside, never deleted, no copy"""
    __slots__ = ()
    #: the relation of the companies is changed through the Many2Many
    _delete_internal = False

    @classmethod
    def check_modification(cls, mode, records, values=None, external=False):
        super().check_modification(
            mode, records, values=values, external=external)
        model = cls.__names__()['model']
        if mode == 'delete' and (external or not cls._delete_internal):
            raise AccessError(gettext(
                    'account_de_sfirm.msg_camt_delete', model=model))
        if mode in {'create', 'write'} and external:
            raise AccessError(gettext(
                    'account_de_sfirm.msg_camt_write', model=model))

    @classmethod
    def copy(cls, records, default=None):
        if records:
            raise AccessError(gettext(
                    'account_de_sfirm.msg_camt_copy',
                    model=cls.__names__()['model']))
        return super().copy(records, default=default)


class CamtFile(SystemMixin, HistoryMixin, ModelSQL, ModelView):
    __name__ = 'sfirm.camt.file'
    __string__ = "SFirm Statement File"
    _rec_name = 'filename'

    directory = fields.Many2One(
        'sfirm.directory', "Exchange Directory", required=True,
        readonly=True, ondelete='RESTRICT')
    companies = fields.Many2Many(
        'sfirm.camt.file-company.company', 'file', 'company', "Companies",
        readonly=True,
        help="Until the assignment the companies of the exchange directory, "
        "then the company of the statements.")
    company = fields.Many2One(
        'company.company', "Company", readonly=True, ondelete='RESTRICT',
        help="The company of the statements, set by the assignment.")
    filename = fields.Char("File Name", required=True, readonly=True)
    source_path = fields.Char(
        "Source Path", required=True, readonly=True,
        help="Path of the file in IN_CAMT, relative to the root.")
    target_path = fields.Char(
        "Target Path", readonly=True,
        help="Path of the file in the archive or error folder, relative to "
        "the root.")
    sha256 = fields.Char("SHA-256", readonly=True)
    size = fields.Integer("Size", readonly=True)
    mtime = fields.DateTime("Modified at", readonly=True)
    file_format = fields.Selection(
        FILE_FORMATS, "Format", readonly=True, sort=False)
    message_id = fields.Char(
        "Message ID", readonly=True, help="GrpHdr/MsgId of the file.")
    account_numbers = fields.Char("Accounts", readonly=True)
    statement_count = fields.Integer("Statements", readonly=True)
    entry_count = fields.Integer("Entries", readonly=True)
    state = fields.Selection(
        STATES, "State", required=True, readonly=True, sort=False)
    error_step = fields.Selection(
        ERROR_STEPS, "Error Step", readonly=True, sort=False)
    message = fields.Text("Message", readonly=True)
    reason = fields.Text(
        "Reason", readonly=True,
        help="Reason of the last Discard or Reprocess.")
    detected_at = fields.DateTime("Collected at", readonly=True)
    checked_at = fields.DateTime("Checked at", readonly=True)
    imported_at = fields.DateTime("Imported at", readonly=True)
    archived_at = fields.DateTime("Archived at", readonly=True)
    moved_at = fields.DateTime(
        "Moved at", readonly=True,
        help="When the file left IN_CAMT.")
    statements = fields.One2Many(
        'account.statement', 'sfirm_file', "Statements", readonly=True)
    processing_state = fields.Function(fields.Selection(
            PROCESSING_STATES, "Processing State", sort=False),
        'get_processing_state')
    runs = fields.Many2Many(
        'sfirm.run-sfirm.camt.file', 'file', 'run', "Runs", readonly=True)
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
        cls._sql_indexes.update({
                # duplicate check level 1, known files (4.2)
                Index(
                    table,
                    (table.directory, Index.Equality()),
                    (table.sha256, Index.Equality())),
                Index(
                    table,
                    (table.directory, Index.Equality()),
                    (table.source_path, Index.Equality())),
                Index(table, (table.state, Index.Equality())),
                })
        enabled = Eval('exchange_enabled', False)
        cls._buttons.update({
                'check': {
                    'invisible': (~Eval('state').in_(FUNCTION_STATES['check'])
                        | ~enabled),
                    'depends': ['state', 'exchange_enabled'],
                    },
                'assign': {
                    'invisible': (
                        ~Eval('state').in_(FUNCTION_STATES['assign'])
                        | ~enabled),
                    'depends': ['state', 'exchange_enabled'],
                    },
                'import_': {
                    'invisible': (
                        ~Eval('state').in_(FUNCTION_STATES['import_'])
                        | ~enabled),
                    'depends': ['state', 'exchange_enabled'],
                    },
                'archive': {
                    'invisible': (
                        ~Eval('state').in_(FUNCTION_STATES['archive'])
                        | ~enabled),
                    'depends': ['state', 'exchange_enabled'],
                    },
                'discard': {
                    'invisible': (
                        ~Eval('state').in_(FUNCTION_STATES['discard'])
                        | ~enabled),
                    'depends': ['state', 'exchange_enabled'],
                    },
                'reprocess': {
                    'invisible': (
                        ~Eval('state').in_(FUNCTION_STATES['reprocess'])
                        | ~enabled),
                    'depends': ['state', 'exchange_enabled'],
                    },
                'proceed': {
                    'invisible': (
                        ~Eval('state').in_(FUNCTION_STATES['proceed'])
                        | ~enabled),
                    'depends': ['state', 'exchange_enabled'],
                    },
                })

    @classmethod
    def default_state(cls):
        return 'new'

    state_string = state.translated('state')

    @classmethod
    def view_attributes(cls):
        return super().view_attributes() + [
            ('/tree', 'visual',
                If(Eval('state') == 'error', 'danger',
                    If(Eval('state').in_(REVIEW_STATES), 'warning', ''))),
            ]

    def get_processing_state(self, name):
        "4.3: Open, Partially Posted, Completed; cancelled do not count"
        states = [s.state for s in self.statements if s.state != 'cancelled']
        if not states:
            return None
        if all(s == 'posted' for s in states):
            return 'done'
        if any(s in {'validated', 'posted'} for s in states):
            return 'partially'
        return 'open'

    @classmethod
    def get_exchange_enabled(cls, records, name):
        try:
            config.check_access()
        except UserError:
            enabled = False
        else:
            enabled = True
        return {r.id: enabled for r in records}

    # Functions of the list (4.2); each opens one run per directory

    @classmethod
    @ModelView.button
    def check(cls, records):
        "New -> Checked / Ignored / Duplicate / Error"
        cls.execute('check', records)

    @classmethod
    @ModelView.button
    def assign(cls, records):
        "Checked -> Ready to Import / Duplicate / Error"
        cls.execute('assign', records)

    @classmethod
    @ModelView.button
    def import_(cls, records):
        "Ready to Import -> Imported / Error"
        cls.execute('import_', records)

    @classmethod
    @ModelView.button
    def archive(cls, records):
        "Imported, Ignored, Duplicate, Error, Discarded -> Archived"
        cls.execute('archive', records)

    @classmethod
    @ModelView.button_action('account_de_sfirm.wizard_camt_file_discard')
    def discard(cls, records):
        "Checked, Ready to Import, Error -> Discarded, with reason"
        cls.check_exchange()

    @classmethod
    @ModelView.button_action('account_de_sfirm.wizard_camt_file_reprocess')
    def reprocess(cls, records):
        "Error, Ignored, Discarded -> again from the step with the error"
        cls.check_exchange()

    @classmethod
    @ModelView.button
    def proceed(cls, records):
        "F7: each entry in one go up to Imported or the first error"
        cls.execute('proceed', records)

    @classmethod
    def check_exchange(cls):
        "Display mode (D10): message, no run"
        Run = Pool().get('sfirm.run')
        return Run.check_exchange()

    @classmethod
    def check_visible(cls, records):
        """F11: by hand only the entries the user sees (record rule of the
        companies)"""
        if not _external():
            return
        ids = {r.id for r in records}
        visible = {r.id for r in cls.search([('id', 'in', list(ids))])}
        if ids - visible:
            raise AccessError(gettext('account_de_sfirm.msg_camt_access'))

    @classmethod
    def execute(cls, function, records, trigger='list', **kwargs):
        """Run function for the records, one run per directory; notifies
        the user only on errors, duplicates or new files (F5)"""
        cls.check_exchange()
        cls.check_visible(records)
        by_directory = OrderedDict()
        for record in sorted(records, key=lambda r: r.id):
            by_directory.setdefault(record.directory, []).append(record.id)
        feedback = Feedback(trigger)
        for directory, ids in by_directory.items():
            Processor.run(
                directory, function, trigger, feedback, ids=ids, **kwargs)
        feedback.notify()
        return feedback

    @classmethod
    def collect_new(cls, directories, trigger='list'):
        """F10: Collect, Check and Assign for the directories (one run per
        directory)"""
        cls.check_exchange()
        feedback = Feedback(trigger)
        for directory in directories:
            Processor.run(directory, 'collect', trigger, feedback)
        feedback.notify()
        return feedback

    @classmethod
    def cron_process_camt(cls, companies=None):
        """S03.1 cron "Process Statements from SFirm (camt)" (F9): all active
        exchange directories with statement import, restricted to the
        companies of the job if it has any; one call per tick (ir.cron
        run_once of tasks/cron.py). Display mode (D10): ends at once without
        run and without error, one line in the server log."""
        try:
            cls.check_exchange()
        except UserError as exception:
            logger.info(
                "SFirm cron %s: display mode, nothing processed (%s)",
                CRON_METHOD, _message(exception))
            return []
        return cls.process_directories(
            cls.cron_directories(companies), trigger='cron')

    @classmethod
    def cron_directories(cls, companies=None):
        """Active exchange directories with statement import; with
        companies only those with at least one of them (D4). The system
        processes all entries (F11), so without the record rules."""
        pool = Pool()
        Directory = pool.get('sfirm.directory')
        domain = [('camt_import', '=', True)]
        if companies:
            domain.append(('companies', 'in', list(companies)))
        with without_check_access():
            return Directory.search(
                domain, order=[('name', 'ASC'), ('id', 'ASC')])

    @classmethod
    def process_directories(cls, directories, trigger='cron'):
        """S03.1: per exchange directory one run "Process Statement Files"
        under the lock: Fetch Statement Files (collect, check, assign),
        import the entries Ready to Import when the directory imports
        automatically, archive imported entries after the grace period.
        An error in one directory does not stop the others (N-03). Without
        directory one run without directory (L3). Notification (F5): for
        the scheduler to the subscribers of the job per directory, by hand
        to the user. Basis of "Run SFirm Exchange" (S05 F8). Returns the
        feedback per directory."""
        pool = Pool()
        Run = pool.get('sfirm.run')
        cls.check_exchange()
        feedbacks = []
        if not directories:
            with Run.recording('camt', 'camt_process', trigger,
                    recover=False) as recorder:
                text = gettext('account_de_sfirm.msg_camt_no_directory')
                recorder.step(text)
                recorder.finish(text)
            return feedbacks
        for directory in directories:
            feedback = Feedback(trigger, directory=directory)
            try:
                Processor.run(directory, 'process', trigger, feedback)
            except Exception:
                # the run is Aborted with the error (recorder)
                logger.exception(
                    "SFirm exchange directory %s: statement files not "
                    "processed", directory.id)
                feedback.failed.append(directory.id)
            feedbacks.append(feedback)
        if Feedback.to_subscribers(trigger):
            for feedback in feedbacks:
                feedback.notify()
        else:
            Feedback.merge(trigger, feedbacks).notify()
        return feedbacks

    def _write(self, values):
        "Change of the system, logged in ir.model.log"
        with without_check_access(), \
                Transaction().set_context(_log=True):
            self.__class__.write([self], values)


class CamtFileCompany(SystemMixin, HistoryMixin, ModelSQL):
    __name__ = 'sfirm.camt.file-company.company'
    __string__ = "SFirm Statement File - Company"
    _delete_internal = True

    file = fields.Many2One(
        'sfirm.camt.file', "Statement File", required=True,
        ondelete='CASCADE')
    company = fields.Many2One(
        'company.company', "Company", required=True, ondelete='RESTRICT')


class RunCamtFile(LockedMixin, ModelSQL):
    "F12: entries a run has processed; protected like the run"
    __name__ = 'sfirm.run-sfirm.camt.file'
    __string__ = "SFirm Run - Statement File"

    run = fields.Many2One(
        'sfirm.run', "Run", required=True, ondelete='CASCADE')
    file = fields.Many2One(
        'sfirm.camt.file', "Statement File", required=True,
        ondelete='CASCADE')


class Run(metaclass=PoolMeta):
    __name__ = 'sfirm.run'

    camt_files = fields.Many2Many(
        'sfirm.run-sfirm.camt.file', 'run', 'file', "Statement Files",
        readonly=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.add_functions(FUNCTIONS)


class Feedback:
    """Entries for the notification of the user (F5): new files,
    duplicates, errors, refused runs"""

    def __init__(self, trigger='list', directory=None):
        self.trigger = trigger
        #: S03.1: the directory of a feedback per directory (cron)
        self.directory = directory
        self.new = []
        self.duplicate = []
        self.error = []
        self.refused = []
        #: S03.1: directories not processed (folders missing, run aborted);
        #: notified as errors
        self.failed = []
        self.runs = []

    @classmethod
    def to_subscribers(cls, trigger):
        """S03.1 (F5): a run of the scheduler (context _cron) notifies the
        subscribers of the cron job; Run Once (cron_manual) and the
        functions by hand notify the user"""
        return (trigger in CRON_TRIGGERS
            and bool(Transaction().context.get('_cron')))

    @classmethod
    def merge(cls, trigger, feedbacks):
        "One feedback of several directories (one notification by hand)"
        merged = cls(trigger)
        for feedback in feedbacks:
            for name in ['new', 'duplicate', 'error', 'refused', 'failed',
                    'runs']:
                getattr(merged, name).extend(getattr(feedback, name))
        return merged

    def notify(self):
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        Notification = pool.get('res.notification')
        # S03.2: a refused run is notified only for a call by hand
        refused = self.refused if self.trigger not in CRON_TRIGGERS else []
        if not (self.new or self.duplicate or self.error or self.failed
                or refused):
            return
        ids = list(OrderedDict.fromkeys(
                self.error + self.duplicate + self.new))
        error = len(OrderedDict.fromkeys(self.error)) + len(self.failed)
        icon = ('tryton-warning'
            if error or self.duplicate or refused
            else 'tryton-info')
        if self.to_subscribers(self.trigger):
            self._notify_subscribers(ids, icon, error)
            return
        description = gettext(
            'account_de_sfirm.msg_camt_notify',
            new=len(self.new), duplicate=len(self.duplicate),
            error=error, refused=len(refused))
        label = gettext('account_de_sfirm.msg_camt_notify_label')
        if ids:
            CamtFile.notify_user(
                CamtFile.browse(ids), icon, label, description=description)
        else:
            # only refused runs: a notification without entries
            transaction = Transaction()
            transaction.user_notifications.append(Notification(
                    user=transaction.user, icon=icon, label=label,
                    description=description))

    def _notify_subscribers(self, ids, icon, error):
        """ir.cron.notify with a link to the entries (F-CAMT-18), per
        directory to the subscribers of one of its companies (F11)"""
        pool = Pool()
        Cron = pool.get('ir.cron')
        directory = self.directory
        user_domain = None
        name = '-'
        if directory is not None:
            with without_check_access():
                name = directory.rec_name
                companies = [c.id for c in directory.companies]
            user_domain = ('companies', 'in', companies)
        Cron.notify_records(
            icon, 'sfirm.camt.file', ids,
            'account_de_sfirm.msg_camt_notify_directory',
            user_domain=user_domain, directory=name,
            new=len(self.new), duplicate=len(self.duplicate), error=error)


class Outcome:
    """Result of one entry in one step: new state (None = unchanged),
    values, step text and level, file action after the commit"""

    def __init__(self, state=None, text=None, level='info', values=None,
            move=False, skipped=False, not_ready=False):
        self.state = state
        self.text = text
        self.level = level
        self.values = values or {}
        self.move = move
        self.skipped = skipped
        #: skipped because the file is not ready (D6 (2)); the reason is
        #: kept in the message of the entry
        self.not_ready = not_ready


class Processor:
    """One run of a function for one exchange directory (not a model)"""

    def __init__(self, directory, root, recorder, feedback):
        self.directory = directory
        self.root = root
        self.recorder = recorder
        self.feedback = feedback
        #: S03.3: result per entry of this run (the last step counts):
        #: done, not_ready, warning, error
        self.results = OrderedDict()
        self.collected = 0

    @classmethod
    def run(cls, directory, function, trigger, feedback, ids=None,
            **kwargs):
        """Run with lock (D6): Run.recording, lock, refuse when it is held,
        recovery of the runs and of the file actions (N-11), function"""
        pool = Pool()
        Run = pool.get('sfirm.run')
        Directory = pool.get('sfirm.directory')
        name = 'camt_' + function.rstrip('_')
        root = Run.check_exchange()
        # the settings as stored, not those of an instance of the caller
        directory = Directory(directory.id)
        with Run.recording('camt', name, trigger, directory=directory,
                recover=False) as recorder:
            feedback.runs.append(recorder.run_id)
            with lock.directory_lock(directory.id, 'camt') as locked:
                if not locked:
                    text = gettext(
                        'account_de_sfirm.msg_camt_locked',
                        directory=directory.rec_name)
                    recorder.refuse(text)
                    feedback.refused.append(directory.id)
                    return
                recorder.recover_runs()
                processor = cls(directory, root, recorder, feedback)
                if not processor.prepare():
                    feedback.failed.append(directory.id)
                    recorder.finish(gettext(
                            'account_de_sfirm.msg_camt_run_failed'))
                    return
                processor.recover()
                getattr(processor, function)(ids, **kwargs)
                recorder.finish(processor.summary())

    # Preparation

    def prepare(self):
        """Directory active, camt on, folders present (F-CONF-04,
        F-CONF-08); otherwise an error step and nothing processed"""
        directory = self.directory
        if not directory.active or not directory.camt_import:
            self.recorder.step(gettext(
                    'account_de_sfirm.msg_camt_directory_inactive',
                    directory=directory.rec_name), 'error')
            return False
        findings = [
            f for f in directory.folder_findings(self.root)
            if f[0] in {'camt_path', 'camt_archive_path', 'camt_error_path'}]
        failed = [f for f in findings if f[2]]
        for finding in failed:
            self.recorder.step(directory._check_line(*finding), 'error')
        if failed:
            return False
        self.folders = {
            n: paths.resolve(self.root, p) for n, p, _ in findings}
        return True

    def summary(self):
        """S03.3: result per entry (collected, done, not ready, with
        warning, with error); total and done also as counters of the run"""
        results = list(self.results.values())
        done = results.count('done')
        self.recorder.count(total=len(results), done=done)
        return gettext(
            'account_de_sfirm.msg_camt_summary',
            collected=self.collected, done=done,
            not_ready=results.count('not_ready'),
            warning=results.count('warning'),
            error=results.count('error'))

    # Transactions (N-11 (1))

    def _transaction(self):
        return Transaction().new_transaction()

    def _read(self, domain):
        "ids and values of entries, read in a new transaction"
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        with self._transaction(), without_check_access():
            records = CamtFile.search(
                [('directory', '=', self.directory.id)] + domain,
                order=[('id', 'ASC')])
            return [r.id for r in records]

    def _link(self, entry_id):
        "F12: the run is linked to the entry"
        pool = Pool()
        RunCamtFile = pool.get('sfirm.run-sfirm.camt.file')
        run_id = self.recorder.run_id
        if not RunCamtFile.search([
                    ('run', '=', run_id), ('file', '=', entry_id)]):
            RunCamtFile.create([{'run': run_id, 'file': entry_id}])

    def step(self, entry_id, step, function, *args):
        """One entry and one step in a transaction of its own (N-11 (1)):
        the change of the database and the new state are committed
        together; on an exception the transaction is rolled back and the
        error is written in a new transaction (N-03). The file action
        follows after the commit (N-11 (2))."""
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        try:
            with self._transaction(), without_check_access(), \
                    Transaction().set_context(_log=True):
                entry = CamtFile(entry_id)
                name = entry.filename
                outcome = function(entry, *args)
                if outcome.not_ready:
                    # S03.3: the reason also in the list, state unchanged
                    if entry.message != outcome.text:
                        CamtFile.write([entry], {'message': outcome.text})
                elif not outcome.skipped:
                    values = dict(outcome.values)
                    if outcome.state:
                        values['state'] = outcome.state
                    if outcome.state == 'error':
                        values.setdefault('error_step', step)
                        values['message'] = outcome.text
                    elif outcome.state:
                        values.setdefault('error_step', None)
                        values.setdefault('message', (
                                outcome.text
                                if (outcome.level != 'info'
                                    or outcome.state in REVIEW_STATES)
                                else None))
                    if values:
                        CamtFile.write([entry], values)
                    self._link(entry_id)
        except Exception as exception:
            logger.exception(
                "SFirm statement file %s: step %s failed", entry_id, step)
            text = gettext(
                'account_de_sfirm.msg_camt_step_failed',
                error=_message(exception))
            with self._transaction(), without_check_access(), \
                    Transaction().set_context(_log=True):
                entry = CamtFile(entry_id)
                name = entry.filename
                CamtFile.write([entry], {
                        'state': 'error',
                        'error_step': step,
                        'message': text,
                        })
                self._link(entry_id)
            outcome = Outcome('error', text, 'error')
        self.report(entry_id, name, outcome)
        if outcome.move:
            self.move(entry_id)
        return outcome

    def report(self, entry_id, name, outcome):
        "Step of the run, counters, feedback"
        if outcome.skipped and outcome.text is None:
            return
        level = outcome.level
        if outcome.state == 'error':
            level = 'error'
        elif outcome.state == 'duplicate':
            level = 'warning'
        if outcome.not_ready:
            self.results[entry_id] = 'not_ready'
        elif not outcome.skipped:
            self.results[entry_id] = {
                'error': 'error', 'warning': 'warning'}.get(level, 'done')
        self.recorder.step(gettext(
                'account_de_sfirm.msg_camt_step', file=name,
                text=outcome.text or self._state_text(outcome.state)),
            level)
        if outcome.state == 'error':
            self.feedback.error.append(entry_id)
        elif outcome.state == 'duplicate':
            self.feedback.duplicate.append(entry_id)

    def _state_text(self, state):
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        return gettext(
            'account_de_sfirm.msg_camt_state',
            state=dict(CamtFile.fields_get(['state'])['state']['selection'])
            .get(state, state or '-'))

    def _skip(self, entry, function):
        "Outcome for an entry in a state the function does not handle"
        if entry.state in FUNCTION_STATES[function]:
            return None
        return Outcome(skipped=True, text=gettext(
                'account_de_sfirm.msg_camt_skipped',
                state=entry.state_string))

    def _source(self, entry):
        return paths.resolve(self.root, entry.source_path)

    def _read_file(self, entry):
        """Content of the file in IN_CAMT, read once while locked; Outcome
        when it is missing (F8) or locked"""
        try:
            return files.read_exclusive(self._source(entry))
        except FileNotFoundError:
            return Outcome('error', gettext(
                    'account_de_sfirm.msg_camt_file_missing',
                    path=entry.source_path), 'error')
        except files.FileLocked:
            return Outcome(skipped=True, not_ready=True, text=gettext(
                    'account_de_sfirm.' + _NOT_READY[files.LOCKED]))

    # Process (S03.1, cron)

    def process(self, ids=None):
        """Fetch Statement Files (collect, check, assign, F13); import the
        entries Ready to Import only when the directory imports
        automatically; archive imported entries after the grace period"""
        self.collect()
        if self.directory.camt_auto_import:
            self.import_(self._read([('state', '=', 'ready')]))
        self.archive_due()

    def archive_due(self):
        """D8 (6): Imported -> Archived after camt_archive_days, only the
        state; the file is in the archive folder already (moved_at set).
        Problem files are never archived automatically."""
        days = self.directory.camt_archive_days
        if days is None:
            return
        limit = _now() - datetime.timedelta(days=days)
        for entry_id in self._read([
                    ('state', '=', 'imported'),
                    ('imported_at', '<=', limit),
                    ('moved_at', '!=', None),
                    ]):
            self.step(entry_id, 'archive', self._archive_due, days)

    def _archive_due(self, entry, days):
        if entry.state != 'imported':
            return Outcome(skipped=True)
        return Outcome('archived', gettext(
                'account_de_sfirm.msg_camt_archived_due', days=days),
            values={'archived_at': _now()})

    # Collect (– -> New)

    def collect(self, ids=None):
        "F10: Collect, then Check and Assign of the directory"
        self.collect_files()
        self.check(self._read([('state', '=', 'new')]))
        self.assign(self._read([('state', '=', 'checked')]))

    def collect_files(self):
        """Files in IN_CAMT by pattern, not recursive, without hidden
        files; a file with an open entry or a pending move is known"""
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        directory = self.directory
        folder = self.folders['camt_path']
        names = files.list_files(
            folder, files.patterns(directory.camt_pattern))
        created = []
        for name in names:
            source_path = posixpath.join(directory.camt_path, name)
            with self._transaction(), without_check_access(), \
                    Transaction().set_context(_log=True):
                known = CamtFile.search([
                        ('directory', '=', directory.id),
                        ('source_path', '=', source_path),
                        ['OR',
                            ('state', 'in', OPEN_STATES),
                            [('target_path', '!=', None),
                                ('moved_at', '=', None)],
                            ],
                        ], limit=1)
                if known:
                    continue
                entry, = CamtFile.create([{
                            'directory': directory.id,
                            'companies': [('add', [
                                        c.id for c in directory.companies])],
                            'filename': name,
                            'source_path': source_path,
                            'state': 'new',
                            'detected_at': _now(),
                            }])
                self._link(entry.id)
                entry_id = entry.id
            created.append(entry_id)
            self.collected += 1
            self.recorder.step(gettext(
                    'account_de_sfirm.msg_camt_collected', file=name))
        self.feedback.new.extend(created)
        if not created:
            self.recorder.step(gettext('account_de_sfirm.msg_camt_no_files'))
        return created

    # Check (New -> Checked / Ignored / Duplicate / Error)

    def check(self, ids):
        """Readiness with two measurements in one pass (F4: one wait for
        all entries), then each entry in its own transaction"""
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        first = {}
        with self._transaction(), without_check_access():
            for entry in CamtFile.browse(ids):
                if entry.state == 'new':
                    first[entry.id] = files.measure(self._source(entry))
        min_age = self.directory.camt_min_age or 0
        if any(files.first_check(m, min_age) == files.READY
                for m in first.values()):
            files.sleep(files.MEASURE_INTERVAL)
        for entry_id in ids:
            self.step(entry_id, 'check', self._check, first.get(entry_id))

    def _check(self, entry, first):
        skip = self._skip(entry, 'check')
        if skip:
            return skip
        min_age = self.directory.camt_min_age or 0
        if first is None:
            # not measured with the others (state changed in between)
            first = files.measure(self._source(entry))
            if files.first_check(first, min_age) == files.READY:
                files.sleep(files.MEASURE_INTERVAL)
        result = files.first_check(first, min_age)
        if result == files.READY:
            second = files.measure(self._source(entry))
            result = files.second_check(first, second)
        if result == files.MISSING:
            return Outcome('error', gettext(
                    'account_de_sfirm.msg_camt_file_missing',
                    path=entry.source_path), 'error')
        if result != files.READY:
            return Outcome(skipped=True, not_ready=True, text=gettext(
                    'account_de_sfirm.' + _NOT_READY[result]))
        data = self._read_file(entry)
        if isinstance(data, Outcome):
            return data
        if len(data) != second[0]:
            return Outcome(skipped=True, not_ready=True, text=gettext(
                    'account_de_sfirm.' + _NOT_READY[files.CHANGING]))
        try:
            docs = documents.analyse_file(data, entry.filename)
        except documents.DocumentError as exception:
            if (exception.code == documents.MALFORMED
                    and files.age(second) < files.MALFORMED_AGE):
                return Outcome(skipped=True, not_ready=True, text=gettext(
                        'account_de_sfirm.msg_camt_not_ready_malformed'))
            return Outcome('error', self._document_error(exception), 'error')
        formats = sorted({d['format'] for d in docs})
        if len(formats) > 1:
            return Outcome('error', gettext(
                    'account_de_sfirm.msg_camt_mixed_formats',
                    formats=', '.join(formats)), 'error')
        file_format, = formats
        statements = [s for d in docs for s in d['statements']]
        values = {
            'sha256': files.sha256(data),
            'size': len(data),
            'mtime': datetime.datetime.fromtimestamp(second[1] / 1e9),
            'file_format': file_format,
            'message_id': next(
                (d['message_id'] for d in docs if d['message_id']), None),
            'account_numbers': ', '.join(OrderedDict.fromkeys(
                    s['account_number'] for s in statements
                    if s['account_number'])) or None,
            'statement_count': len(statements),
            'entry_count': sum(s['entries'] for s in statements),
            'checked_at': _now(),
            }
        if not getattr(self.directory, FORMAT_FIELDS[file_format]):
            return Outcome('ignored', gettext(
                    'account_de_sfirm.msg_camt_ignored',
                    format=dict(FILE_FORMATS)[file_format]), 'info',
                values=values)
        duplicate = self._duplicate_file(entry, values['sha256'])
        if duplicate:
            return Outcome('duplicate', gettext(
                    'account_de_sfirm.msg_camt_duplicate_file',
                    other=duplicate.rec_name, id=duplicate.id,
                    state=duplicate.state_string), 'warning', values=values)
        return Outcome('checked', values=values)

    def _document_error(self, exception):
        return gettext(
            'account_de_sfirm.' + _DOCUMENT_ERRORS[exception.code],
            name=exception.name, detail=exception.detail)

    def _duplicate_file(self, entry, checksum):
        """Level 1 (D8 (5), S03.2): an entry of the directory with the same
        SHA-256 that was imported (Imported, or Archived with linked
        statements) or an earlier entry still in work (New, Checked, Ready
        to Import); not Error, Discarded, Ignored, Duplicate, also not when
        archived"""
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        Statement = pool.get('account.statement')
        statement = Statement.__table__()
        with_statements = statement.select(
            statement.sfirm_file, where=statement.sfirm_file != Null)
        others = CamtFile.search([
                ('directory', '=', entry.directory.id),
                ('sha256', '=', checksum),
                ('id', '!=', entry.id),
                ['OR',
                    ('state', '=', 'imported'),
                    [('state', '=', 'archived'),
                        ('id', 'in', with_statements)],
                    [('state', 'in', WORK_STATES),
                        ('id', '<', entry.id)],
                    ],
                ], order=[('id', 'ASC')], limit=1)
        return others[0] if others else None

    # Assign (Checked -> Ready to Import / Duplicate / Error)

    def assign(self, ids):
        for entry_id in ids:
            self.step(entry_id, 'assign', self._assign)

    def _documents(self, entry, data):
        """Documents of the data; Outcome when the file differs from the
        checked one"""
        if files.sha256(data) != entry.sha256:
            return Outcome('error', gettext(
                    'account_de_sfirm.msg_camt_file_changed',
                    path=entry.source_path), 'error',
                values={'error_step': 'check'})
        try:
            return documents.split(data, entry.filename), \
                documents.analyse_file(data, entry.filename)
        except documents.DocumentError as exception:
            return Outcome('error', self._document_error(exception),
                'error', values={'error_step': 'check'})

    def _assign(self, entry):
        skip = self._skip(entry, 'assign')
        if skip:
            return skip
        data = self._read_file(entry)
        if isinstance(data, Outcome):
            return data
        result = self._documents(entry, data)
        if isinstance(result, Outcome):
            return result
        _, docs = result
        assignment = self.assignment(entry, docs)
        if isinstance(assignment, Outcome):
            return assignment
        company, _ = assignment
        return Outcome('ready', gettext(
                'account_de_sfirm.msg_camt_assigned',
                company=company.rec_name), values=self._company_values(
                entry, company))

    def _company_values(self, entry, company):
        "F11: after the assignment only the company of the statements"
        return {
            'company': company.id,
            'companies': [
                ('remove', [c.id for c in entry.companies
                        if c != company]),
                ('add', [company.id]),
                ],
            }

    def assignment(self, entry, docs):
        """(company, journals per statement) or Outcome: each statement by
        its IBAN to a statement journal of a company of the directory; all
        statements of a file in one company; bank account restriction
        (F-CAMT-11); duplicate level 2 (D8 (5))"""
        pool = Pool()
        Journal = pool.get('account.statement.journal')
        directory = self.directory
        statements = [s for d in docs for s in d['statements']]
        if not statements:
            return Outcome('error', gettext(
                    'account_de_sfirm.msg_camt_no_statement'), 'error')
        journals = []
        companies = set()
        for statement in statements:
            number = statement['account_number']
            if not number:
                return Outcome('error', gettext(
                        'account_de_sfirm.msg_camt_no_account',
                        statement=statement['id'] or '-'), 'error')
            found = []
            for company in directory.companies:
                with Transaction().set_context(company=company.id):
                    journal = Journal.get_by_bank_account(
                        company, number, currency=statement['currency'])
                if journal:
                    found.append(journal)
            if not found:
                return Outcome('error', gettext(
                        'account_de_sfirm.msg_camt_no_journal',
                        account=number), 'error')
            if len(found) > 1:
                return Outcome('error', gettext(
                        'account_de_sfirm.msg_camt_several_journals',
                        account=number,
                        companies=', '.join(
                            j.company.rec_name for j in found)), 'error')
            journal, = found
            if (directory.bank_accounts
                    and journal.bank_account not in directory.bank_accounts):
                return Outcome('error', gettext(
                        'account_de_sfirm.msg_camt_bank_account',
                        account=number, directory=directory.rec_name),
                    'error')
            journals.append(journal)
            companies.add(journal.company)
        if len(companies) > 1:
            return Outcome('error', gettext(
                    'account_de_sfirm.msg_camt_several_companies',
                    companies=', '.join(
                        sorted(c.rec_name for c in companies))), 'error')
        company, = companies
        duplicate = self._duplicate_statements(statements, journals, company)
        if duplicate:
            return duplicate
        return company, journals

    def _duplicate_statements(self, statements, journals, company):
        """Level 2 (D8 (5)): a statement that is not cancelled with the
        same IBAN and the features chosen at the directory; an active
        feature missing in the file is an error. Only statements with
        entries: the standard import skips the others."""
        pool = Pool()
        Statement = pool.get('account.statement')
        features = [
            (k, f) for d, k, f in DUPLICATE_FEATURES
            if getattr(self.directory, d)]
        found = []
        for statement, journal in zip(statements, journals):
            if not statement['entries']:
                continue
            domain = [
                ('company', '=', company.id),
                ('state', '!=', 'cancelled'),
                ['OR',
                    ('camt_account_number', '=', statement['account_number']),
                    ('journal', '=', journal.id),
                    ],
                ]
            for key, field in features:
                if statement[key] is None:
                    return Outcome('error', gettext(
                            'account_de_sfirm.msg_camt_feature_missing',
                            feature=self._feature_string(key),
                            statement=statement['id'] or '-',
                            account=statement['account_number']), 'error')
                domain.append((field, '=', statement[key]))
            found.extend(Statement.search(domain, order=[('id', 'ASC')]))
        if found:
            return Outcome('duplicate', gettext(
                    'account_de_sfirm.msg_camt_duplicate_statement',
                    statements=', '.join(
                        '%s (%s)' % (s.rec_name, s.id) for s in found)),
                'warning')
        return None

    def _feature_string(self, key):
        pool = Pool()
        Directory = pool.get('sfirm.directory')
        name = {k: d for d, k, _ in DUPLICATE_FEATURES}[key]
        return Directory.fields_get([name])[name]['string']

    # Import (Ready to Import -> Imported / Error)

    def import_(self, ids):
        for entry_id in ids:
            self.step(entry_id, 'import', self._import)

    def _import(self, entry):
        """Read once, compare SHA-256, assign and check duplicates again,
        standard import with these bytes and the company, additional fields,
        optionally apply_rules; the file goes to the archive after the
        commit"""
        pool = Pool()
        Statement = pool.get('account.statement')
        skip = self._skip(entry, 'import_')
        if skip:
            return skip
        data = self._read_file(entry)
        if isinstance(data, Outcome):
            if data.state == 'error':
                data.values['error_step'] = 'import'
            return data
        result = self._documents(entry, data)
        if isinstance(result, Outcome):
            return result
        parts, docs = result
        assignment = self.assignment(entry, docs)
        if isinstance(assignment, Outcome):
            return assignment
        company, _ = assignment
        statements = []
        for (_, content), doc in zip(parts, docs):
            created = self._standard_import(company, content, doc['format'])
            expected = [s for s in doc['statements'] if s['entries']]
            if (len(created) != len(expected)
                    or any(c.name != (e['id'] or c.name)
                        for c, e in zip(created, expected))):
                raise UserError(gettext(
                        'account_de_sfirm.msg_camt_import_mismatch',
                        expected=len(expected), created=len(created)))
            for statement, values in zip(created, expected):
                statement.camt_message_id = doc['message_id']
                statement.camt_sequence_number = values['sequence']
                statement.camt_account_number = values['account_number']
                statement.camt_to_date = values['to_date']
                statement.sfirm_file = entry
            Statement.save(created)
            statements.extend(created)
        if (statements and getattr(self.directory, 'camt_apply_rules', False)
                and hasattr(Statement, 'apply_rules')):
            Statement.apply_rules(statements)
        values = self._company_values(entry, company)
        values.update(self._target_values(entry, 'camt_archive_path'))
        values['imported_at'] = _now()
        text = gettext(
            'account_de_sfirm.msg_camt_imported', count=len(statements),
            company=company.rec_name)
        return Outcome('imported', text, values=values, move=True)

    def _standard_import(self, company, content, file_format):
        "The wizard account.statement.import of the standard (F-CAMT-09)"
        pool = Pool()
        ImportStatement = pool.get('account.statement.import', type='wizard')
        Statement = pool.get('account.statement')
        with Transaction().set_context(company=company.id):
            session_id, _, _ = ImportStatement.create()
            try:
                wizard = ImportStatement(session_id)
                wizard.start.company = company
                wizard.start.file_ = content
                wizard.start.file_format = file_format
                _, data = wizard.do_import_({'views': []})
            finally:
                ImportStatement.delete(session_id)
        return Statement.browse(data['res_id'])

    # Archive

    def archive(self, ids):
        for entry_id in ids:
            self.step(entry_id, 'archive', self._archive)

    def _archive(self, entry):
        """Imported: only the state (the file is in the archive already);
        problem files: into the archive (Ignored) or error folder (others);
        a missing file: only the state with a note (F8)"""
        skip = self._skip(entry, 'archive')
        if skip:
            return skip
        values = {'archived_at': _now()}
        if entry.state == 'imported':
            return Outcome('archived', values=values)
        source = self._source(entry)
        if not os.path.lexists(source):
            values['message'] = gettext(
                'account_de_sfirm.msg_camt_archive_missing',
                path=entry.source_path)
            return Outcome('archived', values['message'], 'warning',
                values=values)
        folder = ('camt_archive_path' if entry.state == 'ignored'
            else 'camt_error_path')
        values.update(self._target_values(entry, folder))
        return Outcome('archived', values=values, move=True)

    def _target_values(self, entry, folder_field):
        """target_path for the move after the commit: a name not used in
        the folder nor reserved by a pending move (F-CAMT-17)"""
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        relative = getattr(self.directory, folder_field)
        folder = self.folders[folder_field]
        pending = CamtFile.search([
                ('directory', '=', self.directory.id),
                ('id', '!=', entry.id),
                ('target_path', 'like', relative + '/%'),
                ('moved_at', '=', None),
                ])
        reserved = [posixpath.basename(p.target_path) for p in pending]
        name = files.unique_name(folder, entry.filename, reserved)
        return {'target_path': posixpath.join(relative, name)}

    # Move after the commit (D6 (3)) and recovery (N-11 (5))

    def recover(self):
        "Complete the file actions of earlier runs (pending moves)"
        for entry_id in self._read([
                    ('target_path', '!=', None), ('moved_at', '=', None)]):
            self.move(entry_id, recovery=True)

    def move(self, entry_id, recovery=False):
        """Copy with a temporary name, fsync, check size and SHA-256,
        rename, remove the unchanged original; repeatable after an abort"""
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        with self._transaction(), without_check_access():
            entry = CamtFile(entry_id)
            name = entry.filename
            source_path, target_path = entry.source_path, entry.target_path
            expected = entry.sha256 if entry.imported_at else None
        if not target_path:
            return
        try:
            source = paths.resolve(self.root, source_path)
            folder = paths.resolve(self.root, posixpath.dirname(target_path))
            result, _ = files.move_verified(
                source, folder, posixpath.basename(target_path), entry_id,
                expected=expected)
            if result == files.TARGET_EXISTS:
                # the name was taken in between: a new one, never overwrite
                target_path = self._new_target(entry_id, target_path, folder)
                result, _ = files.move_verified(
                    source, folder, posixpath.basename(target_path),
                    entry_id, expected=expected)
        except (OSError, paths.PathError) as exception:
            logger.critical(
                "SFirm statement file %s: move of %s to %s failed: %s",
                entry_id, source_path, target_path, exception)
            self.recorder.step(gettext(
                    'account_de_sfirm.msg_camt_move_failed', file=name,
                    target=target_path, error=exception), 'error')
            self.feedback.error.append(entry_id)
            self.results[entry_id] = 'error'
            return
        values = {'moved_at': _now()}
        level, text = 'info', None
        if result == files.MOVED:
            text = gettext(
                'account_de_sfirm.msg_camt_moved', file=name,
                target=target_path)
        elif result == files.ORIGINAL_KEPT:
            level = 'warning'
            text = gettext(
                'account_de_sfirm.msg_camt_original_kept', file=name,
                target=target_path, path=source_path)
        elif result == files.SOURCE_CHANGED:
            level = 'warning'
            values['target_path'] = None
            text = gettext(
                'account_de_sfirm.msg_camt_source_changed', file=name,
                path=source_path)
        elif result == files.SOURCE_MISSING:
            level = 'warning'
            values['target_path'] = None
            text = gettext(
                'account_de_sfirm.msg_camt_source_missing', file=name,
                path=source_path)
        else:
            level = 'error'
            text = gettext(
                'account_de_sfirm.msg_camt_target_exists', file=name,
                target=target_path)
            values = None
        if level != 'info':
            logger.warning("SFirm statement file %s: %s", entry_id, text)
        if values:
            if level != 'info':
                values['message'] = text
            with self._transaction(), without_check_access(), \
                    Transaction().set_context(_log=True):
                CamtFile.write([CamtFile(entry_id)], values)
                self._link(entry_id)
        if recovery:
            self.recorder.recovery(text)
        else:
            self.recorder.step(text, level)
        if level != 'info':
            self.results[entry_id] = level
        if level == 'error':
            self.feedback.error.append(entry_id)

    def _new_target(self, entry_id, target_path, folder):
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        relative = posixpath.dirname(target_path)
        with self._transaction(), without_check_access(), \
                Transaction().set_context(_log=True):
            entry = CamtFile(entry_id)
            pending = CamtFile.search([
                    ('directory', '=', entry.directory.id),
                    ('id', '!=', entry_id),
                    ('target_path', 'like', relative + '/%'),
                    ('moved_at', '=', None),
                    ])
            name = files.unique_name(
                folder, entry.filename,
                [posixpath.basename(p.target_path) for p in pending])
            target_path = posixpath.join(relative, name)
            CamtFile.write([entry], {'target_path': target_path})
        return target_path

    # Discard, Reprocess, Continue

    def discard(self, ids, reason=None):
        for entry_id in ids:
            self.step(entry_id, 'discard', self._discard, reason)

    def _discard(self, entry, reason):
        skip = self._skip(entry, 'discard')
        if skip:
            return skip
        return Outcome('discarded', gettext(
                'account_de_sfirm.msg_camt_discarded', reason=reason),
            values={'reason': reason, 'message': None})

    def reprocess(self, ids, reason=None):
        """Error, Ignored, Discarded -> again from the step with the error
        (Check or Assign), then on up to Ready to Import"""
        for entry_id in ids:
            self.step(entry_id, 'reprocess', self._reprocess, reason)
        self.check(self._filter(ids, 'new'))
        self.assign(self._filter(ids, 'checked'))

    def _reprocess(self, entry, reason):
        skip = self._skip(entry, 'reprocess')
        if skip:
            return skip
        state = 'checked' if entry.error_step == 'assign' else 'new'
        values = {'message': None, 'error_step': None}
        if reason:
            values['reason'] = reason
        return Outcome(state, gettext(
                'account_de_sfirm.msg_camt_reprocess',
                state=entry.state_string), values=values)

    def _filter(self, ids, state):
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        with self._transaction(), without_check_access():
            return [e.id for e in CamtFile.browse(ids) if e.state == state]

    def proceed(self, ids):
        "F7: Check, Assign, Import one after the other for these entries"
        self.check(self._filter(ids, 'new'))
        self.assign(self._filter(ids, 'checked'))
        self.import_(self._filter(ids, 'ready'))


class CamtFileCollectStart(ModelView):
    __name__ = 'sfirm.camt.file.collect.start'
    __string__ = "Fetch SFirm Statement Files"

    directory = fields.Many2One(
        'sfirm.directory', "Exchange Directory",
        domain=[('camt_import', '=', True)],
        help="Leave empty for all exchange directories.")


class CamtFileCollect(Wizard):
    """F10: Collect, Check and Assign for one or all exchange
    directories"""
    __name__ = 'sfirm.camt.file.collect'

    start = StateView(
        'sfirm.camt.file.collect.start',
        'account_de_sfirm.camt_file_collect_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Fetch", 'collect', 'tryton-ok', default=True),
            ])
    collect = StateTransition()

    def default_start(self, fields):
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        CamtFile.check_exchange()
        return {}

    def transition_collect(self):
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        Directory = pool.get('sfirm.directory')
        if self.start.directory:
            directories = [self.start.directory]
            if not directories[0].camt_import:
                directories = []
        else:
            directories = Directory.search([
                    ('camt_import', '=', True),
                    ], order=[('name', 'ASC'), ('id', 'ASC')])
        CamtFile.collect_new(directories)
        return 'end'

    def end(self):
        # reload the list when started from it; from the menu there is no
        # list, and the client would reload the whole interface
        if self.model:
            return 'reload'


class CamtFileReasonStart(ModelView):
    __name__ = 'sfirm.camt.file.reason.start'
    __string__ = "SFirm Statement File Reason"

    files = fields.Many2Many(
        'sfirm.camt.file', None, None, "Statement Files", readonly=True)
    reason_required = fields.Boolean("Reason Required", readonly=True)
    reason = fields.Text(
        "Reason", states={
            'required': Bool(Eval('reason_required')),
            })


class _ReasonWizard(Wizard):
    "Discard and Reprocess with a reason"
    #: function of the processor and whether the reason is required
    _function = None

    start = StateView(
        'sfirm.camt.file.reason.start',
        'account_de_sfirm.camt_file_reason_start_view_form', [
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
            if r.state in FUNCTION_STATES[self._function]]

    def default_start(self, fields):
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        CamtFile.check_exchange()
        records = self._records()
        return {
            'files': [r.id for r in records],
            'reason_required': self._reason_required(records),
            }

    def transition_apply(self):
        pool = Pool()
        CamtFile = pool.get('sfirm.camt.file')
        records = self._records()
        reason = (self.start.reason or '').strip() or None
        # the server checks the reason again
        if self._reason_required(records) and not reason:
            raise UserError(gettext('account_de_sfirm.msg_camt_reason'))
        if records:
            CamtFile.execute(self._function, records, reason=reason)
        return 'end'

    def end(self):
        return 'reload'


class CamtFileDiscard(_ReasonWizard):
    "Discard with a required reason (4.2)"
    __name__ = 'sfirm.camt.file.discard'
    _function = 'discard'

    def _reason_required(self, records):
        return True


class CamtFileReprocess(_ReasonWizard):
    "Reprocess; reason required for discarded entries (4.2)"
    __name__ = 'sfirm.camt.file.reprocess'
    _function = 'reprocess'

    def _reason_required(self, records):
        return any(r.state == 'discarded' for r in records)
