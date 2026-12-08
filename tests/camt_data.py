# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Invented camt test data (working paper S03 ch. 7): invented bank
(bank code 12345678 does not exist), invented IBANs with valid check
digits, invented statements. No real bank data."""
import datetime
import io
import uuid
import zipfile
from xml.sax.saxutils import escape

#: invented bank code
BANK_CODE = '12345678'

_ROOTS = {
    '052': ('BkToCstmrAcctRpt', 'Rpt'),
    '053': ('BkToCstmrStmt', 'Stmt'),
    '054': ('BkToCstmrDbtCdtNtfctn', 'Ntfctn'),
    }


def iban(account):
    "German IBAN of the invented bank with valid check digits"
    bban = BANK_CODE + '%010d' % account
    number = int(''.join(str(int(c, 36)) for c in bban + 'DE00'))
    return 'DE%02d%s' % (98 - number % 97, bban)


def new_iban():
    "A new invented IBAN (the records of earlier tests stay committed)"
    return iban(uuid.uuid4().int % 10**10)


def statement(account, stmt_id=None, sequence='1',
        to_date=datetime.date(2026, 11, 30), entries=2, currency='EUR',
        balance=True):
    "Values of one statement of camt_xml; balance False leaves out <Bal>"
    return {
        'balance': balance,
        'iban': account,
        'id': stmt_id or 'STMT-%s' % uuid.uuid4().hex[:10],
        'sequence': sequence,
        'to_date': to_date,
        'entries': entries,
        'currency': currency,
        }


def _entry(number, date):
    return (
        '<Ntry>'
        '<NtryRef>REF%(number)s</NtryRef>'
        '<Amt Ccy="EUR">%(amount)s</Amt>'
        '<CdtDbtInd>CRDT</CdtDbtInd>'
        '<Sts><Cd>BOOK</Cd></Sts>'
        '<BookgDt><Dt>%(date)s</Dt></BookgDt>'
        '<ValDt><Dt>%(date)s</Dt></ValDt>'
        '<BkTxCd/>'
        '<NtryDtls><TxDtls>'
        '<RmtInf><Ustrd>Testzahlung %(number)s</Ustrd></RmtInf>'
        '</TxDtls></NtryDtls>'
        '</Ntry>') % {
        'number': number,
        'amount': '%s.00' % (10 * number),
        'date': date.isoformat(),
        }


def camt_xml(statements, message_id=None, kind='053', version='08'):
    """camt.05x.001.vv document with the statements (bytes); an element
    whose value is None is left out"""
    message_id = message_id or 'MSG-%s' % uuid.uuid4().hex[:10]
    group, element = _ROOTS[kind]
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.%s.001.%s">'
        % (kind, version),
        '<%s>' % group,
        '<GrpHdr><MsgId>%s</MsgId>'
        '<CreDtTm>2026-12-01T06:00:00</CreDtTm></GrpHdr>' % escape(
            message_id),
        ]
    for values in statements:
        date = values['to_date'] or datetime.date(2026, 11, 30)
        parts.append('<%s>' % element)
        if values['id'] is not None:
            parts.append('<Id>%s</Id>' % escape(values['id']))
        if values['sequence'] is not None:
            parts.append(
                '<ElctrncSeqNb>%s</ElctrncSeqNb>' % values['sequence'])
        parts.append('<CreDtTm>%sT06:00:00</CreDtTm>' % date.isoformat())
        if values['to_date'] is not None:
            parts.append(
                '<FrToDt><FrDtTm>%(date)sT00:00:00</FrDtTm>'
                '<ToDtTm>%(date)sT23:59:59</ToDtTm></FrToDt>'
                % {'date': values['to_date'].isoformat()})
        parts.append(
            '<Acct><Id><IBAN>%s</IBAN></Id><Ccy>%s</Ccy></Acct>'
            % (values['iban'], values['currency']))
        end = 100 + sum(10 * n for n in range(1, values['entries'] + 1))
        if values.get('balance', True):
            parts.append(
                '<Bal><Tp><CdOrPrtry><Cd>OPBD</Cd></CdOrPrtry></Tp>'
                '<Amt Ccy="EUR">100.00</Amt><CdtDbtInd>CRDT</CdtDbtInd>'
                '<Dt><Dt>%(date)s</Dt></Dt></Bal>'
                '<Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp>'
                '<Amt Ccy="EUR">%(end)s.00</Amt><CdtDbtInd>CRDT</CdtDbtInd>'
                '<Dt><Dt>%(date)s</Dt></Dt></Bal>'
                % {'date': date.isoformat(), 'end': end})
        for number in range(1, values['entries'] + 1):
            parts.append(_entry(number, date))
        parts.append('</%s>' % element)
    parts.append('</%s></Document>' % group)
    return '\n'.join(parts).encode('utf-8')


def zip_file(members):
    "ZIP file with the members {name: bytes}"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()
