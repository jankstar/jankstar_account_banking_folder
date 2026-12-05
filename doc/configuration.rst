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
Payment files are created by ``account_payment_sepa`` in the flavour chosen
on the payment journal (*Payable Flavor* / *Receivable Flavor*); bank
statements are read only by the standard wizard *Import Statement*.
The module is format neutral: it checks only the message family (pain.001
credit transfer, pain.008 direct debit; camt.052, camt.053, camt.054) of any
version, not the content against a schema.
Which versions SFirm and the bank accept is up to the user;
pain.001.001.09 and pain.008.001.08 are provided by Tryton 8.2 and later.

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
A function started by hand notifies the user only on new files,
duplicates, errors or a refused run.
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
* *Fetch Statement Files*: collect, check and assign;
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
*Process Statements from SFirm (camt)*). On new files, duplicates or errors
(also a directory that could not be processed) the subscribers who belong
to a company of the exchange directory get one notification per directory
with a link to the entries concerned; otherwise none.
*Run Once* notifies the user who started it instead of the subscribers.
