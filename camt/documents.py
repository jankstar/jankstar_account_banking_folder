# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Documents of a camt file (working paper S03 ch. 4.2 Check, Assign):
well-formed, format from the namespace, and the elements the
duplicate check and the assignment need. The statements themselves are
parsed only by the standard wizard account.statement.import; the paths
below are those of account_statement_sepa (parse_camt, camt_statement,
camt_account_number). A ZIP file is not opened (S11 F8, D18). No Tryton
imports."""
import datetime
import re

from lxml import etree

#: F-CAMT-06: namespace of the Document element
NAMESPACE = re.compile(
    r'^urn:iso:std:iso:20022:tech:xsd:camt\.(05[234])\.001\.\d+$')
FORMATS = {
    '052': 'camt_052_001',
    '053': 'camt_053_001',
    '054': 'camt_054_001',
    }
#: as account_statement_sepa parse_camt
STATEMENTS = ('./ns:BkToCstmrStmt/ns:Stmt | '
    './ns:BkToCstmrAcctRpt/ns:Rpt | '
    './ns:BkToCstmrDbtCdtNtfctn/ns:Ntfctn')

MALFORMED = 'malformed'
UNKNOWN_FORMAT = 'unknown_format'


class DocumentError(ValueError):
    def __init__(self, code, name, detail=''):
        super().__init__(code, name, detail)
        self.code = code
        self.name = name
        self.detail = detail


def _parser():
    return etree.XMLParser(
        resolve_entities=False, no_network=True, huge_tree=False)


def is_zip(data):
    """S11 (F8): a ZIP file (it begins with the bytes "PK"); it is not
    opened"""
    return bool(data) and data[:2] == b'PK'


def _text(element, path):
    value = element.findtext(path)
    return value.strip() if value else None


def _date(value):
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(value[:10])
    except ValueError:
        return None


def compact(number):
    "IBAN without spaces, upper case (4.5)"
    return ''.join(number.split()).upper() if number else None


def analyse(name, data):
    """Format, MsgId and the statements of one document; DocumentError
    when it is not well-formed or the namespace is unknown"""
    try:
        root = etree.fromstring(data, parser=_parser())
    except etree.XMLSyntaxError as exception:
        raise DocumentError(MALFORMED, name, str(exception))
    match = NAMESPACE.match(etree.QName(root).namespace or '')
    if etree.QName(root).localname != 'Document' or not match:
        raise DocumentError(
            UNKNOWN_FORMAT, name, etree.QName(root).namespace or '')
    namespaces = {'ns': etree.QName(root).namespace}
    message_id = None
    for header in root.xpath('./*/ns:GrpHdr', namespaces=namespaces):
        message_id = _text(header, './{*}MsgId')
        break
    statements = []
    for element in root.xpath(STATEMENTS, namespaces=namespaces):
        number = (_text(element, './{*}Acct/{*}Id/{*}IBAN')
            or _text(element, './{*}Acct/{*}Id/{*}Othr/{*}Id'))
        statements.append({
                'id': _text(element, './{*}Id'),
                'account_number': compact(number),
                'currency': _text(element, './{*}Acct/{*}Ccy'),
                'sequence': _text(element, './{*}ElctrncSeqNb'),
                'to_date': _date(
                    _text(element, './{*}FrToDt/{*}ToDtTm')),
                'entries': len(element.findall('./{*}Ntry')),
                })
    return {
        'name': name,
        'format': FORMATS[match.group(1)],
        'message_id': message_id,
        'statements': statements,
        }


def analyse_file(data, filename):
    "analyse() of the file as the only document (S11 F8: no ZIP)"
    return [analyse(filename, data)]
