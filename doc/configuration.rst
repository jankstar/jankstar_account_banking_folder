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
The button *Check Directories* is hidden, the exchange directory shows the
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
