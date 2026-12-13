######################
Account Banking Folder
######################

.. rubric:: Introduction

The *Account Banking Folder* module exchanges bank files between Tryton and
a banking software through shared folders. It supports the management of
the files.
The processing uses the Tryton standard modules *Account Statement* and
*Account Payment*.
So the module does not process the bank files themselves, it only
transports them between Tryton and the banking software.

The banking software must be able to process files through shared folders
(e.g. SFirm, StarMoney Business).
The banking software either provides these files for Tryton (statements)
or processes files of Tryton (payment files). The authorization and the
transmission of the files to the bank are done only by the banking
software.
So authentication, encryption and communication with the bank are done
only by the banking software.

Supported folder structure:

* **IN** – bank statements (camt.053, optionally camt.052 and camt.054)
  that the banking software exports into the statement folder ``IN_CAMT``
  are fetched, checked and imported as statements of Tryton;
* **OUT** – SEPA messages of Tryton (pain.001 credit transfers, pain.008
  direct debits) are exported into the payment folder ``OUT_PAIN``, where
  the banking software reads them.

The user authorizes and sends or receives the bank data to or from the
bank only through the banking software.

IN and OUT are seen from Tryton, like the names of the folders.
The banking software speaks the other way round: it *exports* the statements
and *reads* the payment files.

This module works only with a banking software that exchanges the files
through shared folders.
The banking software must be operated separately by the user.

This module was developed with the support of Claude Code – all
requirements, specifications, tests, corrections and optimizations were
done by developers.

This program comes with absolutely no warranty.
For details see the GNU General Public License, version 3 or later.

.. rubric:: What the module does not do

The module only transports files.
It never creates or changes a bank file, neither a statement nor a payment
file:

* statements are read only by the standard wizard *Import Statement*
  (German *Kontoauszug importieren*); checking and posting the statements is
  done in the standard;
* payment files are the SEPA messages of the standard, in the format chosen
  on the payment journal; the file in ``OUT_PAIN`` holds exactly the bytes
  of the message; the module only chooses the file name;
* matching the statement lines with open items is done by the standard
  module *Account Statement Rule*, when it is activated.

The module does not set up the banking software and does not receive status
reports of the bank (pain.002).

.. rubric:: How to read this documentation

Each page addresses one role.
Names of menu entries, buttons and states are written as in the English
user interface; at the first mention the German label follows in
parentheses.

* :doc:`administration` – for the accounting administration: server
  options, folders, exchange folders, scheduled actions, rights.
* :doc:`statements` – for the statement users: statement files from the
  banking software up to the posted statement.
* :doc:`payments` – for the payment users: from the payment group to the
  file that the banking software sends.
* :doc:`notifications` – what a notification means and what to do.
* :doc:`troubleshooting` – typical messages and how to resolve them.
* :doc:`configuration` – technical reference of the server options and the
  behavior of the functions.
* :doc:`releases` – changes of the versions.

.. toctree::
   :maxdepth: 2

   administration
   statements
   payments
   notifications
   troubleshooting
   configuration
   releases
