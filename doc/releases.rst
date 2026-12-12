.. _releases-index:

=============
Release notes
=============

8.2.0
=====

Port to Tryton 8.2.

* Tryton 8.2 (``trytond >=8.2, <8.3``); the module works as in 8.0.0.
* The payment journals of Tryton 8.2 also offer pain.001.001.09 and
  pain.008.001.08; the module transports them like the other versions.
* A user with the mark *Administrator* may use all functions of the module
  without groups, only for the user's companies; nobody deletes.
* Companies at the scheduled actions select the exchange folders (when the
  method is chosen, the standard fills in all companies).
* An error of the standard while reading a statement file keeps the kind
  of the error (e.g. ``KeyError``) in the message of the entry.
* *Run Banking Exchange*, *Fetch Statement Files (IN)* and *Prepare Payment
  Files (OUT)* check the rights of the user themselves.

8.0.0
=====

First version, for Tryton 8.0.

* Exchange folders with folders relative to one root of the server,
  for one or more companies, optionally limited to bank accounts;
  *Check Folders*; archive, reactivate and copy instead of delete.
* Statement files (IN): fetch, check, assign, import with the standard
  wizard *Import Statement*, archive; duplicate check by content and by
  statement features; verified move into the archive or error folder.
* Payment files (OUT): prepare and check the waiting SEPA messages, export
  exactly their bytes through a staging folder into ``OUT_PAIN``, check or
  confirm the pickup, archive; never exported twice.
* Scheduled actions *Process Statements from the Banking Software (camt)* and
  *Process Payments for the Banking Software (pain)* (installed inactive), the
  menu entry *Run Banking Exchange*, notifications of the events.
* Run log *Banking Runs* with open errors and acknowledgment.
* Optional XSD check against the files of the option ``xsd_dir``; ZIP
  files are not processed.
* German translation.
