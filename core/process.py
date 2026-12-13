# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Common parts of the file functions of camt (S03) and pain (S05), taken
out of camt/camt_file.py (working paper S05 F10) without change of
behavior: entries written only by the system (SystemMixin), the result of
one step (Outcome), the feedback to the user (Feedback, D10), one run per
exchange directory and direction under the advisory lock with one
transaction per entry and step (Processor, D6, N-11) and the functions of
the list (ProcessMixin)."""
import datetime
from collections import OrderedDict
from contextlib import contextmanager

from trytond.exceptions import UserError, UserWarning
from trytond.i18n import gettext
from trytond.model import fields
from trytond.model.exceptions import AccessError
from trytond.modules.account_statement.exceptions import ImportStatementError
from trytond.pool import Pool
from trytond.transaction import Transaction, check_access, without_check_access

from . import config, lock, logmask, paths, xsd

#: S17: the filter masks IBANs in every line
logger = logmask.logger()

#: triggers of the cron (S03.1): no notification for a refused run (S03.2)
CRON_TRIGGERS = {'cron', 'cron_manual'}


def external():
    "True for a client call with access check"
    transaction = Transaction()
    return bool(transaction.user and transaction.check_access)


def now():
    return datetime.datetime.now()


def run_language(directory):
    """S05.4: language of the texts a run writes (steps, summary, message of
    the entries). A call by hand keeps the language of the user (context);
    a run of the scheduler (user 0 without language) takes the language of
    the party of the first company of the directory that has one, otherwise
    None (the default language of the database)."""
    if Transaction().context.get('language'):
        return None
    with without_check_access():
        for company in sorted(directory.companies, key=lambda c: c.id):
            lang = company.party.lang
            if lang:
                return lang.code
    return None


def message_text(exception):
    return getattr(exception, 'message', None) or str(exception)


class StandardCallError(Exception):
    """S13: a function of the Tryton standard called by the module failed;
    function is the ir.message of its label, kind the name of the
    exception class for a programming error of the standard (F3), None for
    a refusal to the user (UserError, UserWarning, validation errors)"""

    def __init__(self, function, message, kind=None):
        super().__init__(function, message, kind)
        self.function = function
        self.message = message
        self.kind = kind

    def text(self):
        "The message of the step, in the current language"
        error = self.message
        if self.kind:
            error = '%s: %s' % (self.kind, error)
        return gettext(
            'account_banking_folder.msg_standard_failed',
            function=gettext('account_banking_folder.' + self.function),
            error=error)


@contextmanager
def standard_call(function):
    """S13: frame of a call of the Tryton standard; function is the id of
    the ir.message with its label (msg_standard_*). A refusal of the
    standard keeps its text, any other exception gets its kind and a
    traceback in the server log (F3). The exception is raised again as
    StandardCallError, so the step is rolled back as before. The import
    wizard wraps any error of the parsing as ImportStatementError: its cause
    counts (S10)."""
    try:
        yield
    except StandardCallError:
        raise
    except Exception as exception:
        error = exception
        if isinstance(exception, ImportStatementError) and exception.__cause__:
            error = exception.__cause__
        if isinstance(error, (UserError, UserWarning)):
            kind = None
        else:
            kind = type(error).__name__
            logger.error(
                "error in the Tryton standard (%s)", function, exc_info=error)
        raise StandardCallError(
            function, message_text(error), kind) from error


#: S11: reasons of an unusable XSD folder and of an XSD not loaded
XSD_FOLDER_REASONS = {
    xsd.NOT_ABSOLUTE: 'msg_xsd_reason_not_absolute',
    xsd.MISSING: 'msg_xsd_reason_missing',
    xsd.NOT_FOLDER: 'msg_xsd_reason_not_folder',
    xsd.UNREADABLE: 'msg_xsd_reason_unreadable',
    }
XSD_LOAD_REASONS = {
    xsd.SYNTAX: 'msg_xsd_reason_syntax',
    xsd.NOT_SCHEMA: 'msg_xsd_reason_not_schema',
    xsd.DTD: 'msg_xsd_reason_dtd',
    xsd.OUTSIDE: 'msg_xsd_reason_outside',
    xsd.INVALID: 'msg_xsd_reason_invalid',
    }


def xsd_findings():
    """S11: (schemas or None, [(text, level)]) of the option xsd_dir: the
    folder cannot be used (warning, also in the log, F2), the XSD files not
    loaded (warning) and, with schemas, None as text of the folder; nothing
    without option"""
    folder = config.xsd_dir()
    if folder is None:
        return None, []
    try:
        schemas = xsd.load(folder)
    except xsd.FolderError as exception:
        reason = gettext(
            'account_banking_folder.' + XSD_FOLDER_REASONS[exception.code])
        logger.warning(
            "XSD folder %s cannot be used (%s): no XSD check",
            folder, exception.code)
        return None, [(gettext(
                    'account_banking_folder.msg_xsd_folder_unusable',
                    folder=folder, reason=reason), 'warning')]
    lines = []
    for name, code, detail in schemas.failed:
        logger.warning("XSD %s not loaded (%s): %s", name, code, detail)
        lines.append((gettext(
                    'account_banking_folder.msg_xsd_schema_failed', file=name,
                    reason=gettext(
                        'account_banking_folder.' + XSD_LOAD_REASONS[code],
                        detail=detail[:200])), 'warning'))
    return schemas, lines


def load_schemas(recorder):
    """S11 (4.2): schemas of the option xsd_dir for a run, warnings as
    steps of the run (once per run); None without check"""
    schemas, lines = xsd_findings()
    for text, level in lines:
        recorder.step(text, level)
    return schemas


class SystemMixin:
    """Written only by the system (D7): no create, write or delete from
    outside, never deleted, no copy"""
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
                    'account_banking_folder.msg_camt_delete', model=model))
        if mode in {'create', 'write'} and external:
            raise AccessError(gettext(
                    'account_banking_folder.msg_camt_write', model=model))

    @classmethod
    def copy(cls, records, default=None):
        if records:
            raise AccessError(gettext(
                    'account_banking_folder.msg_camt_copy',
                    model=cls.__names__()['model']))
        return super().copy(records, default=default)


#: S11 (4.5): XSD check of an entry
XSD_STATES = [
    (xsd.NOT_CHECKED, "Not Checked"),
    (xsd.VALID, "Valid"),
    (xsd.DEVIATION, "Deviation"),
    ]
#: S11 (4.4): domain of the entries without XSD deviation (also those
#: created before S11 with an empty field)
NO_XSD_DEVIATION = ('xsd_state', 'in', [None, xsd.NOT_CHECKED, xsd.VALID])


class XsdMixin:
    """S11 (4.5, F5): result of the optional XSD check at the entry, only
    written by the system; a mark, not a state"""
    __slots__ = ()
    xsd_state = fields.Selection(
        XSD_STATES, "XSD", readonly=True, sort=False,
        help="Result of the check against the XSD files of the option "
        "xsd_dir at the last check.")
    xsd_schema = fields.Char(
        "XSD Schema", readonly=True,
        help="The XSD file the file is valid against.")
    xsd_message = fields.Text(
        "XSD Messages", readonly=True,
        help="The first deviations per schema.")

    @classmethod
    def default_xsd_state(cls):
        return xsd.NOT_CHECKED


class Feedback:
    """Entries for the notification (F5, D10, S05.3 F16): new entries,
    entries done with a hint to the user (camt imported, pain exported),
    entries that need an action of the user, duplicates, errors, refused
    runs; directories not processed count as errors. Each entry is reported
    in the run in which it reaches its state (once per event)."""
    #: model of the entries
    _model = None
    #: ir.message ids: text and label by hand, text for the subscribers
    _msg_notify = None
    _msg_notify_label = None
    _msg_notify_directory = None
    #: S05.3: ir.message ids of the parts "done" (with the hint to the
    #: user) and "action needed" (count)
    _msg_part_done = None
    _msg_part_action = None
    #: S05.3: parts followed by "; " instead of ", " (they end with a hint)
    _hint_parts = {
        'account_banking_folder.msg_notify_imported',
        'account_banking_folder.msg_notify_exported',
        }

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
        #: S05.3 (F16): entries that reached a state in which the user must
        #: act (Ready to Import / Ready to Export without the automatic)
        self.action = []
        #: S05.3 (F16): entries done with a hint to the user (camt imported:
        #: check and post the statement; pain exported into OUT_PAIN:
        #: authorize and send in the banking software)
        self.done = []
        #: S11 (4.6): entries checked with an XSD deviation (held for the
        #: decision of the user)
        self.xsd = []

    #: lists merged by merge()
    _lists = [
        'new', 'duplicate', 'error', 'refused', 'failed', 'runs', 'action',
        'done', 'xsd']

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
            for name in cls._lists:
                getattr(merged, name).extend(getattr(feedback, name))
        return merged

    def _news(self):
        "Lists that ask for a notification besides refused runs"
        return [
            self.new, self.duplicate, self.error, self.failed, self.action,
            self.done, self.xsd]

    def _attention(self):
        """S05.3: further entries that need the user (after the
        duplicates); S11: XSD deviations"""
        return self.xsd

    def _ids(self):
        """S05.3 (F16): entries of the notification in the order errors,
        action needed (duplicates, not picked up, to import or export),
        new, imported or exported"""
        return list(OrderedDict.fromkeys(
                self.error + self.duplicate + self._attention()
                + self.action + self.new + self.done))

    def _error_count(self):
        return len(OrderedDict.fromkeys(self.error)) + len(self.failed)

    def _warning(self, error, refused):
        return bool(
            error or self.duplicate or refused or self.action or self.xsd)

    @staticmethod
    def _count(entries):
        return len(OrderedDict.fromkeys(entries))

    def _parts(self, error, refused):
        """S05.3 (F16): (ir.message id, count) of the text, in the order of
        the text; only counts other than 0 are shown"""
        return [
            ('account_banking_folder.msg_notify_new', self._count(self.new)),
            (self._msg_part_done, self._count(self.done)),
            (self._msg_part_action, self._count(self.action)),
            ('account_banking_folder.msg_notify_xsd', self._count(self.xsd)),
            ('account_banking_folder.msg_notify_duplicate',
                self._count(self.duplicate)),
            ('account_banking_folder.msg_notify_error', error),
            ('account_banking_folder.msg_notify_refused', refused),
            ]

    @classmethod
    def parts_text(cls, parts):
        """The text of the parts other than 0, in the current language; a
        part ending with a hint is followed by "; " """
        text = ''
        separator = ''
        for message, count in parts:
            if not (message and count):
                continue
            text += separator + gettext(message, count=count)
            separator = '; ' if message in cls._hint_parts else ', '
        return text

    def notify(self):
        pool = Pool()
        Model = pool.get(self._model)
        Notification = pool.get('res.notification')
        # S03.2: a refused run is notified only for a call by hand
        refused = self.refused if self.trigger not in CRON_TRIGGERS else []
        if not (any(self._news()) or refused):
            return
        ids = self._ids()
        error = self._error_count()
        icon = ('tryton-warning' if self._warning(error, refused)
            else 'tryton-info')
        if self.to_subscribers(self.trigger):
            self._notify_subscribers(ids, icon, error)
            return
        description = gettext(
            self._msg_notify,
            parts=self.parts_text(self._parts(error, len(refused))))
        label = gettext(self._msg_notify_label)
        if ids:
            Model.notify_user(
                Model.browse(ids), icon, label, description=description)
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
            icon, self._model, ids, self._msg_notify_directory,
            user_domain=user_domain, parts=self._parts(error, 0),
            directory=name)


class Outcome:
    """Result of one entry in one step: new state (None = unchanged),
    values, step text and level, file action after the commit"""

    def __init__(self, state=None, text=None, level='info', values=None,
            move=False, skipped=False, not_ready=False, details=None,
            secrets=()):
        self.state = state
        self.text = text
        self.level = level
        self.values = values or {}
        self.move = move
        self.skipped = skipped
        #: skipped because the entry is not ready; the reason is kept in the
        #: message of the entry
        self.not_ready = not_ready
        #: S11: further lines of the run after the step (info)
        self.details = details or []
        #: S17 (F3): account numbers without IBAN form that the module put
        #: into the text; masked in the server log only
        self.secrets = tuple(secrets)


class XsdCheck:
    """S11: result of the XSD check of one entry: values of the entry
    (xsd_state, xsd_schema, xsd_message), text and level of the note in the
    run, detail lines (F6)"""

    def __init__(self, state, schema=None, message=None, text=None,
            level='info', details=None):
        self.state = state
        self.values = {
            'xsd_state': state,
            'xsd_schema': schema,
            'xsd_message': message,
            }
        self.text = text
        self.level = level
        self.details = details or []

    @property
    def deviation(self):
        return self.state == xsd.DEVIATION


class Processor:
    """One run of a function for one exchange directory and one direction
    (not a model)"""
    #: direction of the run and of the lock (D6)
    direction = None
    #: model of the entries and the relation run - entry (F12)
    model = None
    relation = None
    #: field of the directory that switches the direction on
    enabled_field = None
    #: folder fields of the direction (F-CONF-04)
    folder_fields = ()
    #: field of the message and of the error step of the entries
    message_field = 'message'
    error_step_field = 'error_step'
    #: states each function works on
    function_states = {}
    #: states whose message is kept on a change of state
    review_states = ()
    #: S05.3 (F16): state in which the user must act unless the field of
    #: the directory does it automatically
    action_state = None
    auto_field = None
    #: S05.3 (F16): state that is done with a hint to the user (camt
    #: imported; pain is exported only by the rename after the commit)
    done_state = None
    #: ir.message ids
    _msg_locked = None
    _msg_inactive = None
    _msg_run_failed = 'account_banking_folder.msg_camt_run_failed'
    #: S06 (D13): summary of the run (camt "collected", pain "prepared")
    _msg_summary = 'account_banking_folder.msg_camt_summary'
    #: S11 (4.4): step text of an entry held because of an XSD deviation
    _msg_xsd_held = None
    #: S11 (4.4): state of the main way reached by the check in which an
    #: XSD deviation holds the entry (camt Checked, pain Ready to Export)
    xsd_hold_state = None

    def __init__(self, directory, root, recorder, feedback):
        self.directory = directory
        self.root = root
        self.recorder = recorder
        self.feedback = feedback
        #: S03.3: result per entry of this run (the last step counts):
        #: done, not_ready, warning, error
        self.results = OrderedDict()
        self.collected = 0
        #: S11: schemas of the run (loaded at the first check), False when
        #: there is no XSD check
        self._schemas = None
        #: S11 (4.4): the user confirmed to go on despite an XSD deviation
        self.xsd_confirmed = False
        self._xsd_noted = set()

    @classmethod
    def run(cls, directory, function, trigger, feedback, ids=None,
            **kwargs):
        """Run with lock (D6): Run.recording, lock, refuse when it is held,
        recovery of the runs and of the file actions (N-11), function"""
        pool = Pool()
        Run = pool.get('banking.run')
        Directory = pool.get('banking.folder')
        name = '%s_%s' % (cls.direction, function.rstrip('_'))
        root = Run.check_exchange()
        # the settings as stored, not those of an instance of the caller
        directory = Directory(directory.id)
        with Run.recording(cls.direction, name, trigger, directory=directory,
                recover=False) as recorder:
            feedback.runs.append(recorder.run_id)
            with lock.directory_lock(directory.id, cls.direction) as locked:
                if not locked:
                    text = gettext(
                        cls._msg_locked, directory=directory.rec_name)
                    recorder.refuse(text)
                    feedback.refused.append(directory.id)
                    return
                recorder.recover_runs()
                processor = cls(directory, root, recorder, feedback)
                if not processor.prepare():
                    feedback.failed.append(directory.id)
                    recorder.finish(gettext(cls._msg_run_failed))
                    return
                processor.recover()
                getattr(processor, function)(ids, **kwargs)
                recorder.finish(processor.summary())

    # Preparation

    def prepare(self):
        """Directory active, direction on, folders present (F-CONF-04,
        F-CONF-08); otherwise an error step and nothing processed"""
        directory = self.directory
        if (not directory.active
                or not getattr(directory, self.enabled_field)):
            self.recorder.step(gettext(
                    self._msg_inactive,
                    directory=directory.rec_name), 'error')
            return False
        findings = [
            f for f in directory.folder_findings(self.root)
            if f[0] in self.folder_fields]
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
            self._msg_summary,
            collected=self.collected, done=done,
            not_ready=results.count('not_ready'),
            warning=results.count('warning'),
            error=results.count('error'))

    def recover(self):
        "Complete the file actions of earlier runs (N-11 (5))"

    # XSD check (S11, D17)

    def schemas(self):
        """The schemas of the option xsd_dir, loaded once per run (4.2);
        None without option or when the folder cannot be used (warning in
        the run and in the log, F2); an XSD that cannot be loaded is noted
        once per run and ignored"""
        if self._schemas is None:
            self._schemas = load_schemas(self.recorder) or False
        return self._schemas or None

    def xsd_check(self, data):
        """XsdCheck of the data (X1-X3, F1, F4, F6); not checked without
        schemas"""
        schemas = self.schemas()
        if schemas is None:
            return XsdCheck(xsd.NOT_CHECKED)
        result = xsd.validate(schemas, data)
        if result.state == xsd.VALID:
            return XsdCheck(xsd.VALID, schema=result.schema, text=gettext(
                    'account_banking_folder.msg_xsd_valid',
                    schema=result.schema))
        if result.state == xsd.NOT_CHECKED:
            if result.namespace is None:
                return XsdCheck(xsd.NOT_CHECKED)
            return XsdCheck(xsd.NOT_CHECKED, text=gettext(
                    'account_banking_folder.msg_xsd_no_schema',
                    namespace=result.namespace or '-'))
        lines = [
            gettext('account_banking_folder.msg_xsd_line',
                schema=name, line=line, message=message)
            for name, messages in result.errors
            for line, message in messages]
        details = lines[:xsd.MAX_RUN]
        if len(lines) > xsd.MAX_RUN:
            details.append(gettext(
                    'account_banking_folder.msg_xsd_more',
                    count=len(lines) - xsd.MAX_RUN))
        return XsdCheck(
            xsd.DEVIATION, message=xsd.truncate('\n'.join(lines)),
            text=gettext(
                'account_banking_folder.msg_xsd_deviation',
                count=len(result.errors), namespace=result.namespace),
            level='warning', details=details)

    def xsd_outcome(self, state, check, values, text=None, level='info'):
        """Outcome of a check with the XSD result: the deviation is the text
        of the step (and the message of the entry) when the entry reaches
        the state of the main way, otherwise a detail line"""
        values = dict(values, **check.values)
        details = []
        if check.deviation and state == self.xsd_hold_state:
            if text:
                details.append(text)
            text, level = check.text, check.level
        elif check.text:
            details.append(check.text)
        return Outcome(state, text, level, values=values,
            details=details + check.details)

    def _skip_reprocess(self, entry):
        """S11.1 (F11): Reprocess also from the state held by an XSD
        deviation (camt Checked, pain Ready to Export)"""
        if (entry.state == self.xsd_hold_state
                and entry.xsd_state == xsd.DEVIATION):
            return None
        return self._skip(entry, 'reprocess')

    def xsd_held(self, entry):
        """S11 (4.4): Outcome when the entry has an XSD deviation and the
        user did not confirm to go on; None otherwise"""
        if entry.xsd_state != xsd.DEVIATION:
            return None
        if self.xsd_confirmed:
            if entry.id in self._xsd_noted:
                return None
            self._xsd_noted.add(entry.id)
            self.recorder.step(gettext(
                    'account_banking_folder.msg_camt_step',
                    file=self._entry_name(entry),
                    text=gettext('account_banking_folder.msg_xsd_confirmed')),
                'warning')
            return None
        return Outcome(skipped=True, text=gettext(self._msg_xsd_held))

    # Transactions (N-11 (1))

    def _transaction(self):
        return Transaction().new_transaction()

    def _read(self, domain):
        "ids of entries of the directory, read in a new transaction"
        pool = Pool()
        Model = pool.get(self.model)
        with self._transaction(), without_check_access():
            records = Model.search(
                [('directory', '=', self.directory.id)] + domain,
                order=[('id', 'ASC')])
            return [r.id for r in records]

    def _link(self, entry_id):
        "F12: the run is linked to the entry"
        pool = Pool()
        Relation = pool.get(self.relation)
        run_id = self.recorder.run_id
        if not Relation.search([
                    ('run', '=', run_id), ('file', '=', entry_id)]):
            Relation.create([{'run': run_id, 'file': entry_id}])

    def _entry_name(self, entry):
        return entry.filename

    def step(self, entry_id, step, function, *args):
        """One entry and one step in a transaction of its own (N-11 (1)):
        the change of the database and the new state are committed
        together; on an exception the transaction is rolled back and the
        error is written in a new transaction (N-03). The file action
        follows after the commit (N-11 (2))."""
        pool = Pool()
        Model = pool.get(self.model)
        message = self.message_field
        try:
            with self._transaction(), without_check_access(), \
                    Transaction().set_context(_log=True):
                entry = Model(entry_id)
                name = self._entry_name(entry)
                outcome = function(entry, *args)
                if outcome.not_ready:
                    # S03.3: the reason also in the list, state unchanged
                    if getattr(entry, message) != outcome.text:
                        Model.write([entry], {message: outcome.text})
                elif not outcome.skipped:
                    values = dict(outcome.values)
                    if outcome.state:
                        values['state'] = outcome.state
                    if outcome.state == 'error':
                        if self.error_step_field:
                            values.setdefault(self.error_step_field, step)
                        values[message] = outcome.text
                    elif outcome.state:
                        if self.error_step_field:
                            values.setdefault(self.error_step_field, None)
                        values.setdefault(message, (
                                outcome.text
                                if (outcome.level != 'info'
                                    or outcome.state in self.review_states)
                                else None))
                    if values:
                        Model.write([entry], values)
                    self._link(entry_id)
        except StandardCallError as exception:
            # S13: the error comes from the Tryton standard; the traceback
            # of a programming error is already in the log
            text = exception.text()
            logger.warning(
                "%s entry %s: step %s: %s",
                self.direction, entry_id, step, text)
            name = self._step_error(entry_id, step, text)
            outcome = Outcome('error', text, 'error')
        except Exception as exception:
            logger.exception(
                "%s entry %s: step %s failed",
                self.direction, entry_id, step)
            text = gettext(
                'account_banking_folder.msg_camt_step_failed',
                error=message_text(exception))
            name = self._step_error(entry_id, step, text)
            outcome = Outcome('error', text, 'error')
        self.report(entry_id, name, outcome)
        if outcome.move:
            self.move(entry_id)
        return outcome

    def _step_error(self, entry_id, step, text):
        """The failed step (rolled back) as Error of the entry, in a new
        transaction (N-03); returns the name of the entry"""
        pool = Pool()
        Model = pool.get(self.model)
        with self._transaction(), without_check_access(), \
                Transaction().set_context(_log=True):
            entry = Model(entry_id)
            name = self._entry_name(entry)
            values = {'state': 'error', self.message_field: text}
            if self.error_step_field:
                values[self.error_step_field] = step
            Model.write([entry], values)
            self._link(entry_id)
        return name

    def move(self, entry_id, recovery=False):
        "File action after the commit"
        raise NotImplementedError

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
                'account_banking_folder.msg_camt_step', file=name,
                text=outcome.text or self._state_text(outcome.state)),
            level, secrets=outcome.secrets)
        for line in outcome.details:
            self.recorder.step(gettext(
                    'account_banking_folder.msg_camt_step', file=name,
                    text=line))
        if outcome.state == 'error':
            self.feedback.error.append(entry_id)
        elif outcome.state == 'duplicate':
            self.feedback.duplicate.append(entry_id)
        elif (outcome.state and outcome.state == self.xsd_hold_state
                and outcome.values.get('xsd_state') == xsd.DEVIATION):
            # S11 (4.6): held for the decision of the user (once, when the
            # check finds it)
            self.feedback.xsd.append(entry_id)
        elif (outcome.state and outcome.state == self.action_state
                and not getattr(self.directory, self.auto_field)):
            # S05.3 (F16): the user must act (once, when it is reached)
            self.feedback.action.append(entry_id)
        elif outcome.state and outcome.state == self.done_state:
            self.feedback.done.append(entry_id)

    def _state_text(self, state):
        pool = Pool()
        Model = pool.get(self.model)
        return gettext(
            'account_banking_folder.msg_camt_state',
            state=dict(Model.fields_get(['state'])['state']['selection'])
            .get(state, state or '-'))

    def _skip(self, entry, function):
        "Outcome for an entry in a state the function does not handle"
        if entry.state in self.function_states[function]:
            return None
        return Outcome(skipped=True, text=gettext(
                'account_banking_folder.msg_camt_skipped',
                state=entry.state_string))

    def _filter(self, ids, state):
        pool = Pool()
        Model = pool.get(self.model)
        with self._transaction(), without_check_access():
            return [e.id for e in Model.browse(ids) if e.state == state]


class ProcessMixin:
    """Functions of the list (S03, S05): display mode, visibility (F11),
    one run per directory, feedback"""
    __slots__ = ()
    #: ir.message id when an entry of another company is processed
    _msg_access = None

    @classmethod
    def _processor(cls):
        raise NotImplementedError

    @classmethod
    def _feedback(cls):
        raise NotImplementedError

    @classmethod
    def check_exchange(cls):
        "Display mode (D10): message, no run"
        Run = Pool().get('banking.run')
        return Run.check_exchange()

    @classmethod
    def check_visible(cls, records):
        """F11: by hand only the entries the user sees (record rule of the
        companies)"""
        if not external():
            return
        ids = {r.id for r in records}
        visible = {r.id for r in cls.search([('id', 'in', list(ids))])}
        if ids - visible:
            raise AccessError(gettext(cls._msg_access))

    @classmethod
    def user_directories(cls, directory=None):
        """S15: exchange directories of a wizard of the list: the selected
        one, which the user must see, otherwise the active ones of the
        direction the user sees (record rule: one of its companies is a
        company of the user). The client runs the states of a wizard
        without access check, so the rule is applied here; not for the
        root user."""
        pool = Pool()
        Directory = pool.get('banking.folder')
        enabled = cls._processor().enabled_field
        with check_access():
            if directory:
                # an archived one is refused by its run
                with Transaction().set_context(active_test=False):
                    found = Directory.search([('id', '=', directory.id)])
                if not found:
                    raise AccessError(gettext(cls._msg_access))
                found = [d for d in found if getattr(d, enabled)]
            else:
                found = Directory.search(
                    [(enabled, '=', True)],
                    order=[('name', 'ASC'), ('id', 'ASC')])
        # the records without the context of the access check
        return Directory.browse([d.id for d in found])

    @classmethod
    def execute(cls, function, records, trigger='list', **kwargs):
        """Run function for the records, one run per directory; notifies
        the user only on errors, duplicates or new files (F5)"""
        cls.check_exchange()
        cls.check_visible(records)
        by_directory = OrderedDict()
        for record in sorted(records, key=lambda r: r.id):
            by_directory.setdefault(record.directory, []).append(record.id)
        feedback = cls._feedback()(trigger)
        for directory, ids in by_directory.items():
            cls._processor().run(
                directory, function, trigger, feedback, ids=ids, **kwargs)
        feedback.notify()
        return feedback

    @classmethod
    def run_directories(cls, directories, function, trigger='list'):
        """function for the directories, one run per directory, one
        notification"""
        cls.check_exchange()
        feedback = cls._feedback()(trigger)
        for directory in directories:
            cls._processor().run(directory, function, trigger, feedback)
        feedback.notify()
        return feedback

    @classmethod
    def _process_directories(
            cls, directories, function, trigger, msg_no_directory):
        """S03.1: per directory one run of function; an error in one
        directory does not stop the others (N-03); without directory one run
        without directory (L3). Notification: for the scheduler to the
        subscribers per directory, by hand one to the user. Returns the
        feedback per directory."""
        pool = Pool()
        Run = pool.get('banking.run')
        processor = cls._processor()
        Feedback = cls._feedback()
        cls.check_exchange()
        feedbacks = []
        if not directories:
            with Run.recording(
                    processor.direction,
                    '%s_%s' % (processor.direction, function), trigger,
                    recover=False) as recorder:
                text = gettext(msg_no_directory)
                recorder.step(text)
                recorder.finish(text)
            return feedbacks
        for directory in directories:
            feedback = Feedback(trigger, directory=directory)
            language = run_language(directory)
            context = {'language': language} if language else {}
            try:
                with Transaction().set_context(**context):
                    processor.run(directory, function, trigger, feedback)
            except Exception:
                # the run is Aborted with the error (recorder)
                logger.exception(
                    "exchange folder %s: %s not processed",
                    directory.id, processor.direction)
                feedback.failed.append(directory.id)
            feedbacks.append(feedback)
        if Feedback.to_subscribers(trigger):
            for feedback in feedbacks:
                feedback.notify()
        else:
            Feedback.merge(trigger, feedbacks).notify()
        return feedbacks

    @classmethod
    def _cron_display_mode(cls, method):
        """D10: True in display mode (one line in the log, no run, no
        error)"""
        try:
            cls.check_exchange()
        except UserError as exception:
            logger.info(
                "Cron %s: display mode, nothing processed (%s)",
                method, message_text(exception))
            return True
        return False

    def _write(self, values):
        "Change of the system, logged in ir.model.log"
        with without_check_access(), \
                Transaction().set_context(_log=True):
            self.__class__.write([self], values)
