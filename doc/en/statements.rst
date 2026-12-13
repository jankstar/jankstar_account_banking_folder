##########
Statements
##########

This section is for the users of the statement function (group
*Statement*): it follows a statement file from the banking software up to the posted statement in Tryton.

The way of a statement file
===========================

#. The bank sends the statements to the banking software; the banking software
   exports them as camt files into the statement folder ``IN_CAMT``.
#. *Financial › Banking › Fetch Statement Files (IN)* (German *Rechnungswesen
   › Banking › Auszugsdateien abrufen (IN)*), or the scheduled action, finds
   the new files and creates one entry per file in *Financial › Banking ›
   Statement Files (IN)* (German *Rechnungswesen › Banking ›
   Auszugsdateien (IN)*); it checks and assigns them at once.
#. *Import* (German *Importieren*) gives exactly the bytes of the file to
   the standard wizard *Import Statement*; the statements are created as
   drafts in the statement journal of the bank account.
   After the import the file is moved into the statement archive folder.
#. The statements are checked and posted in the Tryton standard, *Financial ›
   Statements › Statements* (German *Rechnungswesen › Auszüge › Auszüge*),
   with *Validate* (German *Prüfen*) and *Post* (German *Festschreiben*).
   With *Apply Statement Rules* set at the exchange folder, the rules of
   the module *Account Statement Rule* match the lines with open items
   right after the import
   (this step is not part of the module but of the standard; see
   :doc:`account_statement_rule:index`).

The fetch is done for one exchange folder (or for all, when you leave the
field *Exchange Folder* empty); press *Fetch* (German *Abrufen*).

The list
========

The list *Statement Files (IN)* has these tabs:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Tab
     - Entries
   * - *Open* (German *Offen*)
     - *New* and *Checked*
   * - *Ready to Import* (German *Bereit zum Import*)
     - *Ready to Import*
   * - *To Review* (German *Zu prüfen*)
     - *Ignored*, *Duplicate*, *Error*, *Discarded* and *Checked* with an
       XSD deviation; rows with errors are red, the others yellow
   * - *Imported* (German *Importiert*)
     - *Imported*
   * - *Archived* (German *Archiviert*)
     - *Archived*
   * - *All* (German *Alle*)
     - all entries

Each entry shows the file, the exchange folder, the company, the
accounts, the number of statements and entries, the state, the last
*Message*, the time collected and imported, optionally the *XSD* mark.
The form shows the statements created, the file data (SHA-256, size,
paths), the dates and the runs.
The *Processing State* tells whether its statements are *Open* (German
*Offen*),
*Partially Posted* (German *Teilweise verbucht*: at least one statement is
validated or posted) or *Completed* (German *Abgeschlossen*: all posted);
cancelled statements do not count.

A user sees only the entries of their companies: before the assignment the
companies of the exchange folder, afterwards the company found.

States and functions
====================

.. figure:: ../images/statement_states.svg
   :alt: New, Checked, Ready to Import, Imported, Archived; Ignored,
         Duplicate, Error and Discarded in the tab To Review; the functions
         are the arrows.
   :width: 100%

   States of a statement file

The states are *New* (German *Neu*), *Checked* (German *Geprüft*), *Ready
to Import* (German *Bereit zum Import*), *Imported* (German *Importiert*),
*Archived* (German *Archiviert*) and besides *Ignored* (German
*Ignoriert*), *Duplicate* (German *Duplikat*), *Error* (German *Fehler*)
and *Discarded* (German *Verworfen*).

.. list-table:: Transitions of a statement file
   :header-rows: 1
   :widths: 22 28 50

   * - From
     - Function
     - To
   * - –
     - *Fetch Statement Files (IN)*
     - *New* (then *Check* and *Assign* in the same run)
   * - *New*
     - *Check* (German *Prüfen*)
     - *Checked*; *Ignored* (format not activated), *Duplicate*, *Error*;
       stays *New* when the file is not ready yet
   * - *Checked*
     - *Assign* (German *Zuordnen*)
     - *Ready to Import*; *Duplicate*, *Error*
   * - *Ready to Import*
     - *Import* (German *Importieren*)
     - *Imported*; *Duplicate*, *Error*
   * - *Imported*
     - *Archive* (German *Archivieren*), by hand or by the scheduled action
       after the days until archiving
     - *Archived* (only the state; the file is already in the archive
       folder)
   * - *Ignored*, *Duplicate*, *Error*, *Discarded*
     - *Archive*, by hand only, with confirmation
     - *Archived*; the file is moved into the archive folder (*Ignored*) or
       the error folder (the others)
   * - *Checked*, *Ready to Import*, *Error*
     - *Discard* (German *Verwerfen*), with a reason
     - *Discarded*
   * - *Error*, *Ignored*, *Discarded*
     - *Reprocess* (German *Erneut verarbeiten*); a reason is needed for
       *Discarded*
     - *New*, after an error in *Assign* *Checked*; then checked and
       assigned again
   * - *Checked* with an XSD deviation
     - *Reprocess*, without reason
     - *New*; checked against the current XSD folder, then assigned when no
       deviation remains
   * - *New*, *Checked*, *Ready to Import*
     - *Continue* (German *Weiter*)
     - each entry in one go up to *Imported* or the first error or "not
       ready"
   * - *Checked* with an XSD deviation
     - *Continue despite XSD Deviation* (German *Weiter trotz
       XSD-Abweichung*), with confirmation
     - assigned and imported like *Continue*

The buttons are in the form and, for several selected entries, in the
action menu of the list.
A *Duplicate* is never imported and cannot be reprocessed; it is only
archived.

Check
-----

A file is ready when it is not empty, older than the *Minimum Age* of the
exchange folder, unchanged between two measurements 2 seconds apart,
not opened by another program and well-formed XML.
A file that is not ready stays *New* with the reason in *Message*
("not ready: …"); the next run checks it again.
A file that is not well-formed is an error after one hour.
The format is taken from the file (camt.052, camt.053 or camt.054, any
version); a format not activated at the exchange folder gives *Ignored*.

ZIP files are not processed: a file that is a ZIP archive becomes *Error*
"ZIP is not supported, please unpack it and put the XML files one by one"
without being opened.
Archive it and put the unpacked XML files into ``IN_CAMT``.

Assign
------

Each statement of the file is assigned by its IBAN to the statement journal
of a company of the exchange folder.
All statements of a file must belong to one company, and to the bank
accounts of the exchange folder if it has any.
A statement journal is needed for every account; without one the entry is
an *Error*.

Duplicates
----------

A file is a *Duplicate*

* when a file with the same content (SHA-256) of the same exchange
  folder was imported already (also when it was archived afterwards) or
  is still in work as an earlier entry; files with *Error*, *Discarded*,
  *Ignored* or *Duplicate* do not count, so a corrected file can be
  delivered again;
* when a statement with entries was already imported for the same IBAN
  (not cancelled), with the same features chosen at the exchange folder:
  *Statement ID*, *Electronic Sequence Number*, *To Date*.
  Statements imported by hand with the standard wizard are found as well.

.. important::
  A duplicate feature that is chosen at the exchange folder but missing in
  the file gives an *Error*.

Automatic import
----------------

The scheduled action *Process Statements from the Banking Software (camt)*
fetches, checks and assigns the files.
The job imports them only when the exchange folder has the mark *Import
Automatically*; otherwise the entries wait in *Ready to Import* and a
notification "to import: N" asks to import them by hand.
Imported entries are archived after the *Days until Archiving*.
Problem files are never archived automatically.

XSD deviation
-------------

When the administrator has provided XSD files, *Check* also checks the file
against the schemas of its namespace.
The column *XSD* shows *Not Checked* (German *Nicht
geprüft*), *Valid* (German *Gültig*) or *Deviation* (German *Abweichung*);
the form shows the schema and the messages in the group *XSD Check*
(German *XSD-Prüfung*).
The messages of the schema check come from the XML library and are in
English.

An entry with a deviation stays *Checked* and is listed in *To Review*.
It is neither assigned nor imported automatically; *Assign*, *Import* and
*Continue* are hidden.
Decide:

* the file is acceptable: *Continue despite XSD Deviation*;
* the XSD files were wrong or have been replaced: *Reprocess* checks the
  file against the current XSD folder;
* the file is wrong: *Discard* and ask the bank or the banking software
  support for a correct
  file.

Folders
=======

A file leaves ``IN_CAMT`` only after a successful import (into the archive
folder) or by *Archive* by hand (problem files).
Tryton copies it under a temporary name, verifies the copy and removes the
original only when it was not changed in between; an existing name in the
target folder gets a counter (``name_1.xml``).
Files with *Ignored*, *Duplicate*, *Error* or *Discarded* stay in
``IN_CAMT`` until they are archived; look at them in the statement error
folder afterwards.

The statement
=============

The statements created by the module are ordinary statements of the
standard, in the state *Draft* (German *Entwurf*).
The tab *Other Info* (German *Sonstiges*) of the statement shows the *Statement
File* (German *Auszugsdatei*), the *camt Account Number*,
the *Electronic Sequence Number*, the *camt To Date* and the *camt Message
ID*.
Check the statement, complete the lines that the rules did not match, and
post it.
The payments exported to the banking software are set to *Succeeded* (German
*Erfolgreich*) or *Failed* (German *Fehlgeschlagen*) by the standard when the
statement is validated, or by hand (see :doc:`payments`).
