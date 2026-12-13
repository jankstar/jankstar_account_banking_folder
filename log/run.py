# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Run log banking.run (working paper S08, O10): one record per call of a
function for one exchange directory and one direction (F1), with every
step as a line of text. The run and each step are committed in a
transaction of their own, so the run survives a rollback of the work
transaction; the same lines go to the Python logger (N-04)."""
import contextlib
import datetime
import logging

from sql import Literal, Null
from sql.operators import Exists

from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.model import ModelSQL, ModelView, fields
from trytond.model.exceptions import AccessError
from trytond.pool import Pool
from trytond.pyson import Eval, If
from trytond.transaction import Transaction, without_check_access
from trytond.wizard import Button, StateTransition, StateView, Wizard

from ..core import config, logmask

#: S17: the filter masks IBANs in every line
logger = logmask.logger()

DIRECTIONS = [
    ('camt', "Statements (camt)"),
    ('pain', "Payments (pain)"),
    ('directories', "Exchange Folders"),
    ]
#: S08 F2: only "Check Folders"; S03 and S05 add their functions with
#: Run.add_functions() in their __setup__
FUNCTIONS = [
    ('check_directories', "Check Folders"),
    ]
#: S08 F3; no trigger "Done" (D9), no standard wizard (L1)
TRIGGERS = [
    ('cron', "Cron, started automatically"),
    ('cron_manual', "Cron, started manually"),
    ('list', "List"),
    ('button', "Button"),
    ]
#: S08 F5
STATES = [
    ('running', "Running"),
    ('done', "Done"),
    ('error', "With Errors"),
    ('refused', "Refused"),
    ('aborted', "Aborted"),
    ]
#: Levels of a step (4.3); recovery for the steps of the restart (F8)
INFO, WARNING, ERROR, RECOVERY = 'info', 'warning', 'error', 'recovery'
_LOG_LEVELS = {
    INFO: logging.INFO,
    WARNING: logging.WARNING,
    ERROR: logging.ERROR,
    RECOVERY: logging.WARNING,
    }
_LEVEL_MESSAGES = {
    WARNING: 'msg_run_level_warning',
    ERROR: 'msg_run_level_error',
    RECOVERY: 'msg_run_level_recovery',
    }
#: S08.1 (variant c): Check Folders takes no lock (it only checks the
#: settings, F-CONF-09); its next run completes only the runs of the same
#: directory left running for more than this time, so that two checks at the
#: same time do not abort each other. camt and pain complete the runs left
#: running after they got the lock (D6), without delay (F8).
CHECK_RECOVERY_AGE = datetime.timedelta(minutes=10)
COUNTERS = [
    'count_total', 'count_done', 'count_warning', 'count_error',
    'count_recovered',
    ]
#: S08.2: states that can be acknowledged and appear as open errors
ERROR_STATES = ['error', 'aborted']
#: S08.2 (4): only finished runs count as newer run for Open Errors
FINISHED_STATES = ['done', 'error', 'aborted']
#: S08.2: fields set only once by Acknowledge
ACKNOWLEDGE_FIELDS = ['acknowledged_at', 'acknowledged_by', 'acknowledge_note']
#: Context key of Acknowledge; keys with "_" are removed from the context of
#: a client call
ACKNOWLEDGE_CONTEXT = '_banking_run_acknowledge'
#: S08.2: who may acknowledge a run of a direction (besides the accounting
#: administration, which may acknowledge all runs)
ACKNOWLEDGE_GROUPS = {
    'camt': 'account_statement.group_statement',
    'pain': 'account_payment.group_payment',
    }
ADMIN_GROUP = 'account.group_account_admin'


class LockedMixin:
    """Runs are created and changed only by the recorder and never deleted
    or copied (R-RUN-01 to -04, D7; pattern account_ebics LockedMixin)"""
    __slots__ = ()
    #: Fields the recorder may change after the creation (R-RUN-03)
    _internal_fields = set()

    @classmethod
    def check_modification(cls, mode, records, values=None, external=False):
        super().check_modification(
            mode, records, values=values, external=external)
        model = cls.__names__()['model']
        if mode == 'delete':
            # R-RUN-01: also for root and the administrator
            raise AccessError(gettext(
                    'account_banking_folder.msg_run_delete', model=model))
        if mode == 'create' and external:
            # R-RUN-02
            raise AccessError(gettext(
                    'account_banking_folder.msg_run_create', model=model))
        if mode == 'write':
            if external:
                # R-RUN-02
                raise AccessError(gettext(
                        'account_banking_folder.msg_run_write', model=model))
            forbidden = set(values or {}) - cls._internal_fields
            forbidden |= cls._check_acknowledge_values(records, values or {})
            if forbidden:
                # R-RUN-03
                raise AccessError(gettext(
                        'account_banking_folder.msg_run_write_fields',
                        model=model,
                        fields=', '.join(
                            cls.__names__(f)['field']
                            for f in sorted(forbidden))))

    @classmethod
    def _check_acknowledge_values(cls, records, values):
        """S08.2: the acknowledge fields only through Acknowledge and only
        once; returns the fields not allowed"""
        return set()

    @classmethod
    def copy(cls, records, default=None):
        # R-RUN-04
        if records:
            raise AccessError(gettext(
                    'account_banking_folder.msg_run_copy',
                    model=cls.__names__()['model']))
        return super().copy(records, default=default)


class Run(LockedMixin, ModelSQL, ModelView):
    __name__ = 'banking.run'
    __string__ = "Banking Run"
    _internal_fields = ({'history', 'end', 'state', 'summary'}
        | set(COUNTERS) | set(ACKNOWLEDGE_FIELDS))

    direction = fields.Selection(
        DIRECTIONS, "Direction", required=True, readonly=True, sort=False)
    function = fields.Selection(
        FUNCTIONS, "Function", required=True, readonly=True, sort=False)
    trigger = fields.Selection(
        TRIGGERS, "Trigger", required=True, readonly=True, sort=False)
    trigger_text = fields.Char(
        "Started", readonly=True,
        help="How the run was started, with cron method and user.")
    directory = fields.Many2One(
        'banking.folder', "Exchange Folder", readonly=True,
        ondelete='RESTRICT',
        help="Empty for a run that found no exchange folder.")
    companies = fields.Many2Many(
        'banking.run-company.company', 'run', 'company', "Companies",
        readonly=True,
        help="The companies of the exchange folder at the start of the "
        "run.")
    user = fields.Many2One(
        'res.user', "User", readonly=True, ondelete='RESTRICT',
        help="The user who started the run (root for the scheduler).")
    start = fields.DateTime("Start", required=True, readonly=True)
    end = fields.DateTime("End", readonly=True)
    state = fields.Selection(
        STATES, "State", required=True, readonly=True, sort=False)
    summary = fields.Char("Result", readonly=True)
    count_total = fields.Integer(
        "Total", readonly=True, help="Processed entries or folders.")
    count_done = fields.Integer(
        "Done", readonly=True, help="Entries or folders without finding.")
    count_warning = fields.Integer(
        "Warnings", readonly=True,
        help="Entries or folders with a warning.")
    count_error = fields.Integer(
        "Errors", readonly=True, help="Entries or folders with an error.")
    count_recovered = fields.Integer(
        "Recovered", readonly=True,
        help="Entries or runs completed by the restart.")
    history = fields.Text("Steps", readonly=True)
    # S08.2: acknowledgement of a run with errors, set once
    acknowledged_at = fields.DateTime("Acknowledged at", readonly=True)
    acknowledged_by = fields.Many2One(
        'res.user', "Acknowledged by", readonly=True, ondelete='RESTRICT')
    acknowledge_note = fields.Text("Acknowledgment Note", readonly=True)
    acknowledged = fields.Function(
        fields.Boolean("Acknowledged"),
        'get_acknowledged', searcher='search_acknowledged')
    is_open_error = fields.Function(
        fields.Boolean(
            "Open Error",
            help="With errors or aborted, the latest run of the same "
            "exchange folder, direction and function, and not "
            "acknowledged."),
        'get_is_open_error', searcher='search_is_open_error')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls._order = [
            ('start', 'DESC'),
            ('id', 'DESC'),
            ]
        cls._buttons.update({
                'acknowledge': {
                    'invisible': (~Eval('state').in_(ERROR_STATES)
                        | Eval('acknowledged_at')),
                    'depends': ['state', 'acknowledged_at'],
                    },
                })

    @classmethod
    def add_functions(cls, functions):
        """Add functions to the selection (S08 F2); for the __setup__ of
        S03 and S05"""
        known = {k for k, _ in cls.function.selection}
        cls.function.selection.extend(
            (k, s) for k, s in functions if k not in known)

    @classmethod
    def default_state(cls):
        return 'running'

    @classmethod
    def default_count_total(cls):
        return 0

    @classmethod
    def default_count_done(cls):
        return 0

    @classmethod
    def default_count_warning(cls):
        return 0

    @classmethod
    def default_count_error(cls):
        return 0

    @classmethod
    def default_count_recovered(cls):
        return 0

    def get_rec_name(self, name):
        return '%s %s' % (
            self.trigger_string or self.trigger,
            self.start.replace(microsecond=0))

    trigger_string = trigger.translated('trigger')

    def get_acknowledged(self, name):
        return bool(self.acknowledged_at)

    @classmethod
    def search_acknowledged(cls, name, clause):
        _, operator, value = clause[:3]
        if operator == '!=':
            value = not value
        return [('acknowledged_at', '!=' if value else '=', None)]

    @classmethod
    def _open_error_query(cls):
        """S08.2: ids of the runs with errors or aborted, not acknowledged,
        without a newer finished run (S08.2 (4): done, with errors, aborted;
        not refused, not running) of the same directory (also without
        directory), direction and function"""
        run = cls.__table__()
        newer = cls.__table__()
        same_directory = (
            (newer.directory == run.directory)
            | ((newer.directory == Null) & (run.directory == Null)))
        later = (
            (newer.start > run.start)
            | ((newer.start == run.start) & (newer.id > run.id)))
        exists = Exists(newer.select(
                Literal(1),
                where=same_directory
                & (newer.direction == run.direction)
                & (newer.function == run.function)
                & newer.state.in_(FINISHED_STATES)
                & later))
        return run.select(
            run.id,
            where=run.state.in_(ERROR_STATES)
            & (run.acknowledged_at == Null)
            & ~exists)

    @classmethod
    def get_is_open_error(cls, runs, name):
        cursor = Transaction().connection.cursor()
        query = cls._open_error_query()
        cursor.execute(*query)
        ids = {i for i, in cursor}
        return {r.id: r.id in ids for r in runs}

    @classmethod
    def search_is_open_error(cls, name, clause):
        _, operator, value = clause[:3]
        if operator == '!=':
            value = not value
        return [('id', 'in' if value else 'not in', cls._open_error_query())]

    @classmethod
    @ModelView.button_action('account_banking_folder.wizard_run_acknowledge')
    def acknowledge(cls, runs):
        """Opens the dialog Acknowledge (S08.2); the server checks state,
        acknowledgement and rights again"""
        cls.check_acknowledge(runs)

    @classmethod
    def check_acknowledge(cls, runs):
        """S08.2: only runs with errors or aborted, not acknowledged, and
        only by the groups of the direction or an administrator (S10)"""
        pool = Pool()
        User = pool.get('res.user')
        ModelData = pool.get('ir.model.data')
        transaction = Transaction()
        groups = None
        if transaction.user and not User.is_administrator():
            groups = set(User.get_groups())
        for run in runs:
            if run.state not in ERROR_STATES:
                raise UserError(gettext(
                        'account_banking_folder.msg_run_acknowledge_state',
                        run=run.rec_name, state=run.state_string))
            if run.acknowledged_at:
                raise UserError(gettext(
                        'account_banking_folder.msg_run_acknowledge_done',
                        run=run.rec_name,
                        user=run.acknowledged_by.rec_name
                        if run.acknowledged_by else '-',
                        date=run.acknowledged_at.replace(microsecond=0)))
            if groups is None:
                continue
            allowed = {ModelData.get_id(*ADMIN_GROUP.split('.'))}
            if run.direction in ACKNOWLEDGE_GROUPS:
                allowed.add(ModelData.get_id(
                        *ACKNOWLEDGE_GROUPS[run.direction].split('.')))
            if not groups & allowed:
                raise AccessError(gettext(
                        'account_banking_folder.msg_run_acknowledge_access',
                        run=run.rec_name, direction=run.direction_string))

    state_string = state.translated('state')
    direction_string = direction.translated('direction')

    @classmethod
    def _check_acknowledge_values(cls, records, values):
        names = set(values) & set(ACKNOWLEDGE_FIELDS)
        if not names:
            return set()
        if not Transaction().context.get(ACKNOWLEDGE_CONTEXT):
            return names
        if any(getattr(r, n) for r in records for n in ACKNOWLEDGE_FIELDS):
            raise AccessError(gettext(
                    'account_banking_folder.msg_run_acknowledge_once'))
        # Acknowledge changes nothing else
        return set(values) - set(ACKNOWLEDGE_FIELDS)

    @classmethod
    def view_attributes(cls):
        return super().view_attributes() + [
            ('/tree', 'visual',
                If(Eval('state').in_(['error', 'aborted']), 'danger',
                    If(Eval('state').in_(['running', 'refused']),
                        'warning', ''))),
            ]

    @classmethod
    def check_exchange(cls):
        """Display mode (S08 F9): with exchange off or an invalid root no
        function runs and no run is created; UserError with the reason,
        otherwise the root"""
        return config.check_access()

    @classmethod
    @contextlib.contextmanager
    def recording(cls, direction, function, trigger, directory=None,
            recover=True, recover_age=None):
        """Context of a run (working paper S08 ch. 4.3).

        The run is created and committed before the first step, every step
        is committed on its own. trigger 'cron' and 'cron_manual' are
        decided by the context (_cron set by the scheduler). Display mode:
        UserError before the run is created. An unexpected error is written
        as last step, the run is set to Aborted and the error is raised
        again. recover=False: the caller completes the runs left running
        with recorder.recover_runs() after it got the lock (D6, F8).
        recover_age: only runs started more than this timedelta before are
        completed (S08.1, CHECK_RECOVERY_AGE for Check Folders)."""
        cls.check_exchange()
        recorder = RunRecorder(direction, function, trigger, directory)
        try:
            if recover:
                recorder.recover_runs(min_age=recover_age)
            yield recorder
        except Exception as exception:
            recorder.abort(exception)
            raise
        else:
            if not recorder.finished:
                recorder.finish()


class RunCompany(LockedMixin, ModelSQL):
    __name__ = 'banking.run-company.company'
    __string__ = "Banking Run - Company"

    run = fields.Many2One(
        'banking.run', "Run", required=True, ondelete='CASCADE')
    company = fields.Many2One(
        'company.company', "Company", required=True, ondelete='RESTRICT')


class RunRecorder:
    "Writes a run and its steps (not a model; working paper S08 ch. 4.3)"

    def __init__(self, direction, function, trigger, directory=None):
        pool = Pool()
        Run = pool.get('banking.run')
        User = pool.get('res.user')
        transaction = Transaction()
        context = transaction.context
        cron = context.get('_cron')
        if trigger in {'cron', 'cron_manual'}:
            trigger = 'cron' if cron else 'cron_manual'
        self.direction = direction
        self.directory_id = int(directory) if directory is not None else None
        self.lines = []
        self.counters = dict.fromkeys(COUNTERS, 0)
        self.finished = False
        self.state = 'running'
        user_id = transaction.user
        with without_check_access():
            user_name = User(user_id).rec_name
            companies = []
            if directory is not None:
                Directory = pool.get('banking.folder')
                companies = [
                    c.id for c in Directory(self.directory_id).companies]
        label = dict(Run.fields_get(['trigger'])['trigger']['selection'])[
            trigger]
        parts = [label]
        if trigger == 'cron' and cron:
            parts.append(gettext(
                    'account_banking_folder.msg_run_cron', cron=cron))
        parts.append(gettext(
                'account_banking_folder.msg_run_user', user=user_name))
        self.trigger_text = ', '.join(parts)
        self.start = datetime.datetime.now()
        values = {
            'direction': direction,
            'function': function,
            'trigger': trigger,
            'trigger_text': self.trigger_text,
            'directory': self.directory_id,
            'companies': [('add', companies)],
            'user': user_id,
            'start': self.start,
            'state': 'running',
            }
        with transaction.new_transaction(), without_check_access():
            run, = Run.create([values])
            self.run_id = run.id
        self.step(gettext(
                'account_banking_folder.msg_run_started',
                trigger=self.trigger_text))

    def _write(self, values):
        pool = Pool()
        Run = pool.get('banking.run')
        with Transaction().new_transaction(), without_check_access():
            Run.write([Run(self.run_id)], values)

    def _line(self, text, level=INFO, secrets=()):
        """Add the line with the time and commit the run; the server log
        gets the line with the account numbers secrets masked (S17, F3)"""
        prefix = ''
        if level in _LEVEL_MESSAGES:
            prefix = '[%s] ' % gettext(
                'account_banking_folder.' + _LEVEL_MESSAGES[level])
        line = '%s %s%s' % (
            datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            prefix, text)
        self.lines.append(line)
        logger.log(
            _LOG_LEVELS[level], "banking run %s: %s", self.run_id,
            logmask.mask_values(text, secrets))
        values = {'history': '\n'.join(self.lines)}
        values.update(self.counters)
        self._write(values)

    def step(self, text, level=INFO, secrets=()):
        """One step (info, warning, error); committed at once and given to
        the logger; warnings and errors count in count_warning and
        count_error"""
        assert level in {INFO, WARNING, ERROR}, level
        if level == WARNING:
            self.counters['count_warning'] += 1
        elif level == ERROR:
            self.counters['count_error'] += 1
        self._line(text, level, secrets)

    def recovery(self, text):
        "A step of the restart (F8, N-11); counts in count_recovered"
        self.counters['count_recovered'] += 1
        self._line(text, RECOVERY)

    def count(self, total=0, done=0, warning=0, error=0):
        "Increase the counters; written with the next step"
        self.counters['count_total'] += total
        self.counters['count_done'] += done
        self.counters['count_warning'] += warning
        self.counters['count_error'] += error

    def recover_runs(self, min_age=None):
        """F8: set the older runs of the same directory and direction that
        are still running (server abort) to Aborted and note it here as
        recovery; call it while holding the lock of the run (D6).
        min_age (timedelta, S08.1): only runs started more than min_age
        before this run, for a function without lock"""
        pool = Pool()
        Run = pool.get('banking.run')
        if min_age:
            start_clause = ('start', '<', self.start - min_age)
        else:
            start_clause = ('start', '<=', self.start)
        with Transaction().new_transaction(), without_check_access():
            runs = Run.search([
                    ('id', '!=', self.run_id),
                    ('direction', '=', self.direction),
                    ('directory', '=', self.directory_id),
                    ('state', '=', 'running'),
                    start_clause,
                    ], order=[('start', 'ASC'), ('id', 'ASC')])
            stale = []
            text = gettext(
                'account_banking_folder.msg_run_stale', run=self.run_id)
            now = datetime.datetime.now()
            for run in runs:
                line = '%s [%s] %s' % (
                    now.strftime('%Y-%m-%d %H:%M:%S'),
                    gettext('account_banking_folder.msg_run_level_error'),
                    text)
                history = '\n'.join(filter(None, [run.history, line]))
                Run.write([run], {
                        'state': 'aborted',
                        'summary': text,
                        'history': history,
                        })
                stale.append((run.id, run.start))
        for run_id, start in stale:
            logger.warning(
                "banking run %s: run %s set to aborted", self.run_id, run_id)
            self.recovery(gettext(
                    'account_banking_folder.msg_run_recovered',
                    run=run_id, start=start.replace(microsecond=0)))
        return [r for r, _ in stale]

    def refuse(self, text):
        "The run is refused, e.g. another run holds the lock (D6)"
        if self.finished:
            return
        self._line(gettext(
                'account_banking_folder.msg_run_refused', reason=text),
            WARNING)
        self._finish('refused', text)

    def finish(self, summary=None):
        "End with the result; state Done or With Errors"
        if self.finished:
            return
        self._line(gettext(
                'account_banking_folder.msg_run_finished',
                summary=summary or '-'))
        self._finish(
            'error' if self.counters['count_error'] else 'done', summary)

    def abort(self, exception):
        "Unexpected error: last step with the error, state Aborted"
        if self.finished:
            return
        text = gettext(
            'account_banking_folder.msg_run_aborted',
            error='%s: %s' % (type(exception).__name__, exception))
        self._line(text, ERROR)
        self._finish('aborted', text)

    def _finish(self, state, summary):
        self.finished = True
        self.state = state
        self._write({
                'end': datetime.datetime.now(),
                'state': state,
                'summary': summary,
                })


class RunAcknowledgeStart(ModelView):
    __name__ = 'banking.run.acknowledge.start'
    __string__ = "Acknowledge Banking Runs"

    runs = fields.Many2Many(
        'banking.run', None, None, "Runs", readonly=True)
    note = fields.Text(
        "Note", required=True,
        help="Why the errors of the runs are settled.")


class RunAcknowledge(Wizard):
    """Acknowledge runs with errors with a note (S08.2): once, not undone;
    steps, state and result stay unchanged"""
    __name__ = 'banking.run.acknowledge'

    start = StateView(
        'banking.run.acknowledge.start',
        'account_banking_folder.run_acknowledge_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Acknowledge", 'acknowledge', 'tryton-ok', default=True,
                states={
                    'readonly': ~Eval('note'),
                    }),
            ])
    acknowledge = StateTransition()

    def default_start(self, fields):
        Run = Pool().get('banking.run')
        Run.check_acknowledge(self.records)
        return {
            'runs': [r.id for r in self.records],
            }

    def transition_acknowledge(self):
        Run = Pool().get('banking.run')
        note = (self.start.note or '').strip()
        if not note:
            raise UserError(gettext(
                    'account_banking_folder.msg_run_acknowledge_note'))
        runs = list(self.records)
        Run.check_acknowledge(runs)
        with without_check_access(), Transaction().set_context(**{
                    ACKNOWLEDGE_CONTEXT: True, '_log': True}):
            Run.write(Run.browse(runs), {
                    'acknowledged_at': datetime.datetime.now(),
                    'acknowledged_by': Transaction().user,
                    'acknowledge_note': note,
                    })
        logger.info(
            "banking runs %s acknowledged by user %s",
            ', '.join(str(r.id) for r in runs), Transaction().user)
        return 'end'
