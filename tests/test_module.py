# This file is part of the account_de_sfirm module for Tryton.
# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.

from trytond.modules.company.tests import CompanyTestMixin
from trytond.tests.test_tryton import ModuleTestCase


class AccountDeSfirmTestCase(CompanyTestMixin, ModuleTestCase):
    "Test Account DE SFirm module"
    module = 'account_de_sfirm'
    extras = ['account_statement_rule']


del ModuleTestCase
