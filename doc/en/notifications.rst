#############
Notifications
#############

The module notifies when something has happened or when the user must act.
Without such an event there is no notification; the run in *Financial ›
Banking › Banking Runs* is always the record.

Who receives notifications
==========================

* Scheduled actions: the users who subscribed to *Process Statements from
  the Banking Software (camt)* or *Process Payments for the Banking Software
  (pain)* in their preferences (field *Notifications*, German
  *Benachrichtigungen*) and who belong to a company of the exchange folder.
* *Run Once* of a scheduled action, *Run Banking Exchange* and the functions
  of the lists: the user who started them.
* *Check Folders* shows its result in a dialog, not as a notification.

The title is *Statement Files (IN)* (German *Auszugsdateien
(IN)*) or *Payment Files (OUT)* (German *Zahlungsdateien
(OUT)*).
The text names the exchange folder (for the scheduled actions) and
counts the events, e.g.::

   Directory 1: new: 2, imported: 2 – please check and post the statements

Only counts other than 0 are shown.
A notification links the entries concerned, in the order errors, action
needed (including XSD deviations), new, imported or exported.
It is written in the language of the recipient.

Each event is notified once, in the run in which an entry reaches its
state: an entry that stays *Ready to Import* or *Ready to Export* is not
notified again at the next tick.
An entry that is new and imported or exported in the same run is not an
action needed.

What the notifications mean
===========================

.. list-table:: Statement files (IN)
   :header-rows: 1
   :widths: 30 10 30 30

   * - Text
     - Icon
     - Meaning
     - What to do
   * - new: N (German *neu: N*)
     - info
     - N statement files were fetched from ``IN_CAMT``
     - nothing; they are processed further
   * - imported: N – please check and post the statements (German
       *importiert: N – bitte Kontoauszug prüfen und buchen*)
     - info
     - N files were imported; their statements are drafts
     - check and post the statements in *Financial › Statements ›
       Statements*
   * - to import: N (German *zu importieren: N*)
     - warning
     - N files are *Ready to Import*; the exchange folder does not
       import automatically
     - import them in *Statement Files (IN)*, tab *Ready to Import*
   * - XSD deviation: N (German *XSD-Abweichung: N*)
     - warning
     - N files are *Checked* but pass none of the XSD files of their
       namespace
     - look at *XSD Messages*; *Continue despite XSD Deviation*,
       *Reprocess* after replacing the XSD files, or *Discard*
   * - duplicates: N (German *Duplikate: N*)
     - warning
     - N files were already imported (same content or same statement)
     - check that nothing is missing; *Archive* the duplicates
   * - errors: N (German *Fehler: N*)
     - warning
     - N files have an error, or an exchange folder could not be
       processed
     - read *Message* of the entry and the steps of the run, resolve the
       cause (see :doc:`troubleshooting`), *Reprocess*
   * - refused: N (German *abgewiesen: N*)
     - warning
     - only by hand: another run was processing the same exchange folder
     - wait for the other run, then start again

.. list-table:: Payment files (OUT)
   :header-rows: 1
   :widths: 30 10 30 30

   * - Text
     - Icon
     - Meaning
     - What to do
   * - new: N (German *neu: N*)
     - info
     - N waiting SEPA messages were prepared
     - nothing; they are processed further
   * - exported: N – please authorize and send them in the banking software
       (German *exportiert: N – bitte in der Banking-Software autorisieren und
       senden*)
     - info
     - N files are in ``OUT_PAIN``; always notified, because the banking
       software needs an authorization for each of them
     - authorize and send the transfer orders in the banking software
   * - to export: N (German *zu exportieren: N*)
     - warning
     - N files are *Ready to Export*; the exchange folder does not export
       automatically
     - export them in *Payment Files (OUT)*, tab *Ready to Export*
   * - not picked up: N (German *nicht abgeholt: N*)
     - warning
     - N exported files are still in ``OUT_PAIN`` after the days until the
       pickup warning
     - look in the banking software whether the folder ``OUT_PAIN`` is
       scanned
   * - XSD deviation: N (German *XSD-Abweichung: N*)
     - warning
     - N files are *Ready to Export* but pass none of the XSD files of their
       namespace
     - look at *XSD Messages*; *Export despite XSD Deviation*, *Reprocess*
       after replacing the XSD files, or *Discard*
   * - duplicates: N (German *Duplikate: N*)
     - warning
     - N SEPA messages or payments were already exported
     - check the payment group; *Archive* the duplicates
   * - errors: N (German *Fehler: N*)
     - warning
     - N files have an error, or an exchange folder could not be
       processed
     - read *Message* and the steps of the run (see :doc:`troubleshooting`)
   * - refused: N (German *abgewiesen: N*)
     - warning
     - only by hand: another run was processing the same exchange folder
     - wait for the other run, then start again

The icon is a warning as soon as one part asks for action; otherwise it is
an information.
A file *Checked* or *Ready to Export* without a schema for its namespace is
*Not Checked*; this is noted in the run but not notified.
