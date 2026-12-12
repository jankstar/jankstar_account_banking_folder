# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Run Banking Exchange (working paper S05 F8, S05.1): by hand exactly what
the two cron jobs do, one run per exchange directory and direction under
its own lock; each direction only for the users allowed to operate it."""
from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.model import ModelView, fields
from trytond.pool import Pool
from trytond.transaction import Transaction
from trytond.wizard import Button, StateTransition, StateView, Wizard

#: groups that operate a direction (rights of S03.2 and S05 F12)
DIRECTION_GROUPS = {
    'camt': [
        ('account', 'group_account_admin'),
        ('account_statement', 'group_statement'),
        ],
    'pain': [
        ('account', 'group_account_admin'),
        ('account_payment', 'group_payment'),
        ],
    }
#: model of the entries per direction
DIRECTION_MODELS = {
    'camt': 'banking.statement.file',
    'pain': 'banking.payment.file',
    }


def allowed_directions():
    """Directions the user may operate; all for the root user and for an
    administrator (S10). S15: the client runs the states of a wizard
    without access check, so the rights are checked always"""
    pool = Pool()
    ModelData = pool.get('ir.model.data')
    User = pool.get('res.user')
    transaction = Transaction()
    if not transaction.user or User.is_administrator():
        return list(DIRECTION_GROUPS)
    groups = set(User.get_groups())
    return [
        direction for direction, refs in DIRECTION_GROUPS.items()
        if any(ModelData.get_id(*ref) in groups for ref in refs)]


def user_companies():
    """Companies of the user as filter of the exchange directories (D4);
    None (all) only for the root user"""
    pool = Pool()
    User = pool.get('res.user')
    transaction = Transaction()
    if not transaction.user:
        return None
    user = User(transaction.user)
    return [c.id for c in user.companies]


class ExchangeRunStart(ModelView):
    __name__ = 'banking.exchange.run.start'
    __string__ = "Run Banking Exchange"

    directions = fields.Text("Directions", readonly=True)


class ExchangeRun(Wizard):
    """F8: statement files like the cron (import only with Import
    Automatically) and payment files like the cron (export only with Export
    Automatically), for the exchange directories of the user's companies"""
    __name__ = 'banking.exchange.run'

    start = StateView(
        'banking.exchange.run.start',
        'account_banking_folder.exchange_run_start_view_form', [
            Button("Cancel", 'end', 'tryton-cancel'),
            Button("Run", 'run', 'tryton-ok', default=True),
            ])
    run = StateTransition()

    @staticmethod
    def _directions():
        "Directions of the user; message when there is none"
        directions = allowed_directions()
        if not directions:
            raise UserError(
                gettext('account_banking_folder.msg_exchange_rights'))
        return directions

    def default_start(self, fields):
        pool = Pool()
        Run = pool.get('banking.run')
        Run.check_exchange()
        directions = self._directions()
        return {
            'directions': '\n'.join(
                gettext('account_banking_folder.msg_exchange_' + d)
                for d in directions),
            }

    def transition_run(self):
        self.run_exchange(self._directions(), user_companies())
        return 'end'

    @classmethod
    def run_exchange(cls, directions, companies=None, trigger='list'):
        """Per direction the processing of the cron for the directories
        (filtered by companies); returns {direction: feedbacks}"""
        pool = Pool()
        Run = pool.get('banking.run')
        Run.check_exchange()
        result = {}
        for direction in directions:
            Model = pool.get(DIRECTION_MODELS[direction])
            result[direction] = Model.process_directories(
                Model.cron_directories(companies), trigger=trigger)
        return result
