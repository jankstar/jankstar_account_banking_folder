# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Reading of an outgoing SEPA message (working paper S05 ch. 4.2 Check
P2-P4): well-formed, root Document, family from the namespace and the
identifications for the duplicate check. Format neutral (D12): only the
family pain.001 / pain.008, any version; no schema, no rule set; the
elements are found by their name without the namespace. Only reads, never
changes the bytes. No Tryton imports."""
import io
import re

from lxml import etree

#: D12: family from the namespace, the version is not checked
NAMESPACE = re.compile(
    r'^urn:iso:std:iso:20022:tech:xsd:(pain\.00[18])\.[0-9A-Za-z.]+$')
#: family -> kind of the payment group and prefix of the file name (4.3)
KINDS = {
    'pain.001': 'payable',
    'pain.008': 'receivable',
    }
PREFIXES = {
    'pain.001': 'CCT',
    'pain.008': 'CDD',
    }

MALFORMED = 'malformed'
NO_DOCUMENT = 'no_document'
UNKNOWN_FAMILY = 'unknown_family'


class DocumentError(ValueError):
    def __init__(self, code, detail=''):
        super().__init__(code, detail)
        self.code = code
        self.detail = detail


def _parser():
    return etree.XMLParser(
        resolve_entities=False, no_network=True, huge_tree=False)


def analyse(data):
    """dict with namespace, family, message_id, payment_info_ids,
    end_to_end_ids (in the order of the file, without repetition);
    DocumentError when the data is not well-formed, has no root Document
    or no namespace of the families pain.001 / pain.008"""
    try:
        tree = etree.parse(io.BytesIO(data or b''), _parser())
    except etree.XMLSyntaxError as exception:
        raise DocumentError(MALFORMED, str(exception))
    root = tree.getroot()
    tag = etree.QName(root)
    if tag.localname != 'Document':
        raise DocumentError(NO_DOCUMENT, tag.localname)
    match = NAMESPACE.match(tag.namespace or '')
    if not match:
        raise DocumentError(UNKNOWN_FAMILY, tag.namespace or '-')
    message_id = None
    payment_info_ids, end_to_end_ids = [], []
    for element in root.iter(etree.Element):
        name = etree.QName(element).localname
        text = (element.text or '').strip()
        if not text:
            continue
        if name == 'MsgId' and message_id is None:
            parent = element.getparent()
            if (parent is not None
                    and etree.QName(parent).localname == 'GrpHdr'):
                message_id = text
        elif name == 'PmtInfId' and text not in payment_info_ids:
            payment_info_ids.append(text)
        elif name == 'EndToEndId' and text not in end_to_end_ids:
            end_to_end_ids.append(text)
    return {
        'namespace': tag.namespace,
        'family': match.group(1),
        'message_id': message_id,
        'payment_info_ids': payment_info_ids,
        'end_to_end_ids': end_to_end_ids,
        }
