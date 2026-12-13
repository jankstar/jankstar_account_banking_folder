######################
Account Banking Folder
######################

The *Account Banking Folder* module connects Tryton to a banking software
through shared folders.

The banking software is the only participant with a bank connection and
EBICS keys; Tryton reads and writes files only:

* bank statements (camt.053, optionally camt.052 and camt.054) exported
  by the banking software are read from the folder ``IN_CAMT``;
* SEPA messages (pain.001 credit transfers, pain.008 direct debits)
  created by Tryton are written to the folder ``OUT_PAIN``, where the
  banking software picks them up.

The module only transports files: it never creates or changes camt or pain
files. Bank statements are parsed by ``account_statement_sepa``, payment
files are created by ``account_payment_sepa`` in the flavor chosen on the
payment journal, and matching against open items is done by
``account_statement_rule`` (optional). The module is format neutral: it
checks only the message family pain.001 / pain.008 and camt.052 / camt.053
/ camt.054, any version. The banking software and the bank must accept the
chosen version (Tryton 8.2 adds pain.001.001.09 and pain.008.001.08).
Optionally the administrator provides XSD files (ISO 20022 or the DK
schemas ``*_GBIC_*``) in a folder (option ``xsd_dir``); camt and pain files
are then checked against them, only reading: a deviation is a warning and
holds the automatic processing until the user decides.
ZIP files are not processed: unpack them and put the XML files one by one.

This module was developed with the support of Claude Code; the
requirements, the specification, the review of the code and the acceptance
tests were done by the developers.

Documentation
*************

The documentation describes the module for its roles: administration,
statements, payments, notifications, troubleshooting and the server
options.

* English: `doc/en <https://github.com/jankstar/jankstar_account_banking_folder/blob/main/doc/en/index.rst>`_,
  `PDF <https://github.com/jankstar/jankstar_account_banking_folder/blob/main/doc/jankstar_account_banking_folder_en.pdf>`__
* German: `doc/de <https://github.com/jankstar/jankstar_account_banking_folder/blob/main/doc/de/index.rst>`_,
  `PDF <https://github.com/jankstar/jankstar_account_banking_folder/blob/main/doc/jankstar_account_banking_folder_de.pdf>`__

Status
******

Beta: all functions are implemented and tested automatically and by hand
with test data; the acceptance test with a real banking software and a
real share is still open. Feedback is welcome.

Available:

* Exchange folders (*Financial › Configuration › Banking › Exchange
  Folders*) for one or more companies, optionally limited to bank
  accounts, with folders relative to the root configured in
  ``trytond.conf`` (see ``doc/en/configuration.rst``), separate folders for
  the banking software and Tryton, the button *Check Folders* (checks
  only, creates and writes nothing), history, and archiving instead of
  deleting.
* Run log (*Financial › Banking › Banking Runs*): one run per function
  call, exchange folder and direction, with all steps, committed on its own
  and never deleted; *Check Folders* records a run per exchange folder and
  shows the result in a dialog. Display mode when the file exchange is off.
* Statement files (*Financial › Banking › Statement Files (IN)*):
  every camt file of ``IN_CAMT`` as an entry with a state; *Fetch Statement
  Files (IN)* (menu entry) collects, checks and assigns new files;
  functions of the list to check, assign, import (standard wizard), archive,
  discard and reprocess, by hand for one or several entries; duplicate check by
  checksum and by statement features; one run per exchange folder under
  a lock; verified move into the archive or error folder.
* Cron *Process Statements from the Banking Software (camt)* (installed
  inactive, every 15 minutes): fetches the statement files of all exchange
  folders, imports them when the exchange folder imports automatically,
  archives imported entries after the grace period; notifies its subscribers
  only on new files, imported files (check and post the statements), entries to
  import by hand, duplicates and errors.

* Payment files (*Financial › Banking › Payment Files (OUT)*): every
  waiting outgoing SEPA message of a payment group as an entry with a
  state; *Prepare Payment Files (OUT)* (menu entry) collects and checks
  them (family pain.001 / pain.008 fitting the payment group, duplicates by
  message, payment group, checksum, MsgId, PmtInfId and EndToEndId);
  *Export* writes
  exactly the bytes of the message into the staging folder, sets the
  message to done and renames the file into ``OUT_PAIN`` after the commit,
  never twice and never overwriting; pickup checked or confirmed by hand;
  banking status at the SEPA message and the payment group; a warning when a
  message is set to done by hand without export.

* Cron *Process Payments for the Banking Software (pain)* (installed
  inactive, every 15 minutes): prepares and checks the payment files,
  exports them only when the exchange folder exports automatically, checks the
  pickup and archives picked up entries after the grace period.
* Menu entry *Run Banking Exchange*: by hand what both cron jobs do, each
  direction only for the users allowed to operate it.
* Notifications of the cron jobs under the titles *Statement Files
  (IN)* and *Payment Files (OUT)*, runs in the language of the
  company's party (see ``doc/en/configuration.rst``).
* Optional XSD check (option ``xsd_dir``): mark *XSD* at the statement and
  payment files, deviations in the tab *To Review*, *Continue despite XSD
  Deviation* and *Export despite XSD Deviation* by hand.
* Rights only through the groups of the standard: *Account
  Administration*, *Statement* (statement files) and *Payment* (payment
  files); a user with the mark *Administrator* may use all functions
  without groups, only for the user's companies.

Dependencies
************

* Tryton 8.2 modules: ``company``, ``bank``, ``account_statement``,
  ``account_statement_sepa``, ``account_payment``,
  ``account_payment_sepa``; optional ``account_statement_rule``.
* Python 3.10 to 3.13 with ``lxml`` and ``genshi`` (dependencies of
  Tryton).
* Database: PostgreSQL in production; SQLite only for development and
  tests.
* For Tryton 8.0 use the branch ``tryton-8.0`` (corrections only).

Tests
*****

The tests run without a database server (SQLite in memory), without
network and in temporary directories only:

.. code-block:: bash

    TRYTOND_CONFIG=/dev/null TRYTOND_DATABASE_URI=sqlite:// DB_NAME=:memory: \
        python -m unittest discover -s tests

To run them against PostgreSQL, set ``TRYTOND_DATABASE_URI`` to the
server and ``DB_NAME=test`` (the test database ``test`` is dropped and
created again); the tests about locking run only there.
The scenarios ``tests/scenario_banking_camt.rst`` and
``tests/scenario_banking_pain.rst`` go the way of the client (Proteus).

License
*******

GPL-3.0-or-later, see ``LICENSE`` and ``COPYRIGHT``.
This program comes with absolutely no warranty; for details see the GNU
General Public License, version 3 or later.
