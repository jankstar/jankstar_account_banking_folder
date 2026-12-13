##############
Administration
##############

This page is for the accounting administration: it sets up the exchange
with the banking software once and watches it afterwards.
The technical details of the server options are in :doc:`configuration`.

Overview
========

.. figure:: ../images/folders.svg
   :alt: The bank exchanges files only with the banking software. The
         banking software exports the statements into IN_CAMT and scans
         OUT_PAIN; Tryton fetches and imports the statements, moves them into its archive or error
         folder, writes payment files into its staging folder and renames
         them into OUT_PAIN.
   :width: 100%

   Folders of an exchange folder

.. list-table:: Who writes and reads which folder
   :header-rows: 1
   :widths: 25 20 25 30

   * - Folder
     - Written by
     - Read or moved by
     - Content
   * - Statement Folder (``IN_CAMT``)
     - banking software (export of the statements)
     - Tryton (*Fetch Statement Files (IN)*, *Import*)
     - camt.053, optionally camt.052 and camt.054
   * - Statement Archive Folder
     - Tryton
     - –
     - imported and ignored statement files
   * - Statement Error Folder
     - Tryton (only with *Archive* by hand)
     - the statement users
     - duplicates, files with errors, discarded files
   * - Payment Staging Folder
     - Tryton (*Export*)
     - Tryton (rename into ``OUT_PAIN`` after the commit)
     - payment files before they are handed over
   * - Payment Folder (``OUT_PAIN``)
     - Tryton (only by renaming from the staging folder)
     - banking software (scan of the folder); the file stays or the
       banking software deletes it
     - pain.001, pain.008

The banking software sees only ``IN_CAMT`` and ``OUT_PAIN``; the other three
folders belong to Tryton.
Tryton never overwrites or deletes a file in these folders, except its own
file in the staging folder after a failed export and the original in
``IN_CAMT`` after a verified copy into the archive.
Once a payment file is in ``OUT_PAIN`` Tryton does not touch it any more.

Server configuration
====================

The server administrator sets three options in the section
``[account_banking_folder]`` of ``trytond.conf`` (see :doc:`configuration`):

* ``roots`` – the root of the shared folders as seen from the Tryton
  server, e.g. ``/mnt/FiBu_Banking``; all folders of the exchange
  folders are relative to it;
* ``exchange`` – the file exchange on or off; keep it off on test systems
  and on copies of the production database;
* ``xsd_dir`` – optional folder with XSD files for a schema check, see
  `XSD check`_.

Without a valid root, or with ``exchange`` off, the module is in *display
mode*: no function runs, no file is read or written and no run is
recorded.
The exchange folders show the reason in the field *Display Mode*
(German *Anzeigemodus*) and stay editable.
Restart the server after a change of the options.

Folders
=======

Tryton never creates or deletes a folder.
Create all folders of an exchange folder beforehand on the share, below
the root:

* for statements: the statement folder (``IN_CAMT``), the statement archive
  folder and the statement error folder;
* for payments: the payment folder (``OUT_PAIN``) and the payment staging
  folder on the same share as ``OUT_PAIN`` (a rename works only within one
  share).

No folder may be the same as another or lie inside another, within one
exchange folder and over all active exchange folders.
The user of the Tryton server needs the right to read and write
``IN_CAMT`` and to write the other folders.

Exchange folders
====================

An exchange folder is a set of folders for one or more companies.
It is maintained in *Financial › Configuration › Banking › Exchange Folders*
(German *Rechnungswesen › Einstellungen › Banking › Austauschverzeichnisse*).

Header
   *Name*; *Companies* (German *Unternehmen*) for which the exchange folder
   works; optionally *Bank Accounts* (German *Bankkonten*) to limit it to some
   bank accounts of these companies; the *Root* and the *File Exchange* of the
   server as information.

Tab *Statements (camt)*
   *Import Statements* (German *Kontoauszüge importieren*) switches the
   direction on; the folders; the *File Pattern* (e.g. ``*.xml``, several
   patterns separated by spaces); the formats to process: *Statement
   (camt.053)* (German *Kontoauszug (camt.053)*), *Intraday (camt.052)*
   (German *Vormerkposten (camt.052)*) and *Debit/Credit Notification
   (camt.054)* (German *Sammlerauflösung (camt.054)*); the *Minimum Age* of a
   file in seconds (default 30): a younger file is not processed yet, because
   the banking software may still be writing it (see *Check* in the chapter
   on statements); *Import Automatically* (German *Automatisch
   importieren*); *Days until Archiving*; *Apply Statement Rules*; the
   features of the duplicate check (*Statement ID*, *Electronic Sequence
   Number*, *To Date*, at least one).

Tab *Payments (pain)*
   *Export Payments* (German *Zahlungen exportieren*) switches the direction
   on; the payment folder and the *Payment Staging Folder* (German
   *Zwischenordner Zahlungen (Staging)*); *Export Since* (German *Export ab*):
   only SEPA messages created from this time on are taken; *Export
   Automatically* (German *Automatisch exportieren*); *Banking Software Deletes
   Picked up Files* (German *Banking-Software löscht übernommene Dateien*);
   *Days until Pickup Warning* and *Days until Archiving*.
   Set *Banking Software Deletes Picked up Files* only when the banking
   software really deletes the files in ``OUT_PAIN`` after reading them;
   then *Check Pickup* recognizes the pickup by the missing file.
   Otherwise leave it off: the payment users confirm the pickup by hand,
   and ``OUT_PAIN`` keeps growing, because Tryton never deletes an
   exported file; the administration cleans it up (see *Files in OUT_PAIN*
   in :doc:`payments`).

Tab *Archive*
   date, user and reason of the archiving.

The five folder fields offer a value help: while typing, the client
suggests the existing subfolders below the root, one level at a time
(e.g. ``company1/`` lists the folders in ``company1``); choose one and go
on typing for the next level.
Only folders are suggested, no files and no hidden folders (name beginning
with ``.``), at most 50, and only below the root; a symbolic link that
leads out of the root is not suggested.
The value help only reads the folder list and creates nothing; it needs
the file exchange on, a valid root and the right to change exchange
folders, otherwise it suggests nothing.
Folders already used by another exchange folder are suggested as well;
saving reports them.

At least one direction must be switched on.
The rules when saving:

* a company has at most one active exchange folder without bank
  accounts;
* a bank account is in at most one active exchange folder, and it must
  belong to one of the companies;
* only a user who belongs to all companies of the exchange folder can
  change it.

Which exchange folder is responsible for a payment: the active one with
*Export Payments* and the company of the SEPA message that holds the bank
account of the payment journal; otherwise the one of the company without
bank accounts.
Statements are assigned by their IBAN to the statement journal of a company
of the exchange folder.

Example: the companies *Company 1* and *Company 2* share one exchange
folder without bank accounts, with the folders ``company1/IN_CAMT``,
``company1/IN_ARCHIVE``, ``company1/IN_ERROR``, ``company1/OUT_PAIN`` and
``company1/OUT_STAGING`` below the root.

Check Folders
-----------------

The button *Check Folders* (German *Verzeichnisse prüfen*) checks for
the selected exchange folders whether each folder exists, is a folder,
has the rights needed and lies below the root, and whether the staging
folder is on the same share as ``OUT_PAIN``.
It creates, writes, reads and deletes nothing and does not look into the
folders.
The result is shown in a dialog, one paragraph per exchange folder and
at the end the paragraph *XSD check*; each exchange folder gets a run.
Use it after every change of the folders and before activating the
scheduled actions.

Archive, reactivate, copy
-------------------------

Exchange folders are never deleted.
*Archive* (German *Archivieren*) asks for a reason and a confirmation; an
archived exchange folder is not processed and its folders are free for
another one.
*Reactivate* (German *Reaktivieren*) checks the rules again and makes it
active.
A copy is created archived (reason "Copy of …"): adapt its folders and
reactivate it.
The history of all changes is kept.

Scheduled actions
=================

The module installs two scheduled actions in *Administration › Scheduler ›
Actions* (German *Verwaltung › Zeitplaner › Aktionen*), **inactive**, every
15 minutes, without companies:

* *Process Statements from the Banking Software (camt)* (German *Kontoauszüge
  aus der Banking-Software verarbeiten (camt)*): fetches, checks and assigns
  the statement files, imports them when the exchange folder has *Import
  Automatically*, archives imported entries after the days until archiving;
* *Process Payments for the Banking Software (pain)* (German *Zahlungen für die
  Banking-Software verarbeiten (pain)*): prepares and checks the payment files,
  exports them when the exchange folder has *Export Automatically*, checks the
  pickup when *Banking Software Deletes Picked up Files* is set, archives
  picked up entries after the days until archiving.

Activate them after the exchange folders have been checked and
``exchange`` is on.
Companies set at a scheduled action only select the exchange folders;
leave them empty to process all.
When the method is chosen in a new scheduled action, the standard fills in
all companies; remove them to process all exchange folders, also those of
companies created later.
An update of the module keeps the settings of the scheduled actions.

The menu entry *Financial › Banking › Run Banking Exchange* (German
*Rechnungswesen › Banking › Banking-Austausch ausführen*) does by hand what
both scheduled actions do, for the exchange folders of the user's
companies and only for the directions the user may operate.

Notifications of the scheduled actions go to the users who subscribed:
each user chooses them in the preferences, field *Notifications* (German
*Benachrichtigungen*), and gets them only for exchange folders of
their companies.
See :doc:`notifications`.

Language of the runs
====================

Runs and the messages of the entries are stored as text.
A run of a scheduled action writes in the language of the company of the
exchange folder, i.e. the field *Language* (German *Sprache*) of the
company's party; without it in the default language of the database.
Set *German* at the party of the company to get German runs.
A run started by hand uses the language of the user; notifications use the
language of each recipient.

Rights
======

The module has no groups of its own; it uses those of the standard:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Group
     - Access
   * - *Accounting Administration* (German *Buchhaltung Administration*)
     - everything: exchange folders, *Check Folders*, *Archive*,
       *Reactivate*, statement and payment files, runs, *Acknowledge* of
       all runs
   * - *Statement* (German *Kontoauszug*)
     - statement files and their functions, *Fetch Statement Files (IN)*,
       runs, *Acknowledge* of the statement runs; reads the exchange
       folders
   * - *Payment* (German *Zahlung*)
     - payment files and their functions, *Prepare Payment Files (OUT)*,
       runs, *Acknowledge* of the payment runs; reads the exchange
       folders
   * - *Accounting* (German *Rechnungswesen*) alone
     - nothing of the module

Statement users do not see the payment files and payment users do not see
the statement files.
The menu *Financial* of the standard is shown only to the groups
*Accounting* and *Accounting Administration*: give statement and payment
users the group *Accounting* as well, otherwise they do not see *Financial
› Banking*.
Users see the entries and runs of their companies only.
The same applies to the dialogs: *Run Banking Exchange* runs only the
directions of the user's groups; *Fetch Statement Files (IN)* and *Prepare
Payment Files (OUT)* without an exchange folder process only the exchange
folders the user sees; an exchange folder of other companies is refused.
These dialogs check the rights themselves, because the client runs them
without the access check of the server.
A user with the mark *Administrator* (German *Administrator*, in the form
of the user) may use all functions of the module without any of these
groups, but only for the exchange folders, files and runs of the user's
companies.
Nobody, also not the administrator, deletes an exchange folder, a run or
a statement or payment file.

Runs and open errors
====================

Every function writes a run in *Financial › Banking › Banking Runs* (German
*Rechnungswesen › Banking › Banking-Läufe*): one run per exchange folder and
direction, with trigger, user, start, end, result, counters and every step.
The states of a run are *Running* (German *Läuft*), *Done* (German
*Erledigt*), *With Errors* (German *Mit Fehlern*), *Refused* (German
*Abgewiesen*: another run of the same exchange folder and direction was
working) and *Aborted* (German *Abgebrochen*).
Runs are never changed afterwards and never deleted.

The tab *Open Errors* (German *Offene Fehler*) lists the runs *With
Errors* or *Aborted* that nobody has acknowledged and that are not followed
by a later finished run of the same exchange folder, direction and
function.
Look at the steps, resolve the cause (see :doc:`troubleshooting`) and
either let the next run finish without error or press *Acknowledge*
(German *Quittieren*) with a note.
Acknowledging records only date, user and note; it changes neither the
run nor a statement or payment file.
The state of the statement and payment files stays the working state.

XSD check
=========

Optionally the module checks statement and payment files against XSD files
(ISO 20022 or the schemas of the German banking industry, e.g.
``*_GBIC_5``) that the server administrator puts into the folder of the
option ``xsd_dir``.
The folder has nothing to do with the exchange folders and may lie
elsewhere; the banking software does not use it.
The check only reads.
A file without a schema for its namespace is *Not Checked*; a file that
passes none of the schemas of its namespace gets the mark *Deviation* and
is held until a user decides, see :doc:`statements` and :doc:`payments`.
Put into the folder the schemas of the versions that are really used: the
payment journals of Tryton 8.2 create pain.001.001.03, pain.001.001.05,
pain.001.001.09, pain.001.003.03, pain.008.001.02, pain.008.001.04,
pain.008.001.08 or pain.008.003.02.
*Check Folders* shows the number of schemas and the namespaces found.

Banking software
================

The banking software is set up on its own side; this documentation only
gives general hints.

* Statements: let the banking software export the statements after
  fetching them unencrypted into the folder that is ``IN_CAMT`` for
  Tryton.
  If it stores intraday statements as camt.052, switch on *Intraday
  (camt.052)* at the exchange folder.
* Payments: let the banking software scan ``OUT_PAIN``.
  It turns each file into a new order that must be authorized and sent
  there; Tryton sends nothing to the bank.
* If the banking software deletes the picked up files, set *Banking
  Software Deletes Picked up Files* at the exchange folder; otherwise the
  payment users confirm the pickup by hand.
