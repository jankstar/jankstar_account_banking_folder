*************
Configuration
*************

The *Account Banking Folder* module reads its settings from the section
``[account_banking_folder]`` of the :ref:`trytond:topics-configuration` file
(``trytond.conf``).
Every value can also be given by an environment variable
``TRYTOND_ACCOUNT_BANKING_FOLDER__<NAME>`` (upper case), e.g.
``TRYTOND_ACCOUNT_BANKING_FOLDER__EXCHANGE``.
The values are read when the server starts; restart the server after a
change.

This page is the technical reference.
The way of working is described for the roles in :doc:`administration`,
:doc:`statements` and :doc:`payments`; see also :doc:`notifications` and
:doc:`troubleshooting`.

.. code-block:: ini

   [account_banking_folder]
   # root of the exchange folders, seen from the Tryton server
   roots = /mnt/FiBu_Banking
   # file exchange on (default: off)
   exchange = True
   # optional: folder of XSD files for the schema check (default: empty)
   xsd_dir = /opt/tryton/xsd

The exchange folders in the database (*Financial › Configuration ›
Banking › Exchange Folders*) hold only folders relative to this root, e.g.
``Gesellschaft1/IN_CAMT``.
Before every access to a file, the server checks that the root is
configured, that the exchange is on and that the resolved folder (symbolic
links included) lies below the resolved root; otherwise nothing is read or
written.

.. _config-account_banking_folder.roots:

``roots``
=========

The root of the exchange folders as an absolute path of the Tryton
server: a POSIX path (``/mnt/FiBu_Banking`` for a mounted share), a drive
path (``D:\FiBu_Banking``) or a UNC path (``\\Server\FiBu_Banking``).

Exactly one root is supported.
Without root, or with more than one entry (separated by new lines or
commas), every access to a file is refused with a message.

The default value is: empty

.. _config-account_banking_folder.exchange:

``exchange``
============

Switches the file exchange with the banking software on (``True``) or off
(``False``). When it is off, or when the root is missing, not absolute or given
more than once, the module is in *display mode*: no function runs, no file is
read or written and no run is recorded.
The buttons *Check Folders* and those of the statement files are
hidden, the exchange folder shows the
reason in the field *Display Mode*, and a call through RPC or code is
refused with a message; a cron ends at once with a line in the server log.
The exchange folders, the statement and payment lists and the runs stay
visible, and the exchange folders can be changed.

The default value is: ``False``

.. warning::

   Keep ``exchange`` off on test and development systems, in particular on
   a copy of the production database.
   Otherwise two databases could read the same statements and submit the
   same payments through the same share.

Formats
=======

The module only transports files: it never creates or changes camt or pain
files and moves or writes them byte for byte; it only chooses file names.
Payment files are created by ``account_payment_sepa`` in the flavor chosen
on the payment journal (*Payable Flavor* / *Receivable Flavor*); bank
statements are read only by the standard wizard *Import Statement*.
The module is format neutral: it checks only the message family (pain.001
credit transfer, pain.008 direct debit; camt.052, camt.053, camt.054) of any
version; against a schema only with the option ``xsd_dir`` (see below).
Tryton 8.2 offers pain.001.001.03, pain.001.001.05, pain.001.001.09 and
pain.001.003.03 for credit transfers and pain.008.001.02, pain.008.001.04,
pain.008.001.08 and pain.008.003.02 for direct debits.
The choice is up to the user; the banking software and the bank must
accept the chosen version.

ZIP files are not processed (as in the standard, because of ZIP bombs): a
statement file that begins with the bytes ``PK`` becomes *Error* "ZIP is not
supported, please unpack it and put the XML files one by one" without being
opened; *Archive* by hand moves it into the error folder.

.. _config-account_banking_folder.xsd_dir:

``xsd_dir``
===========

Optional folder with XSD files for a schema check of camt and pain files,
as an absolute path of the Tryton server. It is only read and has nothing
to do with ``roots`` and the exchange folders (it may lie elsewhere;
the banking software does not use it). Empty (the default) means no XSD check:
the module behaves as without this option.

The module reads all ``*.xsd`` of the folder (not recursive) at the first
check of a run, takes the ``targetNamespace`` of each file (the file name
is only shown) and loads it with a safe parser: no network, no entities, no
DTD; ``xs:include`` and ``xs:import`` only from the same folder. An XSD that
cannot be loaded is reported once per run as a warning and ignored. A
folder that is missing or not readable gives a warning in the run and in
the server log, and no check.

There may be several schemas per namespace, e.g. the ISO schema and the DK
schemas ``*_GBIC_4`` and ``*_GBIC_5``: a file is valid when it passes at
least one of them. Which schemas count is decided by the content of the
folder.

*Check* (statement files) and *Check* / *Prepare Payment Files (OUT)*
(payment files) then set the mark *XSD* at the entry:

* *Not Checked*: no schema for the namespace of the file (a note in the run,
  no notification) or no option;
* *Valid*: with the name of the schema (field *XSD Schema*);
* *Deviation*: valid against none of the schemas; the first 5 messages per
  schema with their line in *XSD Messages* (at most 2000 characters) and up
  to 20 in the run; a warning in the run and the notification ``XSD
  deviation: N``.

A deviation is not a state: a statement file stays *Checked*, a payment
file *Ready to Export*, both are listed in the tab *To Review* (yellow).
Nothing goes on automatically (cron, *Fetch Statement Files (IN)*, *Run
Banking Exchange*, also with *Import Automatically* or *Export
Automatically*); *Assign*, *Import*, *Continue* and *Export* hold such
entries. The user decides: *Continue despite XSD Deviation* (statement
files: assign and import) or *Export despite XSD Deviation* (payment files),
each with a confirmation, or *Discard*. After the XSD files have been
replaced, *Reprocess* (also from *Checked* or *Ready to Export* with a
deviation, without reason) checks against the current content of the
folder and goes on by the usual rules. The file is never changed (D12).

*Check Folders* also reports the folder: readable, number of schemas,
namespaces and the XSD files not loaded; it writes nothing.

Folders
=======

Tryton never creates or deletes a folder.
The administrator creates all folders of an exchange folder beforehand
and enters them in the exchange folder:

* the folders of the banking software: statements (``IN_CAMT``) and payments
  (``OUT_PAIN``);
* the folders of Tryton only: statement archive, statement errors and
  payment staging (on the same share as ``OUT_PAIN``).

No folder may be the same as another or lie inside another, within one
exchange folder and over all active exchange folders.
The user of the Tryton server needs the right to read and write
``IN_CAMT`` and to write the other folders.
*Check Folders* checks these points without writing a file.

Runs (logs)
===========

Every call of a function of the module with access to the files is
recorded as a run in *Financial › Banking › Banking Runs*: one run per exchange
folder and direction, with trigger, user, start and end, result,
counters and every step as a line of text.
The same lines go to the server log (logger
``trytond.modules.account_banking_folder``).
In the server log the module masks IBANs: country code, check digits,
``****`` and the last four characters (e.g. ``DE89****3000``), also in file
names and in the text of an error with its traceback; an account number
without IBAN form is masked where the module writes it into a line
(``****`` and the last four characters).
The run, the entries, the messages in the client and the notifications keep
the complete values.
Other loggers are not masked: the server logs the calls of the client
(logger ``trytond.protocols.dispatcher``), shortened at level ``INFO`` and
complete at ``DEBUG``, so these lines may hold bank data; do not run a
production server at ``DEBUG`` and restrict the access to the log files.
A run is committed in transactions of its own and stays when the work is
rolled back; it is never changed afterwards and never deleted, also not by
the administrator.
A run left *Running* by a server abort is set to *Aborted* by the next run
of the same exchange folder and direction, which notes it as *Recovery*.
The import of statements and the export of payments do this after they
got the lock of the exchange folder.
*Check Folders* takes no lock; it completes only checks of the same
exchange folder that have been running for more than 10 minutes, so that two
checks at the same time do not abort each other.

*Check Folders* writes one run per selected exchange folder with one step per
folder and shows the result of all exchange folders in a dialog.
The runs of an exchange folder are also reached with the relate *Runs* of the
exchange folder.

A run *With Errors* or *Aborted* is listed in the tab *Open Errors* as long
as no later finished run (*Done*, *With Errors* or *Aborted*) of the same
exchange folder (or of the runs without exchange folder), direction and
function exists and nobody has acknowledged it. A later *Refused* or *Running*
run does not remove it from the tab.
*Acknowledge* (button at the run, also for several selected runs) asks for a
note and records date, user and note once; it cannot be undone and changes
neither the steps nor the state nor the result.
The accounting administration acknowledges all runs, the statement users the
runs of the statements (camt), the payment users the runs of the payments
(pain).
For statements and payments the state of the statement or payment file stays
the working state; acknowledging a run changes no file.

Statement files
===============

Every file in ``IN_CAMT`` gets an entry in *Financial › Banking ›
Statement Files (IN)* and goes through the states *New*, *Checked*,
*Ready to Import*, *Imported* and *Archived*; besides *Ignored* (format not
activated), *Duplicate*, *Error* and *Discarded* (tab *To Review*).
Each step is a function of the list, for one or several selected entries:

* *Fetch Statement Files (IN)* (menu entry *Financial › Banking › Fetch
  Statement Files (IN)*, also an action of the list; for one or all exchange
  folders): collects the files matching the file pattern (not recursive,
  without hidden files), then checks and assigns them; it does not import.
* *Check*: the file is ready when it is not empty, older than the minimum
  age, unchanged between two measurements 2 seconds apart, can be opened
  exclusively and is well-formed XML; otherwise it stays *New* (a file that
  is not well-formed becomes an error after one hour). The format comes from
  the namespace; a format not activated at the exchange folder gives
  *Ignored*. The same SHA-256 as a file of the exchange folder that was
  imported (also when archived afterwards) or as an earlier file still in
  work gives *Duplicate*; files with *Error*, *Discarded*, *Ignored* or
  *Duplicate* do not count, so a file that failed can be delivered again.
* *Assign*: each statement is assigned by its IBAN to the statement journal
  of a company of the exchange folder; all statements of a file must
  belong to one company, and to the bank accounts of the exchange folder if it
  has any. A statement already imported (not cancelled) with the same IBAN
  and the features chosen at the exchange folder (statement ID,
  electronic sequence number, to date) gives *Duplicate*; the message ID is
  not compared.
* *Import*: reads the file once, compares its SHA-256 with the checked one,
  assigns and checks for duplicates again and imports exactly these bytes
  with the standard wizard *Import Statement* for the company; the
  statements stay in draft. After the commit the file is copied under a
  temporary name into the statement archive folder, checked and renamed;
  the original is removed only when it is unchanged.
* *Archive* (with confirmation): an imported entry changes only its state;
  a file *Ignored* goes to the archive folder, *Duplicate*, *Error* and
  *Discarded* to the error folder. A file is never overwritten; an existing
  name gets a counter (``name_1.xml``).
* *Discard* (with reason), *Reprocess* (from *Error*, *Ignored* and
  *Discarded*; again from the step with the error), *Continue* (each entry
  in one go up to *Imported* or the first error).

Each function writes one run per exchange folder under a lock of the
exchange folder: a second call for the same exchange folder is refused.
Every entry and step runs in a transaction of its own; the next run first
completes a file move left unfinished by an abort.
A function started by hand notifies the user only on new files, entries
the user must process (see *Notifications* below), duplicates, errors or a
refused run.
The statement files are visible to the accounting administration and the
statement users only.

Cron of the statement files
===========================

The module installs the scheduled action *Process Statements from the Banking
Software (camt)* (*Administration › Scheduler › Actions*, method
``banking.statement.file|cron_process_camt``) **inactive**, without companies
and with an interval of 15 minutes; an update of the module keeps its settings.
Companies at the scheduled action select the exchange folders of these
companies; without companies all are processed. When the method is chosen
in a new scheduled action, the standard fills in all companies.
Activate it only after the exchange folders have been set up and
checked (*Check Folders*) and ``exchange`` is on.

At each tick it processes every active exchange folder with *Import
Statements*, one run per exchange folder (function *Process Statement Files*)
under the lock of the exchange folder:

* first the restart: runs left *Running* become *Aborted*, file moves left
  unfinished are completed;
* *Fetch Statement Files (IN)*: collect, check and assign;
* *Import* of the entries *Ready to Import*, only when *Import
  Automatically* is set at the exchange folder;
* *Archive* of the imported entries after *Days until Archiving* (only the
  state, the file is in the archive folder already; ``0`` archives them in
  the same run). Problem files (*Ignored*, *Duplicate*, *Error*,
  *Discarded*) are never archived automatically.

An error in one exchange folder or one entry does not stop the others.
An error of a function of the Tryton standard called by the module
(*Import Statement*, *Apply Statement Rules*, *Do SEPA Message*) gives the
entry the message "Error in the Tryton standard (<function>): …", any
other error "unexpected error: …" (see :doc:`troubleshooting`).
Without any such exchange folder the cron writes one run without
exchange folder.
The trigger of the run is *Cron, started automatically* for the scheduler and
*Cron, started manually* for *Run Once*.

The action runs once per tick, also when companies are set at it: an
exchange folder may belong to several companies, so a call per company
would process it several times. Companies at the action only select the
exchange folders (those with at least one of the companies); leave
them empty to process all exchange folders.

When another run holds the lock of an exchange folder, the run is *Refused*
without notification. In display mode (``exchange`` off or invalid root)
the cron ends at once without run, without error and without notification;
the log of the process that runs it (``trytond-cron``, for *Run Once*
``trytond``) shows one line ``display mode, nothing processed`` at level
``INFO``. Without a logging configuration Tryton logs only errors: start the
process with ``-vv`` (or ``TRYTOND_LOGGING_LEVEL=20``) to see it.

Notifications: a user subscribes in the preferences (*Notifications*,
*Process Statements from the Banking Software (camt)*). On new files, on files
imported automatically (``imported: 1 – please check and post the
statements``), on entries *Ready to Import* when the exchange folder does not
import automatically, on duplicates
or errors (also an exchange folder that could not be processed) the subscribers
who belong to a company of the exchange folder get one notification per
exchange folder with a link to the entries concerned; otherwise none.
*Run Once* notifies the user who started it instead of the subscribers.

Language of the runs: the steps, the summary and the messages of the
entries are stored as text. The scheduler runs without a user language, so
a run of the cron writes them in the language of the company of the
exchange folder (field *Language* of the company's party; the first
company with a language); without one in the default language of the
database (``en`` unless ``[database] language`` was set when the database
was created). Set the language at the party of the company, e.g. *German*,
to get German runs. A run started by hand (also *Run Once*, *Run Banking
Exchange*) uses the language of the user. Notifications are written in the
language of each recipient.

Each event is notified once, in the run in which the entry reaches its
state: an entry that stays *Ready to Import* is not notified again. The
text shows only the counts other than 0, e.g. ``new: 1, imported: 1 –
please check and post the statements; to import: 1``, under the title
*Statement Files (IN)* or *Payment Files (OUT)* (the names of
the lists), preceded by the name of the exchange folder for the cron
jobs. The
linked entries come in the order errors, action needed, new, imported or
exported. The icon is a warning when the user must act (to import, to
export, not picked up, duplicates, errors, refused runs), otherwise an
information. Functions by hand with a dialog (e.g. *Check Folders*)
show their result in the dialog, as before.

Cron of the payment files
=========================

The module installs the scheduled action *Process Payments for the Banking
Software (pain)* (method ``banking.payment.file|cron_process_pain``)
**inactive**, without companies and with an interval of 15 minutes, like the
cron of the statement files (once per tick, companies only select the exchange
folders, display mode, refused runs without notification).

At each tick it processes every active exchange folder with *Export
Payments*, one run per exchange folder (function *Process Payment Files*) under
the lock of the exchange folder and pain:

* first the restart: runs left *Running* become *Aborted*, own staging
  files without committed export are removed, exported files still in the
  staging folder are renamed into ``OUT_PAIN`` (never created again);
* *Prepare Payment Files (OUT)*: collect the waiting SEPA messages and check
  them;
* *Export* of the entries *Ready to Export*, only when *Export
  Automatically* is set at the exchange folder;
* *Check Pickup*, only when *Banking Software Deletes Picked up Files* is set:
  an entry whose file is no longer in ``OUT_PAIN`` becomes *Picked up*; a file
  still there after *Days until Pickup Warning* gives one warning (*Not Picked
  up*); the file is only looked at, never touched;
* *Archive* of the entries *Picked up* after *Days until
  Archiving* (only the state). Problem entries are archived only by hand.

Notifications (subscription *Process Payments for the Banking Software
(pain)*), once per event as for the statement files: on new entries, on files
exported into ``OUT_PAIN`` (``exported: 1 – please authorize and send them in
the banking software``, always, because the user transfers them with the
banking software), on entries *Ready to Export* when the exchange folder does
not export automatically, on duplicates, errors or files not picked up,
otherwise none.

Run Banking Exchange
====================

The menu entry *Financial › Banking › Run Banking Exchange* does by hand
exactly what both cron jobs do, for the exchange folders of the user's
companies: statement files like *Process Statements from the Banking Software
(camt)* (import only with *Import Automatically*) and payment files like
*Process Payments for the Banking Software (pain)* (export only with *Export
Automatically*), one run per exchange folder and direction with its own lock. A
direction runs only for users allowed to operate it: statement files for
accounting administration and statement, payment files for accounting
administration and payment. The user is notified as described for the cron jobs
(new, exported, to import or export, duplicates, errors, not picked up) and on
refused runs.

Rights
======

The module has no groups of its own; it uses those of the standard:

* *Account Administration*: everything, the only group that maintains the
  exchange folders (*Financial › Configuration › Banking*), checks,
  archives and reactivates them;
* *Statement*: reads the exchange folders and the runs, operates the
  statement files (*Statement Files (IN)*, *Fetch Statement Files
  (IN)*) and acknowledges the runs of the statements;
* *Payment*: reads the exchange folders and the runs, operates the
  payment files (*Payment Files (OUT)*, *Prepare Payment Files
  (OUT)*) and acknowledges the runs of the payments.

Statement users do not see the payment files, payment users not the
statement files (neither the list, nor the menu entry, nor the tab of the
run). *Accounting* alone grants nothing of the module. A user with the mark
*Administrator* may use all functions without these groups, but only for
the exchange folders, files and runs of the user's companies. The dialogs
*Run Banking Exchange*, *Fetch Statement Files (IN)* and *Prepare Payment
Files (OUT)* check the directions and companies themselves, because the
client runs wizards without the access check of the server. Nobody, also
not the administrator, deletes an exchange folder, a run or a statement or
payment file. The menu *Financial* of the standard is shown only to the
groups *Accounting* and *Account Administration*: give statement and
payment users also *Accounting* or another way into the menu.
