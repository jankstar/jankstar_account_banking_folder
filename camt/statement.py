# This file is part of the account_de_sfirm module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Extension of account.statement (working paper S03 ch. 4.5): the camt
features of the duplicate check and the link to the statement file. Filled
only by the import of the module; the upload import of the standard stays
unchanged (F3)."""
from sql import Null

from trytond.model import Index, fields
from trytond.pool import PoolMeta


class Statement(metaclass=PoolMeta):
    __name__ = 'account.statement'

    camt_message_id = fields.Char(
        "camt Message ID", readonly=True, help="GrpHdr/MsgId of the file.")
    camt_sequence_number = fields.Char(
        "Electronic Sequence Number", readonly=True,
        help="Stmt/ElctrncSeqNb of the statement.")
    camt_account_number = fields.Char(
        "camt Account Number", readonly=True,
        help="Stmt/Acct/Id/IBAN without spaces, upper case.")
    camt_to_date = fields.Date(
        "camt To Date", readonly=True, help="Stmt/FrToDt/ToDtTm (date).")
    sfirm_file = fields.Many2One(
        'sfirm.camt.file', "SFirm Statement File", readonly=True,
        ondelete='RESTRICT')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        table = cls.__table__()
        cls._sql_indexes.update({
                # duplicate check level 2 (D8 (5))
                Index(
                    table,
                    (table.camt_account_number, Index.Equality()),
                    (table.company, Index.Equality()),
                    where=table.camt_account_number != Null),
                Index(
                    table,
                    (table.sfirm_file, Index.Range()),
                    where=table.sfirm_file != Null),
                })

    @classmethod
    def copy(cls, statements, default=None):
        default = default.copy() if default is not None else {}
        for name in [
                'camt_message_id', 'camt_sequence_number',
                'camt_account_number', 'camt_to_date', 'sfirm_file']:
            default.setdefault(name, None)
        return super().copy(statements, default=default)
