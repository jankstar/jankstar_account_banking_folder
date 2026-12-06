# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Mutual exclusion of the runs (D6 (1)): advisory lock per exchange
directory and direction in a lock transaction of its own over the whole
run, not blocking (pattern trytond/ir/cron.py). Shared by camt (S03) and
pain (S05)."""
import contextlib
import hashlib

from sql import Select

from trytond.transaction import Transaction


def lock_key(directory_id, direction):
    """Key of the advisory lock of a directory and a direction; same
    computation as str2bigint of trytond/ir/cron.py"""
    text = 'banking.folder,%s,%s' % (int(directory_id), direction)
    return int(hashlib.sha256(text.encode('utf-8')).hexdigest(), 16) % 10**8


@contextlib.contextmanager
def directory_lock(directory_id, direction):
    """Yield True when the lock of the directory and the direction is
    taken, False when another run holds it. The lock belongs to a
    transaction of its own that stays open until the end of the block and
    is released with it, also when the connection is lost (N-11 (4)).
    Without advisory locks (SQLite) the lock is always taken."""
    transaction = Transaction()
    database = transaction.database
    if not database.has_select_for():
        yield True
        return
    with transaction.new_transaction() as lock_transaction:
        cursor = lock_transaction.connection.cursor()
        cursor.execute(*Select([
                    database.lock_id(lock_key(directory_id, direction))]))
        locked, = cursor.fetchone()
        # the work goes on in the transaction of the caller; the lock
        # transaction stays open in the background until the end
        with lock_transaction.set_current_transaction(transaction):
            yield bool(locked)
