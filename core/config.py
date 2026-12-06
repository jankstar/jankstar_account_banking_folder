# This file is part of the account_banking_folder module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
"""Server configuration, section [account_banking_folder] of trytond.conf
(working paper S02 ch. 4.0, D5); read at run time"""
import re

from trytond import config
from trytond.exceptions import UserError
from trytond.i18n import gettext

from . import paths

SECTION = 'account_banking_folder'
_SEPARATOR = re.compile(r'[\n,]')


def _value(name):
    value = config.get(SECTION, name, default=None)
    if isinstance(value, str):
        value = value.strip()
    return value or None


def roots():
    "Entries of the option roots (one per line or separated by commas)"
    value = _value('roots')
    if value is None:
        return []
    return [r.strip() for r in _SEPARATOR.split(value) if r.strip()]


def root():
    """The root of the exchange directories; UserError when it is missing,
    not absolute or when more than one is given (S02: exactly one)"""
    entries = roots()
    if not entries:
        raise UserError(
            gettext('account_banking_folder.msg_config_root_missing'))
    if len(entries) > 1:
        raise UserError(gettext(
                'account_banking_folder.msg_config_root_multiple',
                count=len(entries)))
    entry, = entries
    if not paths.is_absolute_root(entry):
        raise UserError(gettext(
                'account_banking_folder.msg_config_root_relative', root=entry))
    return entry


def exchange_enabled():
    "Value of the option exchange; missing means off (default False)"
    value = _value('exchange')
    if value is None:
        return False
    states = {
        '1': True, 'yes': True, 'true': True, 'on': True,
        '0': False, 'no': False, 'false': False, 'off': False,
        }
    try:
        return states[value.lower()]
    except KeyError:
        raise UserError(gettext(
                'account_banking_folder.msg_config_exchange_invalid',
                value=value))


def check_access():
    """F-CONF-08 before every file access: root configured and absolute,
    exchange on; returns the root"""
    result = root()
    if not exchange_enabled():
        raise UserError(gettext(
                'account_banking_folder.msg_config_exchange_disabled'))
    return result


def xsd_dir():
    """S11 (F2): option xsd_dir, the folder of the XSD files for the
    optional schema check; None when it is empty (no check). It is read
    only and has nothing to do with the root and the exchange directories."""
    return _value('xsd_dir')
