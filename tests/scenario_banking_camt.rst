==============================
Statement Files Scenario
==============================

Statement files (camt) from the banking software through the client (Proteus): fetch,
import, archive folder, second delivery as duplicate (working paper S06
4.4). Temporary root, invented bank, invented IBAN with valid check digits,
invented camt.053.001.08.

Imports::

    >>> import os
    >>> import tempfile
    >>> from functools import partial

    >>> from proteus import Model, Wizard
    >>> from trytond.modules.account.tests.tools import create_chart, get_accounts
    >>> from trytond.modules.account_banking_folder.core import files
    >>> from trytond.modules.account_banking_folder.tests import camt_data
    >>> from trytond.modules.account_banking_folder.tests.test_module import (
    ...     banking_settings)
    >>> from trytond.modules.company.tests.tools import create_company, get_company
    >>> from trytond.tests.tools import activate_modules, assertEqual

Activate modules::

    >>> config = activate_modules(
    ...     'account_banking_folder',
    ...     partial(create_company, currency='EUR'), create_chart)

    >>> AccountJournal = Model.get('account.journal')
    >>> Action = Model.get('ir.action.wizard')
    >>> Bank = Model.get('bank')
    >>> BankAccount = Model.get('bank.account')
    >>> CamtFile = Model.get('banking.statement.file')
    >>> Directory = Model.get('banking.folder')
    >>> Party = Model.get('party.party')
    >>> Run = Model.get('banking.run')
    >>> StatementJournal = Model.get('account.statement.journal')

    >>> company = get_company()
    >>> accounts = get_accounts()

Exchange on with a temporary root and its folders (Tryton never creates
folders)::

    >>> tmp = tempfile.TemporaryDirectory()
    >>> root = tmp.name
    >>> for folder in ['IN_CAMT', 'camt_archive', 'camt_error']:
    ...     os.makedirs(os.path.join(root, 'banking', folder))
    >>> settings = banking_settings(roots=root, exchange='True')
    >>> settings.__enter__()
    >>> measure_interval, files.MEASURE_INTERVAL = files.MEASURE_INTERVAL, 0

Create bank account and statement journal::

    >>> bank_party = Party(name="Testbank")
    >>> bank_party.save()
    >>> bank = Bank(party=bank_party, bic='TESTDEFFXXX')
    >>> bank.save()
    >>> iban = camt_data.iban(4711)
    >>> bank_account = BankAccount(bank=bank)
    >>> bank_account.owners.append(Party(company.party.id))
    >>> bank_account.currency = company.currency
    >>> number = bank_account.numbers.new(type='iban', number=iban)
    >>> bank_account.save()

    >>> account_journal, = AccountJournal.find([('code', '=', 'STA')], limit=1)
    >>> journal = StatementJournal(
    ...     name="Bank", journal=account_journal, account=accounts['cash'],
    ...     bank_account=bank_account)
    >>> journal.save()

Create exchange directory::

    >>> directory = Directory(name="Main")
    >>> assertEqual(directory.companies, [company])
    >>> directory.camt_path = 'banking/IN_CAMT'
    >>> directory.camt_archive_path = 'banking/camt_archive'
    >>> directory.camt_error_path = 'banking/camt_error'
    >>> directory.camt_min_age = 0
    >>> directory.pain_export = False
    >>> directory.save()
    >>> directory.exchange_enabled
    True

The banking software delivers a statement file::

    >>> data = camt_data.camt_xml([camt_data.statement(iban, stmt_id='STMT-1')])
    >>> in_camt = os.path.join(root, 'banking', 'IN_CAMT')
    >>> with open(os.path.join(in_camt, 'statement.xml'), 'wb') as file_:
    ...     _ = file_.write(data)

Fetch Statement Files (IN) from the menu::

    >>> fetch_action, = Action.find([
    ...         ('wiz_name', '=', 'banking.statement.file.collect'),
    ...         ('model', '=', None)])
    >>> fetch = Wizard('banking.statement.file.collect', action={'id': fetch_action.id})
    >>> fetch.form.directory = directory
    >>> fetch.execute('collect')
    >>> entry, = CamtFile.find([])
    >>> entry.filename
    'statement.xml'
    >>> entry.state
    'ready'
    >>> entry.statement_count, entry.entry_count
    (1, 2)

Import::

    >>> entry.click('import_')
    >>> entry.state
    'imported'
    >>> statement, = entry.statements
    >>> statement.state
    'draft'
    >>> assertEqual(statement.journal, journal)
    >>> statement.camt_account_number == iban
    True
    >>> statement.number_of_lines
    2
    >>> len(statement.origins)
    2
    >>> os.listdir(in_camt)
    []
    >>> os.listdir(os.path.join(root, 'banking', 'camt_archive'))
    ['statement.xml']
    >>> with open(os.path.join(root, entry.target_path), 'rb') as file_:
    ...     file_.read() == data
    True

A second delivery of the same file is a duplicate and is not imported::

    >>> with open(os.path.join(in_camt, 'again.xml'), 'wb') as file_:
    ...     _ = file_.write(data)
    >>> fetch = Wizard('banking.statement.file.collect', action={'id': fetch_action.id})
    >>> fetch.form.directory = directory
    >>> fetch.execute('collect')
    >>> duplicate, = CamtFile.find([('filename', '=', 'again.xml')])
    >>> duplicate.state
    'duplicate'
    >>> len(duplicate.statements)
    0

Every function wrote a run::

    >>> sorted(r.function for r in Run.find([('direction', '=', 'camt')]))
    ['camt_collect', 'camt_collect', 'camt_import']
    >>> {r.state for r in Run.find([('direction', '=', 'camt')])}
    {'done'}

Restore the configuration::

    >>> files.MEASURE_INTERVAL = measure_interval
    >>> _ = settings.__exit__(None, None, None)
    >>> tmp.cleanup()
