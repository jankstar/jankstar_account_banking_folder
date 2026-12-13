##############
Administration
##############

Diese Seite richtet sich an die Buchhaltungsadministration: Sie richtet den
Austausch mit der Banking-Software einmal ein und überwacht ihn danach.
Die technischen Einzelheiten der Serveroptionen stehen in
:doc:`configuration`.



Überblick
=========

.. figure:: ../images/folders.svg
   :alt: Die Bank tauscht Dateien nur mit der Banking-Software aus. Die
         Banking-Software exportiert die Kontoauszüge nach IN_CAMT und
         durchsucht OUT_PAIN; Tryton ruft die Kontoauszüge ab und importiert
         sie, verschiebt sie in seinen Archiv- oder Fehlerordner, schreibt
         Zahlungsdateien in seinen Zwischenordner und benennt sie nach
         OUT_PAIN um.
   :width: 100%

   Ordner eines Austauschverzeichnisses

.. list-table:: Wer welchen Ordner schreibt und liest
   :header-rows: 1
   :widths: 25 20 25 30

   * - Ordner
     - Geschrieben von
     - Gelesen oder verschoben von
     - Inhalt
   * - Eingang Kontoauszüge (``IN_CAMT``)
     - Banking-Software (Export der Kontoauszüge)
     - Tryton (*Auszugsdateien abrufen (IN)*, *Importieren*)
     - camt.053, wahlweise camt.052 und camt.054
   * - Archivordner Kontoauszüge
     - Tryton
     - –
     - importierte und ignorierte Auszugsdateien
   * - Fehlerordner Kontoauszüge
     - Tryton (nur mit *Archivieren* von Hand)
     - die Anwender der Kontoauszüge
     - Duplikate, fehlerhafte Dateien, verworfene Dateien
   * - Zwischenordner Zahlungen (Staging)
     - Tryton (*Exportieren*)
     - Tryton (Umbenennen nach ``OUT_PAIN`` nach dem Commit)
     - Zahlungsdateien, bevor sie nach ``OUT_PAIN`` gelangen
   * - Ausgang Zahlungen (``OUT_PAIN``)
     - Tryton (nur durch Umbenennen aus dem Zwischenordner)
     - Banking-Software (Durchsuchen des Ordners); die Datei bleibt oder die
       Banking-Software löscht sie
     - pain.001, pain.008

Die Banking-Software sieht nur ``IN_CAMT`` und ``OUT_PAIN``; die drei anderen
Ordner gehören Tryton.
Tryton überschreibt oder löscht nie eine Datei in diesen Ordnern, außer der
eigenen Datei im Zwischenordner nach einem gescheiterten Export und dem
Original in ``IN_CAMT`` nach einer geprüften Kopie ins Archiv.
Sobald eine Zahlungsdatei in ``OUT_PAIN`` liegt, fasst Tryton sie nicht mehr
an.

Serverkonfiguration
===================

Die Serveradministration setzt drei Optionen im Abschnitt
``[account_banking_folder]`` der ``trytond.conf`` (siehe
:doc:`configuration`):

* ``roots`` – die Wurzel der freigegebenen Ordner aus Sicht des
  Tryton-Servers, z. B. ``/mnt/FiBu_Banking``; alle Ordner der
  Austauschverzeichnisse sind relativ dazu;
* ``exchange`` – der Dateiaustausch wird ein (True) oder aus (False) geschaltet; lassen Sie ihn auf
  Testsystemen und auf Kopien der Produktivdatenbank aus;
* ``xsd_dir`` – optionaler Ordner mit XSD-Dateien für eine Schemaprüfung,
  siehe `XSD-Prüfung`_.

Ohne gültige Wurzel oder mit ausgeschaltetem ``exchange`` ist das Modul im
*Anzeigemodus*: Keine Funktion läuft, keine Datei wird gelesen oder
geschrieben und kein Lauf wird aufgezeichnet.
Die Austauschverzeichnisse zeigen den Grund im Feld *Anzeigemodus*
(englisch *Display Mode*) und bleiben bearbeitbar.
Starten Sie den Server nach einer Änderung der Optionen neu.

Ordner
======

Tryton legt nie einen Ordner an und löscht keinen.
Legen Sie alle Ordner eines Austauschverzeichnisses vorher 
unterhalb der Wurzel an:

* für Kontoauszüge: den Eingang Kontoauszüge (``IN_CAMT``), den Archivordner
  Kontoauszüge und den Fehlerordner Kontoauszüge;
* für Zahlungen: den Ausgang Zahlungen (``OUT_PAIN``) und den Zwischenordner
  Zahlungen auf derselben Freigabe wie ``OUT_PAIN`` (ein Umbenennen gelingt
  nur innerhalb einer Freigabe).

Kein Ordner darf in oder über einem anderen liegen.
Die Verzeichnisse sollten auf einem Gerät liegen, damit der Export nach ``OUT_PAIN`` mit *Umbenennen* in einem Schritt funktioniert.
Der Benutzer des Tryton-Servers braucht das Recht, ``IN_CAMT`` zu lesen und
zu schreiben und die anderen Ordner zu schreiben.

Austauschverzeichnisse
======================

Ein Austauschverzeichnis ist ein Satz von Ordnern für ein oder mehrere
Unternehmen.
Es wird gepflegt unter *Rechnungswesen › Einstellungen › Banking ›
Austauschverzeichnisse* (englisch *Financial › Configuration › Banking ›
Exchange Folders*).

Kopf
   *Name*; *Unternehmen* (englisch *Companies*), für die das
   Austauschverzeichnis arbeitet; wahlweise *Bankkonten* (englisch *Bank
   Accounts*), um es auf einige Bankkonten dieser Unternehmen zu
   beschränken; die *Wurzel* und der *Dateiaustausch* des Servers zur
   Information.

Reiter *Kontoauszüge (camt)*
   *Kontoauszüge importieren* (englisch *Import Statements*) schaltet die
   Richtung ein; die Ordner; das *Dateimuster* (z. B. ``*.xml``, mehrere
   Muster durch Leerzeichen getrennt); die zu verarbeitenden Formate:
   *Kontoauszug (camt.053)* (englisch *Statement (camt.053)*),
   *Vormerkposten (camt.052)* (englisch *Intraday (camt.052)*) und
   *Sammlerauflösung (camt.054)* (englisch *Debit/Credit Notification
   (camt.054)*); das *Mindestalter* einer Datei in Sekunden (Vorgabe 30):
   Eine jüngere Datei wird noch nicht verarbeitet, weil die Banking-Software
   sie möglicherweise noch schreibt (siehe *Prüfen* im Kapitel zu den
   Kontoauszügen); *Automatisch
   importieren* (englisch *Import Automatically*); *Tage bis zum
   Archivieren*; *Kontoauszugsregeln anwenden*; die Merkmale der
   Duplikatprüfung (*Auszugs-ID*, *Elektronische Auszugsnummer*,
   *Bis-Datum*, mindestens eines).

Reiter *Zahlungen (pain)*
   *Zahlungen exportieren* (englisch *Export Payments*) schaltet die Richtung
   ein; der Ausgang Zahlungen und der *Zwischenordner Zahlungen (Staging)*
   (englisch *Payment Staging Folder*); *Export ab* (englisch *Export
   Since*): Es werden nur SEPA-Nachrichten übernommen, die ab diesem
   Zeitpunkt erstellt wurden; *Automatisch exportieren* (englisch *Export
   Automatically*); *Banking-Software löscht übernommene Dateien* (englisch
   *Banking Software Deletes Picked up Files*); *Frist für die Abholung
   (Tage)* und *Tage bis zum Archivieren*.
   Setzen Sie *Banking-Software löscht übernommene Dateien* nur, wenn die
   Banking-Software die Dateien in ``OUT_PAIN`` nach dem Lesen wirklich
   löscht; dann erkennt *Abholung prüfen* die Abholung an der fehlenden
   Datei.
   Andernfalls lassen Sie es aus: Die Anwender der Zahlungen bestätigen die
   Abholung von Hand, und ``OUT_PAIN`` wächst immer weiter, weil Tryton nie
   eine exportierte Datei löscht; die Administration räumt den Ordner auf
   (siehe *Dateien in OUT_PAIN* in :doc:`payments`).

Reiter *Archiv*
   Datum, Benutzer und Grund der Archivierung.

Die fünf Ordnerfelder bieten eine Werthilfe: Während der Eingabe schlägt der
Client die vorhandenen Unterordner unterhalb der Wurzel vor, eine Ebene nach
der anderen.
Die Werthilfe liest nur die Ordnerliste und legt nichts an; sie braucht den
eingeschalteten Dateiaustausch, eine gültige Wurzel und das Schreibrecht
auf die Austauschverzeichnisse, sonst schlägt sie nichts vor.

Mindestens eine Richtung muss eingeschaltet sein.
Die Regeln beim Speichern:

* ein Unternehmen hat höchstens ein aktives Austauschverzeichnis ohne
  Bankkonten;
* ein Bankkonto steht in höchstens einem aktiven Austauschverzeichnis, und
  es muss einem der Unternehmen gehören;
* nur ein Benutzer, der allen Unternehmen des Austauschverzeichnisses
  angehört, kann es ändern.

Welches Austauschverzeichnis für eine Zahlung zuständig ist: das aktive mit
*Zahlungen exportieren* und dem Unternehmen der SEPA-Nachricht, das das
Bankkonto des Zahlungsjournals enthält; sonst das des Unternehmens ohne
Bankkonten.
Kontoauszüge werden über ihre IBAN dem Kontoauszugsjournal eines
Unternehmens des Austauschverzeichnisses zugeordnet.

Beispiel: Die Unternehmen *Company 1* und *Company 2* teilen sich ein
Austauschverzeichnis ohne Bankkonten, mit den Ordnern ``company1/IN_CAMT``,
``company1/IN_ARCHIVE``, ``company1/IN_ERROR``, ``company1/OUT_PAIN`` und
``company1/OUT_STAGING`` unterhalb der Wurzel.

Verzeichnisse prüfen
--------------------

Die Schaltfläche *Verzeichnisse prüfen* (englisch *Check Folders*) prüft für
die markierten Austauschverzeichnisse, ob jeder Ordner vorhanden ist, 
die nötigen Rechte hat und unterhalb der Wurzel liegt und ob der
Zwischenordner auf derselben Freigabe wie ``OUT_PAIN`` liegt.
Diese Funktion legt nichts an, schreibt, liest und löscht nichts und schaut nicht in
die Ordner hinein.
Das Ergebnis erscheint in einem Dialog, ein Absatz je Austauschverzeichnis
und am Ende der Absatz *XSD-Prüfung*; jedes *Verzeichnisse prüfen* erhält
einen Banking-Lauf (Protokoll).
Verwenden Sie die Funktion nach jeder Änderung der Ordner und vor dem Aktivieren der
Zeitplan-Aktionen.

Archivieren, reaktivieren, kopieren
-----------------------------------

Austauschverzeichnisse werden nie gelöscht.
*Archivieren* (englisch *Archive*) fragt nach einem Grund und einer
Bestätigung; ein archiviertes Austauschverzeichnis wird nicht mehr verarbeitet,
und seine Ordner sind für ein anderes Austauschverzeichnis frei.
*Reaktivieren* (englisch *Reactivate*) prüft die Regeln erneut und macht es
aktiv.
Die Historie aller Änderungen bleibt erhalten.

Zeitplan-Aktionen
=================

Das Modul installiert zwei Zeitplan-Aktionen unter *Verwaltung › Zeitplaner
› Aktionen* (englisch *Administration › Scheduler › Actions*), **inaktiv**,
alle 15 Minuten, ohne Unternehmen:

* *Kontoauszüge aus der Banking-Software verarbeiten (camt)* (englisch
  *Process Statements from the Banking Software (camt)*): ruft die
  Auszugsdateien ab, prüft sie und ordnet sie zu, importiert sie, wenn das
  Austauschverzeichnis *Automatisch importieren* hat, archiviert importierte
  Einträge nach den angegebenen Tagen bis zum Archivieren;
* *Zahlungen für die Banking-Software verarbeiten (pain)* (englisch *Process
  Payments for the Banking Software (pain)*): stellt die Zahlungsdateien
  bereit und prüft sie, exportiert sie, wenn das Austauschverzeichnis
  *Automatisch exportieren* hat, prüft die Abholung, wenn *Banking-Software
  löscht übernommene Dateien* gesetzt ist, archiviert abgeholte Einträge nach
  den Tagen bis zum Archivieren.

Aktivieren Sie die Aktionen, nachdem die Austauschverzeichnisse geprüft sind und
``exchange`` eingeschaltet ist.
Wird in einer Zeitplan-Aktion ein Unternehmen angegeben, werden die Austauschverzeichnisse 
dieses Unternehmens verarbeitet. Bleibt die Zuordnung eines Unternehmens leer, werden alle 
Austauschverzeichnisse verarbeitet.

Ein Update des Moduls behält die Einstellungen der Zeitplan-Aktionen.

Der Menüeintrag *Rechnungswesen › Banking › Banking-Austausch ausführen*
(englisch *Financial › Banking › Run Banking Exchange*) führt manuell 
die Zeitplan-Aktionen aus, jedoch nur für die Austauschverzeichnisse der
Unternehmen des Benutzers und nur für die Richtungen, die der Benutzer
berechtigt ist.

Benachrichtigungen der Zeitplan-Aktionen gehen an die Benutzer, die sie
abonniert haben: Jeder Benutzer wählt sie in den Einstellungen, Feld
*Benachrichtigungen* (englisch *Notifications*), und erhält sie nur für
Austauschverzeichnisse seiner Unternehmen.
Siehe :doc:`notifications`.

Sprache der Läufe (Protokolle)
==============================

Läufe (Protokolle) und die Meldungen der Einträge werden als Text gespeichert.
Ein Lauf einer Zeitplan-Aktion schreibt in der Sprache des Unternehmens des
Austauschverzeichnisses, d. h. im Feld *Sprache* (englisch *Language*) der
Partei des Unternehmens. 
Setzen Sie *Deutsch* an der Partei des Unternehmens, um deutsche Läufe (Protokolle) zu
erhalten.
Ein von Hand gestarteter Lauf verwendet die Sprache des Benutzers;
Benachrichtigungen verwenden die Sprache jedes Empfängers.

Rechte
======

Das Modul hat keine eigenen Gruppen; es verwendet die des Standards:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Gruppe
     - Zugriff
   * - *Buchhaltung Administration* (englisch *Accounting Administration*)
     - alles: Austauschverzeichnisse, *Verzeichnisse prüfen*,
       *Archivieren*, *Reaktivieren*, Auszugs- und Zahlungsdateien, Läufe,
       *Quittieren* aller Läufe
   * - *Kontoauszug* (englisch *Statement*)
     - Auszugsdateien und ihre Funktionen, *Auszugsdateien abrufen (IN)*,
       Läufe, *Quittieren* der Läufe der Kontoauszüge; liest die
       Austauschverzeichnisse
   * - *Zahlung* (englisch *Payment*)
     - Zahlungsdateien und ihre Funktionen, *Zahlungsdateien bereitstellen
       (OUT)*, Läufe, *Quittieren* der Läufe der Zahlungen; liest die
       Austauschverzeichnisse
   * - *Rechnungswesen* (englisch *Accounting*) allein
     - nichts vom Modul

Anwender mit Berechtigung für Kontoauszüge (camt) sehen die Zahlungsdateien (pain) nicht, 
und Anwender der Berechtigung für Zahlungen sehen die Auszugsdateien nicht.

Das Menü *Rechnungswesen* des Standards wird nur den Gruppen
*Rechnungswesen* und *Buchhaltung Administration* angezeigt: Geben Sie den
Anwendern der Kontoauszüge und der Zahlungen zusätzlich die Gruppe
*Rechnungswesen*, sonst sehen sie *Rechnungswesen › Banking* nicht.
Benutzer sehen nur die Einträge und Läufe ihrer Unternehmen.
Dasselbe gilt für die Dialoge: *Banking-Austausch ausführen* führt nur die
Richtungen der Gruppen des Benutzers aus; *Auszugsdateien abrufen (IN)* und
*Zahlungsdateien bereitstellen (OUT)* verarbeiten ohne Austauschverzeichnis
nur die Austauschverzeichnisse, die der Benutzer sieht; ein
Austauschverzeichnis anderer Unternehmen wird abgewiesen.
Diese Dialoge prüfen die Rechte selbst, weil der Client sie ohne die
Zugriffsprüfung des Servers ausführt.

Ein Benutzer mit dem Kennzeichen *Administrator* (englisch *Administrator*,
im Formular des Benutzers) darf alle Funktionen des Moduls ohne eine dieser
Gruppen verwenden, aber nur für die Austauschverzeichnisse, Dateien und
Läufe (Protokolle) seiner Unternehmen.
Niemand, auch nicht der Administrator, löscht ein Austauschverzeichnis,
einen Lauf oder eine Auszugs- oder Zahlungsdatei. So eine Funktion ist nicht implementiert.

Läufe (Protokolle) und offene Fehler
====================================

Jede Funktion schreibt einen Lauf unter *Rechnungswesen › Banking ›
Banking-Läufe* (englisch *Financial › Banking › Banking Runs*): einen Lauf
je Austauschverzeichnis und Richtung, mit Auslöser, Benutzer, Beginn, Ende,
Ergebnis, Zählern und jedem Schritt.
Die Status eines Laufs sind *Läuft* (englisch *Running*), *Erledigt*
(englisch *Done*), *Mit Fehlern* (englisch *With Errors*), *Abgewiesen*
(englisch *Refused*: Ein anderer Lauf desselben Austauschverzeichnisses und
derselben Richtung arbeitete gerade) und *Abgebrochen* (englisch *Aborted*).
Läufe werden danach nie geändert und nie gelöscht.

Der Reiter *Offene Fehler* (englisch *Open Errors*) listet die Läufe *Mit
Fehlern* oder *Abgebrochen*, die niemand quittiert hat und auf die kein
späterer abgeschlossener Lauf desselben Austauschverzeichnisses, derselben
Richtung und derselben Funktion folgt.
Sehen Sie sich die Schritte an, beheben Sie die Ursache (siehe
:doc:`troubleshooting`) und lassen Sie entweder den nächsten Lauf ohne
Fehler enden oder drücken Sie *Quittieren* (englisch *Acknowledge*) mit
einer Notiz.
Das Quittieren hält nur Datum, Benutzer und Notiz fest; es ändert weder den
Lauf noch eine Auszugs- oder Zahlungsdatei.
Der Status der Auszugs- und Zahlungsdateien bleibt der Arbeitsstatus.

XSD-Prüfung
===========

Wahlweise prüft das Modul Auszugs- und Zahlungsdateien gegen XSD-Dateien
(ISO 20022 oder die Schemas der Deutschen Kreditwirtschaft, z. B.
``*_GBIC_5``), die die Serveradministration in den Ordner der Option
``xsd_dir`` legt.
Der Ordner hat mit den Austauschverzeichnissen nichts zu tun und darf
woanders liegen; die Banking-Software verwendet ihn nicht.
Die Prüfung liest nur.
Eine Datei ohne Schema für ihren Namensraum ist *Nicht geprüft*; eine Datei,
die keines der Schemas ihres Namensraums besteht, erhält das Kennzeichen
*Abweichung* und wird angehalten, bis ein Anwender entscheidet, siehe
:doc:`statements` und :doc:`payments`.
Legen Sie die Schemas der Versionen in den Ordner, die wirklich verwendet
werden: Die Zahlungsjournale von Tryton 8.2 erzeugen pain.001.001.03,
pain.001.001.05, pain.001.001.09, pain.001.003.03, pain.008.001.02,
pain.008.001.04, pain.008.001.08 oder pain.008.003.02.
*Verzeichnisse prüfen* zeigt die Zahl der Schemas und die gefundenen
Namensräume.

Banking-Software
================

Die Banking-Software wird auf ihrer eigenen Seite eingerichtet; diese
Dokumentation gibt nur allgemeine Hinweise.

* Kontoauszüge: Lassen Sie die Banking-Software die Kontoauszüge nach dem
  Abholen unverschlüsselt in den Ordner exportieren, der für Tryton
  ``IN_CAMT`` ist.
  Wenn sie Vormerkposten als camt.052 speichert, schalten Sie
  *Vormerkposten (camt.052)* am Austauschverzeichnis ein.
* Zahlungen: Lassen Sie die Banking-Software ``OUT_PAIN`` durchsuchen.
  Sie macht aus jeder Datei einen neuen Auftrag, der dort autorisiert und
  gesendet werden muss; Tryton sendet nichts an die Bank.
* Wenn die Banking-Software die abgeholten Dateien löscht, setzen Sie
  *Banking-Software löscht übernommene Dateien* am Austauschverzeichnis;
  andernfalls bestätigen die Anwender der Zahlungen die Abholung von Hand.
