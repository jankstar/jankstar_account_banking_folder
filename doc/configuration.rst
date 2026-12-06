*************
Configuration
*************

The *Account DE SFirm* module reads its settings from the section
``[account_de_sfirm]`` of the :ref:`trytond:topics-configuration` file
(``trytond.conf``).
Every value can also be given by an environment variable
``TRYTOND_ACCOUNT_DE_SFIRM__<NAME>`` (upper case), e.g.
``TRYTOND_ACCOUNT_DE_SFIRM__EXCHANGE``.
The values are read when the server starts; restart the server after a
change.

.. code-block:: ini

   [account_de_sfirm]
   # root of the exchange directories, seen from the Tryton server
   roots = /mnt/FiBu_Banking
   # file exchange on (default: off)
   exchange = True
   # optional: folder of XSD files for the schema check (default: empty)
   xsd_dir = /opt/tryton/xsd

The exchange directories in the database (*Financial › Configuration ›
SFirm › SFirm Directories*) hold only folders relative to this root, e.g.
``Gesellschaft1/IN_CAMT``.
Before every access to a file, the server checks that the root is
configured, that the exchange is on and that the resolved folder (symbolic
links included) lies below the resolved root; otherwise nothing is read or
written.

.. _config-account_de_sfirm.roots:

``roots``
=========

The root of the exchange directories as an absolute path of the Tryton
server: a POSIX path (``/mnt/FiBu_Banking`` for a mounted share), a drive
path (``D:\FiBu_Banking``) or a UNC path (``\\Server\FiBu_Banking``).

Exactly one root is supported.
Without root, or with more than one entry (separated by new lines or
commas), every access to a file is refused with a message.

The default value is: empty

.. _config-account_de_sfirm.exchange:

``exchange``
============

Switches the file exchange with SFirm on (``True``) or off (``False``).
When it is off, or when the root is missing, not absolute or given more
than once, the module is in *display mode*: no function runs, no file is
read or written and no run is recorded.
The buttons *Check Directories* and those of the statement files are
hidden, the exchange directory shows the
reason in the field *Display Mode*, and a call through RPC or code is
refused with a message; a cron ends at once with a line in the server log.
The exchange directories, the statement and payment lists and the runs stay
visible, and the exchange directories can be changed.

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
Which versions SFirm and the bank accept is up to the user;
pain.001.001.09 and pain.008.001.08 are provided by Tryton 8.2 and later.

ZIP files are not processed (as in the standard, because of ZIP bombs): a
statement file that begins with the bytes ``PK`` becomes *Error* "ZIP is not
supported, please unpack it and put the XML files one by one" without being
opened; *Archive* by hand moves it into the error folder.

.. _config-account_de_sfirm.xsd_dir:

``xsd_dir``
===========

Optional folder with XSD files for a schema check of camt and pain files,
as an absolute path of the Tryton server. It is only read and has nothing
to do with ``roots`` and the exchange directories (it may lie elsewhere;
SFirm does not use it). Empty (the default) means no XSD check: the module
behaves as without this option.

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
SFirm Exchange*, also with *Import Automatically* or *Export
Automatically*); *Assign*, *Import*, *Continue* and *Export* hold such
entries. The user decides: *Continue despite XSD Deviation* (statement
files: assign and import) or *Export despite XSD Deviation* (payment files),
each with a confirmation, or *Discard*. After the XSD files have been
replaced, *Reprocess* (also from *Checked* or *Ready to Export* with a
deviation, without reason) checks against the current content of the
folder and goes on by the usual rules. The file is never changed (D12).

*Check Directories* also reports the folder: readable, number of schemas,
namespaces and the XSD files not loaded; it writes nothing.

Folders
=======

Tryton never creates or deletes a folder.
The administrator creates all folders of an exchange directory beforehand
and enters them in the exchange directory:

* the folders of SFirm: statements (``IN_CAMT``) and payments
  (``OUT_PAIN``);
* the folders of Tryton only: statement archive, statement errors and
  payment staging (on the same share as ``OUT_PAIN``).

No folder may be the same as another or lie inside another, within one
exchange directory and over all active exchange directories.
The user of the Tryton server needs the right to read and write
``IN_CAMT`` and to write the other folders.
*Check Directories* checks these points without writing a file.

Runs
====

Every call of a function of the module with access to the files is
recorded as a run in *Financial › SFirm › SFirm Runs*: one run per exchange
directory and direction, with trigger, user, start and end, result,
counters and every step as a line of text.
The same lines go to the server log (logger
``trytond.modules.account_de_sfirm``).
A run is committed in transactions of its own and stays when the work is
rolled back; it is never changed afterwards and never deleted, also not by
the administrator.
A run left *Running* by a server abort is set to *Aborted* by the next run
of the same directory and direction, which notes it as *Recovery*.
The import of statements and the submission of payments do this after they
got the lock of the directory.
*Check Directories* takes no lock; it completes only checks of the same
directory that have been running for more than 10 minutes, so that two
checks at the same time do not abort each other.

*Check Directories* writes one run per selected directory with one step per
folder and shows the result of all directories in a dialog.
The runs of a directory are also reached with the relate *Runs* of the
exchange directory.

A run *With Errors* or *Aborted* is listed in the tab *Open Errors* as long
as no later finished run (*Done*, *With Errors* or *Aborted*) of the same
exchange directory (or of the runs without directory), direction and function
exists and nobody has acknowledged it. A later *Refused* or *Running* run does
not remove it from the tab.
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

Every file in ``IN_CAMT`` gets an entry in *Financial › SFirm › SFirm
Statement Files (IN)* and goes through these states: *New* → *Checked* →
*Ready to Import* → *Imported* → *Archived*; besides *Ignored* (format not
activated), *Duplicate*, *Error* and *Discarded* (tab *To Review*).
Each step is a function of the list, for one or several selected entries:

* *Fetch Statement Files (IN)* (menu entry *Financial › SFirm › Fetch
  Statement Files (IN)*, also an action of the list; for one or all exchange directories):
  collects the files matching the file pattern (not recursive, without
  hidden files), then checks and assigns them; it does not import.
* *Check*: the file is ready when it is not empty, older than the minimum
  age, unchanged between two measurements 2 seconds apart, can be opened
  exclusively and is well-formed XML; otherwise it stays *New* (a file that
  is not well-formed becomes an error after one hour). The format comes from
  the namespace; a format not activated at the exchange directory gives
  *Ignored*. The same SHA-256 as a file of the directory that was
  imported (also when archived afterwards) or as an earlier file still in
  work gives *Duplicate*; files with *Error*, *Discarded*, *Ignored* or
  *Duplicate* do not count, so a file that failed can be delivered again.
* *Assign*: each statement is assigned by its IBAN to the statement journal
  of a company of the exchange directory; all statements of a file must
  belong to one company, and to the bank accounts of the directory if it
  has any. A statement already imported (not cancelled) with the same IBAN
  and the features chosen at the exchange directory (statement ID,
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

Each function writes one run per exchange directory under a lock of the
directory: a second call for the same directory is refused.
Every entry and step runs in a transaction of its own; the next run first
completes a file move left unfinished by an abort.
A function started by hand notifies the user only on new files, entries
the user must process (see *Notifications* below), duplicates, errors or a
refused run.
The statement files are visible to the accounting administration and the
statement users only.

Cron of the statement files
===========================

The module installs the scheduled action *Process Statements from SFirm
(camt)* (*Administration › Scheduler › Actions*, method
``sfirm.camt.file|cron_process_camt``) **inactive**, without companies and
with an interval of 15 minutes; an update of the module keeps its settings.
Activate it only after the exchange directories have been set up and
checked (*Check Directories*) and ``exchange`` is on.

At each tick it processes every active exchange directory with *Import
Statements*, one run per directory (function *Process Statement Files*)
under the lock of the directory:

* first the restart: runs left *Running* become *Aborted*, file moves left
  unfinished are completed;
* *Fetch Statement Files (IN)*: collect, check and assign;
* *Import* of the entries *Ready to Import*, only when *Import
  Automatically* is set at the exchange directory;
* *Archive* of the imported entries after *Days until Archiving* (only the
  state, the file is in the archive folder already; ``0`` archives them in
  the same run). Problem files (*Ignored*, *Duplicate*, *Error*,
  *Discarded*) are never archived automatically.

An error in one exchange directory or one entry does not stop the others.
Without any such exchange directory the cron writes one run without
directory.
The trigger of the run is *Cron, started automatically* for the scheduler and
*Cron, started manually* for *Run Once*.

The action runs once per tick, also when companies are set at it: an
exchange directory may belong to several companies, so a call per company
would process it several times. Companies at the action only select the
exchange directories (those with at least one of the companies); leave
them empty to process all exchange directories.

When another run holds the lock of a directory, the run is *Refused*
without notification. In display mode (``exchange`` off or invalid root)
the cron ends at once without run, without error and without notification;
the log of the process that runs it (``trytond-cron``, for *Run Once*
``trytond``) shows one line ``display mode, nothing processed`` at level
``INFO``. Without a logging configuration Tryton logs only errors: start the
process with ``-vv`` (or ``TRYTOND_LOGGING_LEVEL=20``) to see it.

Notifications: a user subscribes in the preferences (*Notifications*,
*Process Statements from SFirm (camt)*). On new files, on files imported
automatically (``imported: 1 – please check and post the statements``), on
entries *Ready to Import* when the directory does not import automatically,
on duplicates
or errors (also a directory that could not be processed) the subscribers
who belong to a company of the exchange directory get one notification per
directory with a link to the entries concerned; otherwise none.
*Run Once* notifies the user who started it instead of the subscribers.

Language of the runs: the steps, the summary and the messages of the
entries are stored as text. The scheduler runs without a user language, so
a run of the cron writes them in the language of the company of the
exchange directory (field *Language* of the company's party; the first
company with a language); without one in the default language of the
database (``en`` unless ``[database] language`` was set when the database
was created). Set the language at the party of the company, e.g. *German*,
to get German runs. A run started by hand (also *Run Once*, *Run SFirm
Exchange*) uses the language of the user. Notifications are written in the
language of each recipient.

Each event is notified once, in the run in which the entry reaches its
state: an entry that stays *Ready to Import* is not notified again. The
text shows only the counts other than 0, e.g. ``new: 1, imported: 1 –
please check and post the statements; to import: 1``, under the title
*SFirm Statement Files (IN)* or *SFirm Payment Files (OUT)* (the names of
the lists), preceded by the name of the exchange directory for the cron
jobs. The
linked entries come in the order errors, action needed, new, imported or
exported. The icon is a warning when the user must act (to import, to
export, not picked up, duplicates, errors, refused runs), otherwise an
information. Functions by hand with a dialog (e.g. *Check Directories*)
show their result in the dialog, as before.

Cron of the payment files
=========================

The module installs the scheduled action *Process Payments for SFirm
(pain)* (method ``sfirm.pain.file|cron_process_pain``) **inactive**, without
companies and with an interval of 15 minutes, like the cron of the
statement files (once per tick, companies only select the exchange
directories, display mode, refused runs without notification).

At each tick it processes every active exchange directory with *Export
Payments*, one run per directory (function *Process Payment Files*) under
the lock of the directory and pain:

* first the restart: runs left *Running* become *Aborted*, own staging
  files without committed export are removed, exported files still in the
  staging folder are renamed into ``OUT_PAIN`` (never created again);
* *Prepare Payment Files (OUT)*: collect the waiting SEPA messages and check
  them;
* *Export* of the entries *Ready to Export*, only when *Export
  Automatically* is set at the exchange directory;
* *Check Pickup*, only when *SFirm Deletes Picked up Files* is set: an
  entry whose file is no longer in ``OUT_PAIN`` becomes *Picked up by
  SFirm*; a file still there after *Days until Pickup Warning* gives one
  warning (*Not Picked up*); the file is only looked at, never touched;
* *Archive* of the entries *Picked up by SFirm* after *Days until
  Archiving* (only the state). Problem entries are archived only by hand.

Notifications (subscription *Process Payments for SFirm (pain)*), once per
event as for the statement files: on new entries, on files exported into
``OUT_PAIN`` (``exported: 1 – please authorize and send them in SFirm``,
always, because the user transfers them with SFirm), on entries *Ready to
Export* when the directory does not export automatically, on duplicates,
errors or files not picked up, otherwise none.

Run SFirm Exchange
==================

The menu entry *Financial › SFirm › Run SFirm Exchange* does by hand exactly
what both cron jobs do, for the exchange directories of the user's
companies: statement files like *Process Statements from SFirm (camt)*
(import only with *Import Automatically*) and payment files like *Process
Payments for SFirm (pain)* (export only with *Export Automatically*), one
run per exchange directory and direction with its own lock. A direction runs
only for users allowed to operate it: statement files for accounting
administration and statement, payment files for accounting administration
and payment. The user is notified as described for the cron jobs (new,
exported, to import or export, duplicates, errors, not picked up) and on
refused runs.

Rights
======

The module has no groups of its own; it uses those of the standard:

* *Account Administration*: everything, the only group that maintains the
  exchange directories (*Financial › Configuration › SFirm*), checks,
  archives and reactivates them;
* *Statement*: reads the exchange directories and the runs, operates the
  statement files (*SFirm Statement Files (IN)*, *Fetch Statement Files
  (IN)*) and acknowledges the runs of the statements;
* *Payment*: reads the exchange directories and the runs, operates the
  payment files (*SFirm Payment Files (OUT)*, *Prepare Payment Files
  (OUT)*) and acknowledges the runs of the payments.

Statement users do not see the payment files, payment users not the
statement files (neither the list, nor the menu entry, nor the tab of the
run). *Accounting* alone grants nothing of the module. Nobody, also not the
administrator, deletes an exchange directory, a run or a statement or
payment file. The menu *Financial* of the standard is shown only to the
groups *Accounting* and *Account Administration*: give statement and
payment users also *Accounting* or another way into the menu.
