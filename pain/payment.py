# This file is part of the account_de_sfirm module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Extensions of the SEPA message and the payment group (working paper S05
ch. 4.5, D9 (5)-(7)). send() is not overridden: the module hands the message
over through its own function Submit and then sets it to Done through the
standard transition do()."""
from trytond.exceptions import UserError, UserWarning
from trytond.i18n import gettext
from trytond.model import ModelView, Workflow, fields
from trytond.pool import Pool, PoolMeta
from trytond.tools import timezone as tz
from trytond.transaction import Transaction, without_check_access

from ..core import config
from .pain_file import SUBMIT_CONTEXT, responsible_directory

#: open entries a Done by hand sets to Error (D9 (7))
OPEN_STATES = ['new', 'ready']


def status_text(entry):
    "S05 4.5: SFirm status of a payment file for message and group"
    if entry is None:
        return None
    pool = Pool()
    Lang = pool.get('ir.lang')
    if entry.exported_at and entry.filename:
        company = entry.company
        zone = (tz.get_tzinfo(company.timezone) if company.timezone
            else tz.SERVER)
        date = entry.exported_at.replace(tzinfo=tz.UTC).astimezone(zone)
        return gettext(
            'account_de_sfirm.msg_pain_status_submitted',
            state=entry.state_string, filename=entry.filename,
            date=Lang.get().strftime(date.replace(tzinfo=None),
                '%x %H:%M'))
    return gettext(
        'account_de_sfirm.msg_pain_status', state=entry.state_string)


class Message(metaclass=PoolMeta):
    __name__ = 'account.payment.sepa.message'

    sfirm_file = fields.Many2One(
        'sfirm.pain.file', "SFirm Payment File", readonly=True,
        ondelete='RESTRICT')
    sfirm_filename = fields.Char(
        "SFirm File Name", readonly=True,
        help="Name of the file handed over to SFirm.")
    sfirm_exported_at = fields.DateTime("Submitted to SFirm at", readonly=True)
    sfirm_sha256 = fields.Char(
        "SFirm SHA-256", readonly=True,
        help="Checksum of the file handed over to SFirm.")
    sfirm_status = fields.Function(
        fields.Char("SFirm Status"), 'get_sfirm_status')

    @classmethod
    def copy(cls, messages, default=None):
        default = default.copy() if default is not None else {}
        for name in ['sfirm_file', 'sfirm_filename', 'sfirm_exported_at',
                'sfirm_sha256']:
            default.setdefault(name, None)
        return super().copy(messages, default=default)

    @classmethod
    def get_sfirm_status(cls, messages, name):
        "F12: for everybody who sees the message"
        PainFile = Pool().get('sfirm.pain.file')
        result = {m.id: None for m in messages}
        with without_check_access():
            for entry in PainFile.search(
                    [('message', 'in', list(result))]):
                result[entry.message.id] = status_text(entry)
        return result

    @classmethod
    @ModelView.button
    @Workflow.transition('done')
    def do(cls, messages):
        if not Transaction().context.get(SUBMIT_CONTEXT):
            cls._sfirm_done_by_hand(messages)
        super().do(messages)

    @classmethod
    def _sfirm_done_by_hand(cls, messages):
        """D9 (7): a user sets a waiting outgoing message to Done that an
        exchange directory with pain_export is responsible for and that is
        not submitted: warning that can be skipped; afterwards its open
        entry becomes Error. Nothing in display mode (D10)."""
        pool = Pool()
        Warning = pool.get('res.user.warning')
        PainFile = pool.get('sfirm.pain.file')
        try:
            config.check_access()
        except UserError:
            return
        concerned = []
        with without_check_access():
            for message in messages:
                if (message.type == 'out'
                        and message.state == 'waiting'
                        and not message.sfirm_filename
                        and responsible_directory(message) is not None):
                    concerned.append(message)
        if not concerned:
            return
        key = Warning.format('sfirm_pain_done_by_hand', concerned)
        if Warning.check(key):
            raise UserWarning(key, gettext(
                    'account_de_sfirm.msg_pain_done_warning',
                    messages=', '.join(m.rec_name for m in concerned)))
        with without_check_access():
            entries = PainFile.search([
                    ('message', 'in', [m.id for m in concerned]),
                    ('state', 'in', OPEN_STATES),
                    ])
            if entries:
                with Transaction().set_context(_log=True):
                    PainFile.write(entries, {
                            'state': 'error',
                            'message_text': gettext(
                                'account_de_sfirm.msg_pain_done_by_hand'),
                            })


class Group(metaclass=PoolMeta):
    __name__ = 'account.payment.group'

    sfirm_status = fields.Function(
        fields.Char("SFirm Status"), 'get_sfirm_status')

    @classmethod
    def get_sfirm_status(cls, groups, name):
        "F12: the entry of the latest message of the group"
        PainFile = Pool().get('sfirm.pain.file')
        result = {g.id: None for g in groups}
        with without_check_access():
            for entry in PainFile.search(
                    [('group', 'in', list(result))],
                    order=[('id', 'ASC')]):
                result[entry.group.id] = status_text(entry)
        return result
