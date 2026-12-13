#########
Zahlungen
#########

Dieser Abschnitt richtet sich an die Anwender der Funktion Zahlungen (Gruppe *Zahlung*):
es wird eine Zahlung vom Zahlungslauf in Tryton bis zur Datei, die die
Banking-Software an die Bank sendet, verfolgt.

Der Weg einer Zahlungsdatei
===========================

#. Die Zahlungen werden im Standard ausgeführt, *Rechnungswesen › Zahlungen
   › Zahlungsläufe* (englisch *Financial › Payments › Payment Groups*):
   *Zahlungen ausführen* (englisch *Process Payments*) legt den Zahlungslauf
   und seine ausgehende SEPA-Nachricht im Status *Wartend* (englisch
   *Waiting*) an, im Format, das am Zahlungsjournal gewählt ist.
#. *Rechnungswesen › Banking › Zahlungsdateien bereitstellen (OUT)*
   (englisch *Financial › Banking › Prepare Payment Files (OUT)*) oder die
   Zeitplan-Aktion übernimmt die wartenden Nachrichten und legt je Nachricht
   einen Eintrag in *Rechnungswesen › Banking › Zahlungsdateien (OUT)*
   (englisch *Financial › Banking › Payment Files (OUT)*) an; es erfolgt 
   sofort eine Prüfung der Einträge.
#. *Exportieren* (englisch *Export*) schreibt genau die Bytes der
   SEPA-Nachricht als Datei in den Zwischenordner Zahlungen, setzt die
   SEPA-Nachricht auf *Erledigt* (englisch *Done*) und benennt die Datei nach
   dem Commit nach ``OUT_PAIN`` um.
   Sie erhalten die Benachrichtigung „exportiert: N – bitte in der
   Banking-Software autorisieren und senden“.
#. In der Banking-Software erscheint die Datei als neuer Auftrag, wenn sie
   ``OUT_PAIN`` durchsucht; autorisieren und senden Sie ihn dort.
#. Wenn die Banking-Software die Datei übernommen hat, wird der Eintrag
   *Abgeholt* (*Abholung prüfen* oder *Übernahme bestätigen*) und später
   archiviert.
#. Die Zahlungen bleiben *In Ausführung* (englisch *Processing*), bis der
   Kontoauszug eintrifft; der Standard setzt sie beim Prüfen des
   Kontoauszugs auf *Erfolgreich* (englisch *Succeeded*) oder
   *Fehlgeschlagen* (englisch *Failed*), oder es geschieht von Hand.

Übernommen werden nur SEPA-Nachrichten eines Zahlungslaufs, die ab dem
*Export ab* des Austauschverzeichnisses erstellt wurden, von einem
Unternehmen mit einem gültigen Austauschverzeichnis.
Bereitstellen für ein Austauschverzeichnis (oder für alle, wenn Sie das
Feld *Austauschverzeichnis* leer lassen) und drücken Sie *Bereitstellen* (englisch
*Prepare*).

Format der Zahlungsdatei
========================

Das Modul erstellt die Zahlungsdatei nicht und ändert sie nicht.
Die Version von pain.001 (Überweisung) oder pain.008 (Lastschrift) wird am
Zahlungsjournal gewählt, *Rechnungswesen › Einstellungen › Zahlungen ›
Journale* (englisch *Financial › Configuration › Payments › Journals*),
Felder *Nachrichtenformat für Überweisungen* (englisch *Payable Flavor*) und
*Nachrichtenformat für Lastschriften* (englisch *Receivable Flavor*).
Tryton 8.2 bietet pain.001.001.03, pain.001.001.05, pain.001.001.09,
pain.001.003.03 für Überweisungen und pain.008.001.02, pain.008.001.04,
pain.008.001.08, pain.008.003.02 für Lastschriften.
Die Wahl bleibt beim Anwender; das Modul transportiert jede davon auf
dieselbe Weise.

.. important::

   Wählen Sie eine Version, die die Banking-Software und die Bank annehmen.
   Das Modul prüft nur, dass eine Überweisung ein pain.001 und eine
   Lastschrift ein pain.008 ist, nicht die Version.

Der Dateiname besteht aus ``CCT`` (Überweisung) oder ``CDD`` (Lastschrift),
der IBAN des Zahlungsjournals, Datum und Uhrzeit des Exports und einer
Nummer, z. B. ``CCT_DE21123456780000012345_20261207_093000_01.xml``.

Die Liste
=========

Die Liste *Zahlungsdateien (OUT)* hat diese Reiter:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Reiter
     - Einträge
   * - *Offen* (englisch *Open*)
     - *Neu*
   * - *Bereit zum Export* (englisch *Ready to Export*)
     - *Bereit zum Export*
   * - *Zu prüfen* (englisch *To Review*)
     - *Fehler*, *Duplikat*, *Verworfen*, nicht abgeholte Dateien und
       *Bereit zum Export* mit einer XSD-Abweichung; Zeilen mit Fehlern sind
       rot, die anderen gelb
   * - *Exportiert* (englisch *Exported*)
     - *Exportiert* und *Abgeholt*
   * - *Archiviert* (englisch *Archived*)
     - *Archiviert*
   * - *Alle* (englisch *All*)
     - alle Einträge

Der gespeicherte Filter *Not Picked up* (nur englisch) zeigt die
exportierten Dateien, die die Banking-Software nicht innerhalb der Tage des
Austauschverzeichnisses übernommen hat.
Jeder Eintrag zeigt den Zahlungslauf, die Art, die Familie, das
Zahlungsjournal, die IBAN, die Zahl der Zahlungen, die Summe, den Status,
den Dateinamen, den Zeitpunkt des Exports und die letzte *Meldung*; das
Formular verknüpft die SEPA-Nachricht und den Zahlungslauf und zeigt die
Läufe (Protokolle).

Die SEPA-Nachricht zeigt *Banking-Status* (englisch *Banking Status*),
*Banking-Dateiname* und *Exportiert am*; der Zahlungslauf zeigt
*Banking-Status*, nach dem Export „Exportiert: <Dateiname> (<Datum
Uhrzeit>)“.

Ein Benutzer sieht nur die Einträge seiner Unternehmen.

Status und Funktionen
=====================

.. figure:: ../images/payment_states.svg
   :alt: Neu, Bereit zum Export, Exportiert, Abgeholt, Archiviert; Fehler,
         Duplikat und Verworfen im Reiter Zu prüfen; die Funktionen sind die
         Pfeile.
   :width: 100%

   Status einer Zahlungsdatei

Die Status sind *Neu* (englisch *New*), *Bereit zum Export* (englisch *Ready
to Export*), *Exportiert* (englisch *Exported*), *Abgeholt* (englisch
*Picked up*), *Archiviert* (englisch *Archived*) und daneben *Fehler*
(englisch *Error*), *Duplikat* (englisch *Duplicate*) und *Verworfen*
(englisch *Discarded*).

.. list-table:: Übergänge einer Zahlungsdatei
   :header-rows: 1
   :widths: 22 28 50

   * - Von
     - Funktion
     - Nach
   * - –
     - *Zahlungsdateien bereitstellen (OUT)*
     - *Neu* (danach *Prüfen* im selben Lauf)
   * - *Neu*
     - *Prüfen* (englisch *Check*)
     - *Bereit zum Export*; *Duplikat*, *Fehler*
   * - *Bereit zum Export*
     - *Exportieren* (englisch *Export*), mit Bestätigung; auch eine Aktion
       der Liste
     - *Exportiert*; *Duplikat*, *Fehler*
   * - *Exportiert*
     - (Umbenennen nach ``OUT_PAIN`` gescheitert: Die Datei im
       Zwischenordner fehlt oder ist geändert)
     - *Fehler*; es wird nichts erneut exportiert
   * - *Exportiert*
     - *Abholung prüfen* (englisch *Check Pickup*), nur mit
       *Banking-Software löscht übernommene Dateien*
     - *Abgeholt*, wenn die Datei nicht mehr in ``OUT_PAIN`` liegt;
       nach den Tagen des Austauschverzeichnisses wird der Eintrag als
       *Nicht abgeholt* gekennzeichnet und bleibt *Exportiert*
   * - *Exportiert*
     - *Übernahme bestätigen* (englisch *Confirm Pickup*), nur ohne
       *Banking-Software löscht übernommene Dateien*, mit Bestätigung
     - *Abgeholt*
   * - *Abgeholt*
     - *Archivieren* (englisch *Archive*), von Hand mit Bestätigung oder
       durch die Zeitplan-Aktion nach den Tagen bis zum Archivieren
     - *Archiviert* (nur der Status)
   * - *Fehler*, *Duplikat*, *Verworfen*
     - *Archivieren*, nur von Hand, mit Bestätigung
     - *Archiviert*
   * - *Neu*, *Bereit zum Export*, *Fehler*
     - *Verwerfen* (englisch *Discard*), mit Grund
     - *Verworfen*; die SEPA-Nachricht wird nicht geändert
   * - *Fehler*, *Verworfen*
     - *Erneut verarbeiten* (englisch *Reprocess*); für *Verworfen* ist ein
       Grund nötig
     - *Neu*, sofort erneut geprüft
   * - *Bereit zum Export* mit einer XSD-Abweichung
     - *Erneut verarbeiten*, ohne Grund
     - *Neu*, erneut geprüft gegen den aktuellen XSD-Ordner
   * - *Bereit zum Export* mit einer XSD-Abweichung
     - *Exportieren trotz XSD-Abweichung* (englisch *Export despite XSD
       Deviation*), mit Bestätigung
     - *Exportiert*; die Datei ist weiterhin genau die SEPA-Nachricht

Die Schaltflächen stehen im Formular und, für mehrere markierte Einträge, im
Aktionsmenü der Liste.
Für Zahlungen gibt es keinen Archivordner: Die SEPA-Nachricht behält den
Dateinamen, den Zeitpunkt und die Prüfsumme.

Prüfen
------

*Prüfen* stellt fest, dass die SEPA-Nachricht noch wartet, wohlgeformtes XML
mit dem Wurzelelement ``Document`` ist, dass ihre Familie zur Art des
Zahlungslaufs passt (pain.001 für Überweisungen, pain.008 für
Lastschriften), welches Austauschverzeichnis zuständig ist und dass der
Zahlungslauf nur eine wartende Nachricht hat.
Es speichert die Prüfsumme der Nachricht und ihre Kennungen
(Nachrichten-ID, Zahlungsinformations-IDs, Ende-zu-Ende-Referenzen).
Hat ein Zahlungslauf mehrere wartende Nachrichten, werden alle seine
Einträge *Fehler*: Annullieren Sie die falschen Nachrichten im Standard und
verarbeiten Sie erneut.

Duplikate
---------

Eine Zahlungsdatei ist ein *Duplikat* und wird nie exportiert, wenn

* die SEPA-Nachricht bereits exportiert wurde;
* ein anderer Eintrag desselben Zahlungslaufs exportiert wurde;
* eine Zahlung der Nachricht in einer anderen Nachricht exportiert wurde;
* eine Datei mit derselben Prüfsumme exportiert wurde;
* die Nachrichten-ID, eine Zahlungsinformations-ID oder eine
  Ende-zu-Ende-Referenz bereits exportiert wurde.

Lieber eine fehlende als eine doppelte Zahlung: Ein Duplikat wird nur von
Hand archiviert.

Exportieren
-----------

*Exportieren* prüft die Nachricht erneut: noch wartend, dieselbe Prüfsumme
wie beim Prüfen, weiterhin das zuständige Austauschverzeichnis, kein
Duplikat.
Eine seit dem Prüfen geänderte Nachricht ist ein *Fehler* („Nachricht seit
der Prüfung geändert“): Verarbeiten Sie den Eintrag erneut.
Je Austauschverzeichnis läuft nur ein Export zur selben Zeit; ein zweiter
wird abgewiesen.
Hält der Server nach dem Commit, aber vor dem Umbenennen an, benennt der
nächste Lauf die Datei aus dem Zwischenordner nach ``OUT_PAIN`` um; er
erstellt sie nie erneut.
Liegt in ``OUT_PAIN`` bereits eine Datei gleichen Namens, erhält der Eintrag
die nächste freie Nummer; die andere Datei wird nicht angefasst.

Die Zeitplan-Aktion *Zahlungen für die Banking-Software verarbeiten (pain)*
exportiert nur, wenn das Austauschverzeichnis das Kennzeichen *Automatisch exportieren* hat;
andernfalls warten die Einträge in *Bereit zum Export* und eine
Benachrichtigung „zu exportieren: N“ bittet darum, sie von Hand zu
exportieren.

Von Hand erledigt
-----------------

Setzt ein Benutzer eine wartende SEPA-Nachricht im Standard auf *Erledigt*
(Schaltfläche *Durchführen*, englisch *Do*), bevor sie an die
Banking-Software exportiert wurde, warnt Tryton:
„Die SEPA-Nachrichten … sind noch nicht an die Banking-Software exportiert.
Nach „Erledigt“ werden sie nicht mehr exportiert.“
Nach der Bestätigung wird der offene Eintrag *Fehler* „von Hand erledigt,
nicht exportiert“; das Modul exportiert diese Nachricht nicht mehr.

.. important::
  Verwenden Sie *Erledigt* im Standard nur, wenn die Zahlungen auf anderem Weg
  zur Bank gelangen.

Eine SEPA-Nachricht, die auf *Entwurf* zurückgesetzt und im Standard
geändert wurde, wird erst exportiert, nachdem sie erneut geprüft wurde.

Abholung
--------

Mit Kennzeichen *Banking-Software löscht übernommene Dateien* am Austauschverzeichnis
erkennt *Abholung prüfen* (von Hand oder durch die Zeitplan-Aktion) die
Abholung daran, dass die Datei nicht mehr in ``OUT_PAIN`` liegt.
Liegt sie nach der *Frist für die Abholung (Tage)* noch dort, wird der
Eintrag als *Nicht abgeholt* gekennzeichnet: Er bleibt *Exportiert* und
steht in *Zu prüfen*; sehen Sie in der Banking-Software nach, warum die
Datei nicht übernommen wurde.
Ohne diese Einstellung bestätigen Sie die Abholung von Hand mit *Übernahme
bestätigen*, nachdem die Datei in der Banking-Software übernommen wurde.

Dateien in OUT_PAIN
-------------------

Nach dem Export fasst Tryton die Datei in ``OUT_PAIN`` nie mehr an.
*Abholung prüfen*, *Übernahme bestätigen* und *Archivieren* ändern nur den
Status des Eintrags; die Datei wird weder verschoben noch gelöscht.
*Archiviert* heißt „Eintrag abgeschlossen“, nicht „Datei in einen
Archivordner verschoben“ – anders als bei Auszugsdateien, bei denen die
Datei in den Archivordner Kontoauszüge verschoben wird.

.. important::
  Das Aufräumen von ``OUT_PAIN`` ist Sache der Banking-Software (Löschen der
  Dateien nach dem Lesen, wenn sie das anbietet) oder der Administration.

Die Status hängen von der Einstellung *Banking-Software löscht übernommene
Dateien* (englisch *Banking Software Deletes Picked up Files*) des
Austauschverzeichnisses ab:

.. list-table::
   :header-rows: 1
   :widths: 20 80

   * - Einstellung
     - Status des Eintrags
   * - ein
     - *Exportiert*; die Banking-Software löscht die Datei, und *Abholung
       prüfen* bemerkt es: *Abgeholt*; danach *Archiviert*
   * - aus
     - *Exportiert*; *Übernahme bestätigen* von Hand: *Abgeholt*; danach
       *Archiviert*.
       Eine anderswo gelöschte Datei wird nicht bemerkt: Der Eintrag bleibt
       *Exportiert*, bis die Abholung bestätigt wird

Warum das Modul die Datei nicht mehr ändert:

* eine Zahlung wird höchstens einmal gesendet: Tryton erstellt, verschiebt
  oder löscht nie eine exportierte Datei, kann sie also weder zweimal senden
  noch wegnehmen, während die Banking-Software sie liest;
* ``OUT_PAIN`` gehört der Banking-Software, die den Ordner beobachtet;
* der Nachweis in Tryton ist die SEPA-Nachricht mit dem Dateinamen, dem
  Zeitpunkt des Exports und der Prüfsumme (*Banking-Dateiname*, *Exportiert
  am*, *Banking-SHA-256*), keine Kopie der Datei.

XSD-Abweichung
--------------

Wenn die Administration XSD-Dateien bereitgestellt hat, prüft *Prüfen* die
Nachricht auch gegen die Schemas ihres Namensraums; die Spalte *XSD* zeigt
*Nicht geprüft* (englisch *Not Checked*), *Gültig* (englisch *Valid*) oder
*Abweichung* (englisch *Deviation*), das Formular das Schema und die
Meldungen in der Gruppe *XSD-Prüfung*.
Ein pain.001.001.03 wird nur geprüft, wenn der Ordner ein Schema dieser
Version enthält.

Ein Eintrag mit Abweichung bleibt *Bereit zum Export* und steht in *Zu
prüfen*; *Exportieren* ist ausgeblendet, und die Zeitplan-Aktion exportiert
ihn nicht, auch nicht mit *Automatisch exportieren*.
Entscheiden Sie:

* die Datei ist annehmbar: *Exportieren trotz XSD-Abweichung*;
* die XSD-Dateien wurden ersetzt: *Erneut verarbeiten*;
* die Zahlungen sind falsch: *Verwerfen*, korrigieren Sie sie im Standard
  und führen Sie einen neuen Zahlungslauf aus.

Banking-Software
================

Die Banking-Software liest die Datei aus ``OUT_PAIN``, wenn sie diesen
Ordner durchsucht; jede Datei wird ein neuer Auftrag, der in der
Banking-Software autorisiert und gesendet werden muss; Tryton sendet nichts
an die Bank.
