# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Cron jobs of the module (working paper S03.1, S05.1): the
methods in the selection of ir.cron, subscription to notifications, one
call per tick also for a job with companies (D4)."""
import json
from itertools import groupby

from trytond.i18n import gettext
from trytond.model import ModelView, dualmethod
from trytond.pool import Pool, PoolMeta
from trytond.transaction import Transaction

from ..core.process import Feedback

#: S03.1 (F9): cron of the statement files
CAMT_METHOD = 'banking.statement.file|cron_process_camt'
#: S05.1: cron of the payment files
PAIN_METHOD = 'banking.payment.file|cron_process_pain'
#: methods called once per tick with the companies of the job as filter of
#: the exchange directories, instead of once per company (D4)
ONCE_METHODS = {CAMT_METHOD, PAIN_METHOD}


class Cron(metaclass=PoolMeta):
    __name__ = 'ir.cron'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.method.selection.extend([
                (CAMT_METHOD,
                    "Process Statements from the Banking Software (camt)"),
                (PAIN_METHOD,
                    "Process Payments for the Banking Software (pain)"),
                ])
        cls._notifications.add(CAMT_METHOD)
        cls._notifications.add(PAIN_METHOD)
        # the companies of the job as filter (D4)
        cls.methods_company_needed.update(ONCE_METHODS)

    @dualmethod
    @ModelView.button
    def run_once(cls, crons):
        """The module's methods run once per tick: an exchange directory may
        belong to several companies (D4), so a call per company (standard of
        company/ir.py) would process it several times. The companies of the
        job only select the exchange directories."""
        pool = Pool()
        for cron in crons:
            if cron.method in ONCE_METHODS:
                model, method = cron.method.split('|')
                companies = [c.id for c in getattr(cron, 'companies', [])]
                getattr(pool.get(model), method)(companies=companies or None)
            else:
                super().run_once([cron])

    @classmethod
    def notify_records(
            cls, icon, model, ids, message_id, user_domain=None, parts=None,
            **variables):
        """Notify the subscribers of the current cron task like
        ir.cron.notify, with a link to the records (F-CAMT-18): only in a
        run of the scheduler (context _cron), label and text in the
        language of each user; parts (S05.3): (ir.message id, count) joined
        into the variable parts in the language of each user"""
        pool = Pool()
        User = pool.get('res.user')
        Notification = pool.get('res.notification')
        transaction = Transaction()
        method = transaction.context.get('_cron')
        if not method:
            return []
        domain = [
            ('notifications', 'in', method),
            ]
        if user_domain is not None:
            domain.append(user_domain)
        users = sorted(
            User.search(domain),
            key=lambda u: (u.language.code if u.language else '', u.id))
        notifications = []
        for language, users in groupby(
                users, key=lambda u: u.language.code if u.language else None):
            with transaction.set_context(language=language):
                label = dict(cls.notifications()).get(method, method)
                if parts is not None:
                    variables['parts'] = Feedback.parts_text(parts)
                description = gettext(message_id, **variables)
            for user in users:
                notifications.append(Notification(
                        user=user,
                        label=label,
                        description=description,
                        icon=icon,
                        model=model if ids else None,
                        records=json.dumps(list(ids)) if ids else None,
                        ))
        Notification.save(notifications)
        return notifications
