# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""S17: no complete IBAN in the server log. A filter at the logger of the
module masks IBAN-like strings (ISO 13616) in every line, in the message
and its arguments and in the text of an exception with its traceback
(F2, F6); account numbers without IBAN only where the module puts them
into a text of the log itself (F3, mask_values). The database, the client
and the files are not concerned (F4, F5). No Tryton imports."""
import logging
import re

#: the logger of the module; other loggers are not filtered (F7)
LOGGER = 'trytond.modules.account_banking_folder'
#: F2: country code, check digits, mask, last 4 characters
MASK = '****'
_ALNUM = 'A-Za-z0-9'
#: ISO 13616: 2 letters, 2 digits, 11-30 letters or digits; compact or in
#: groups of 4 separated by one space; not part of a longer word (an
#: underscore or other punctuation may join it, e.g. CCT_<IBAN>_...)
IBAN = re.compile(
    r'(?<![%(a)s])([A-Za-z]{2}[0-9]{2})'
    r'(?:([%(a)s]{11,30})|((?: [%(a)s]{4}){2,7}(?: [%(a)s]{1,3})?))'
    r'(?![%(a)s])' % {'a': _ALNUM})


def _iban(match):
    rest = (match.group(2) or match.group(3)).replace(' ', '')
    return match.group(1) + MASK + rest[-4:]


def mask(text):
    "The text with every IBAN-like string masked (F2)"
    if not text:
        return text
    return IBAN.sub(_iban, text)


def mask_account(number):
    "F3: an account number without IBAN form: the mask and the last 4"
    number = str(number)
    if len(number) <= 4:
        return MASK
    return MASK + number[-4:]


def mask_values(text, values):
    """F3: the text for the log with the account numbers values (set by the
    module into the text) masked, longest first; an IBAN is left to the
    filter (F2)"""
    for value in sorted({str(v) for v in values if v}, key=len,
            reverse=True):
        if IBAN.fullmatch(value):
            continue
        text = text.replace(value, mask_account(value))
    return text


class MaskFilter(logging.Filter):
    """Masks the finished message and the exception text of a record (F2,
    F6); the record keeps exc_info, the formatters use the masked
    exc_text"""
    #: marker to attach the filter only once, also when the module is
    #: loaded again (a new class object)
    banking_mask = True

    def filter(self, record):
        message = record.getMessage()
        masked = mask(message)
        if masked != message or record.args:
            record.msg = masked
            record.args = None
        if record.exc_info:
            if not record.exc_text:
                record.exc_text = _formatter.formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = mask(record.exc_text)
        if record.stack_info:
            record.stack_info = mask(record.stack_info)
        return True


_formatter = logging.Formatter()


def install(name=LOGGER):
    "Attach the filter once to the logger name; returns the logger"
    log = logging.getLogger(name)
    if not any(getattr(f, 'banking_mask', False) for f in log.filters):
        log.addFilter(MaskFilter())
    return log


def logger():
    "The logger of the module with the filter (S17)"
    return install(LOGGER)
