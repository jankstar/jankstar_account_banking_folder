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
When it is off, *Check Directories*, the import of the statements and the
submission of the payments are refused with a message; the exchange
directories in the database stay visible and can be changed.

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
* the folders of Tryton only: statement archive, statement errors, payment
  staging (on the same share as ``OUT_PAIN``) and, optionally, payment
  archive.

No folder may be the same as another or lie inside another, within one
exchange directory and over all active exchange directories.
The user of the Tryton server needs the right to read and write
``IN_CAMT`` and to write the other folders.
*Check Directories* checks these points without writing a file.
