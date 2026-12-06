=============================
Payment Files Scenario
=============================

Payment files (pain) for the banking software through the client (Proteus): prepare,
export, the file in OUT_PAIN holds exactly the bytes of the SEPA message,
the message is done, a second export is refused (working paper S06 4.4).
Temporary root, invented bank, invented IBANs with valid check digits.

Imports::

    >>> import datetime as dt
    >>> import os
    >>> import tempfile
    >>> from decimal import Decimal

    >>> from proteus import Model, Wizard
    >>> from trytond.modules.account.tests.tools import (
    ...     create_chart, create_fiscalyear, get_accounts)
    >>> from trytond.modules.account_banking_folder.tests import camt_data
    >>> from trytond.modules.account_banking_folder.tests.test_module import (
    ...     banking_settings)
    >>> from trytond.modules.company.tests.tools import create_company, get_company
    >>> from trytond.tests.tools import activate_modules

    >>> today = dt.date.today()

Activate modules::

    >>> config = activate_modules(
    ...     'account_banking_folder', create_company, create_chart, create_fiscalyear)

    >>> Action = Model.get('ir.action.wizard')
    >>> Bank = Model.get('bank')
    >>> BankAccount = Model.get('bank.account')
    >>> Directory = Model.get('banking.folder')
    >>> Message = Model.get('account.payment.sepa.message')
    >>> PainFile = Model.get('banking.payment.file')
    >>> Party = Model.get('party.party')
    >>> Payment = Model.get('account.payment')
    >>> PaymentJournal = Model.get('account.payment.journal')
    >>> Run = Model.get('banking.run')

    >>> company = get_company()
    >>> accounts = get_accounts()

Exchange on with a temporary root and its folders (Tryton never creates
folders)::

    >>> tmp = tempfile.TemporaryDirectory()
    >>> root = tmp.name
    >>> for folder in ['OUT_PAIN', 'pain_staging']:
    ...     os.makedirs(os.path.join(root, 'banking', folder))
    >>> out_pain = os.path.join(root, 'banking', 'OUT_PAIN')
    >>> settings = banking_settings(roots=root, exchange='True')
    >>> settings.__enter__()

Create supplier and bank accounts::

    >>> supplier = Party(name="Testlieferant")
    >>> supplier.save()
    >>> bank_party = Party(name="Testbank")
    >>> bank_party.save()
    >>> bank = Bank(party=bank_party, bic='TESTDEFFXXX')
    >>> bank.save()

    >>> company_account = BankAccount(bank=bank)
    >>> company_account.owners.append(company.party)
    >>> number = company_account.numbers.new(
    ...     type='iban', number=camt_data.iban(4711))
    >>> company_account.save()

    >>> supplier_account = BankAccount(bank=bank)
    >>> supplier_account.owners.append(supplier)
    >>> number = supplier_account.numbers.new(
    ...     type='iban', number=camt_data.iban(815))
    >>> supplier_account.save()

Create SEPA payment journal::

    >>> payment_journal = PaymentJournal(name="SEPA")
    >>> payment_journal.process_method = 'sepa'
    >>> payment_journal.sepa_bank_account_number = company_account.numbers[0]
    >>> payment_journal.sepa_payable_flavor = 'pain.001.001.03'
    >>> payment_journal.sepa_receivable_flavor = 'pain.008.001.02'
    >>> payment_journal.save()

Create exchange directory with the bank account of the journal::

    >>> directory = Directory(name="Main")
    >>> directory.camt_import = False
    >>> directory.pain_export = True
    >>> directory.pain_path = 'banking/OUT_PAIN'
    >>> directory.pain_staging_path = 'banking/pain_staging'
    >>> directory.pain_export_since = dt.datetime.now() - dt.timedelta(days=1)
    >>> directory.bank_accounts.append(BankAccount(company_account.id))
    >>> directory.save()
    >>> directory.exchange_enabled
    True

Process a supplier payment in the standard::

    >>> payment = Payment(party=supplier, kind='payable')
    >>> payment.journal = payment_journal
    >>> payment.amount = Decimal('500.00')
    >>> payment.date = today
    >>> payment.save()
    >>> payment.click('submit')
    >>> payment.click('approve')
    >>> process_payment = payment.click('process_wizard')
    >>> group, = process_payment.actions[0]
    >>> message, = group.sepa_messages
    >>> message.state
    'waiting'

Prepare Payment Files (OUT) from the menu::

    >>> prepare_action, = Action.find([
    ...         ('wiz_name', '=', 'banking.payment.file.collect'),
    ...         ('model', '=', None)])
    >>> prepare = Wizard(
    ...     'banking.payment.file.collect', action={'id': prepare_action.id})
    >>> prepare.form.directory = directory
    >>> prepare.execute('collect')
    >>> entry, = PainFile.find([])
    >>> entry.state
    'ready'
    >>> entry.family
    'pain.001'
    >>> entry.payment_count, entry.total_amount
    (1, Decimal('500.00'))

Export::

    >>> entry.click('submit')
    >>> entry.state
    'submitted'
    >>> entry.filename.startswith('CCT_')
    True
    >>> os.listdir(out_pain) == [entry.filename]
    True
    >>> os.listdir(os.path.join(root, 'banking', 'pain_staging'))
    []
    >>> message.reload()
    >>> message.state
    'done'
    >>> message.banking_filename == entry.filename
    True
    >>> with open(os.path.join(out_pain, entry.filename), 'rb') as file_:
    ...     file_.read() == message.message
    True

A second export is refused, by the button and by the action *Export* of
the list::

    >>> entry.click('submit')
    Traceback (most recent call last):
        ...
    AccessButtonError: ...
    >>> Wizard('banking.payment.file.submit', [entry])
    Traceback (most recent call last):
        ...
    UserError: ...
    >>> entry.reload()
    >>> entry.state
    'submitted'
    >>> os.listdir(out_pain) == [entry.filename]
    True

Every function wrote a run::

    >>> sorted(r.function for r in Run.find([('direction', '=', 'pain')]))
    ['pain_collect', 'pain_submit']
    >>> {r.state for r in Run.find([('direction', '=', 'pain')])}
    {'done'}

Restore the configuration::

    >>> _ = settings.__exit__(None, None, None)
    >>> tmp.cleanup()
