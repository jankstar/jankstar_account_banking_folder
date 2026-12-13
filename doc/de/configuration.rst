*************
Konfiguration
*************

Das Modul *Account Banking Folder* liest seine Einstellungen aus dem
Abschnitt ``[account_banking_folder]`` der
:ref:`trytond:topics-configuration`-Datei (``trytond.conf``).
Jeder Wert kann auch über eine Umgebungsvariable
``TRYTOND_ACCOUNT_BANKING_FOLDER__<NAME>`` (Großbuchstaben) angegeben werden,
z. B. ``TRYTOND_ACCOUNT_BANKING_FOLDER__EXCHANGE``.
Die Werte werden beim Start des Servers gelesen; starten Sie den Server nach
einer Änderung neu.

Diese Seite ist die technische Referenz.
Die Arbeitsweise ist für die Rollen in :doc:`administration`,
:doc:`statements` und :doc:`payments` beschrieben; siehe auch
:doc:`notifications` und :doc:`troubleshooting`.

.. code-block:: ini

   [account_banking_folder]
   # root of the exchange folders, seen from the Tryton server
   roots = /mnt/FiBu_Banking
   # file exchange on (default: off)
   exchange = True
   # optional: folder of XSD files for the schema check (default: empty)
   xsd_dir = /opt/tryton/xsd

Die Austauschverzeichnisse in der Datenbank (*Rechnungswesen ›
Einstellungen › Banking › Austauschverzeichnisse*) enthalten nur Ordner
relativ zu dieser Wurzel, z. B. ``Gesellschaft1/IN_CAMT``.
Vor jedem Zugriff auf eine Datei prüft der Server, dass die Wurzel
konfiguriert ist, dass der Austausch eingeschaltet ist und dass der
aufgelöste Ordner (einschließlich symbolischer Links) unterhalb der
aufgelösten Wurzel liegt; andernfalls wird nichts gelesen oder geschrieben.

.. _config-account_banking_folder.roots:

``roots``
=========

Die Wurzel der Austauschverzeichnisse als absoluter Pfad des
Tryton-Servers: ein POSIX-Pfad (``/mnt/FiBu_Banking`` für eine eingehängte
Freigabe), ein Laufwerkspfad (``D:\FiBu_Banking``) oder ein UNC-Pfad
(``\\Server\FiBu_Banking``).

Genau eine Wurzel wird unterstützt.
Ohne Wurzel oder mit mehr als einem Eintrag (getrennt durch Zeilenumbrüche
oder Kommas) wird jeder Zugriff auf eine Datei mit einer Meldung abgewiesen.

Der Standardwert ist: leer

.. _config-account_banking_folder.exchange:

``exchange``
============

Schaltet den Dateiaustausch mit der Banking-Software ein (``True``) oder aus
(``False``). Ist er aus oder fehlt die Wurzel, ist sie nicht absolut oder
mehrfach angegeben, ist das Modul im *Anzeigemodus*: Keine Funktion läuft,
keine Datei wird gelesen oder geschrieben und kein Lauf wird aufgezeichnet.
Die Schaltflächen *Verzeichnisse prüfen* und die der Auszugsdateien sind
ausgeblendet, das Austauschverzeichnis zeigt den
Grund im Feld *Anzeigemodus*, und ein Aufruf über RPC oder Code wird mit
einer Meldung abgewiesen; ein Cron endet sofort mit einer Zeile im
Server-Log.
Die Austauschverzeichnisse, die Listen der Auszugs- und Zahlungsdateien und
die Läufe bleiben sichtbar, und die Austauschverzeichnisse können geändert
werden.

Der Standardwert ist: ``False``

.. warning::

   Lassen Sie ``exchange`` auf Test- und Entwicklungssystemen aus,
   insbesondere auf einer Kopie der Produktivdatenbank.
   Sonst könnten zwei Datenbanken dieselben Kontoauszüge lesen und dieselben
   Zahlungen über dieselbe Freigabe einreichen.

Formate
=======

Das Modul transportiert nur Dateien: Es erstellt oder ändert nie camt- oder
pain-Dateien und verschiebt oder schreibt sie Byte für Byte; es wählt nur
Dateinamen.
Zahlungsdateien erzeugt ``account_payment_sepa`` im Format, das am
Zahlungsjournal gewählt ist (*Nachrichtenformat für Überweisungen* /
*Nachrichtenformat für Lastschriften*); Kontoauszüge liest nur der
Standard-Assistent *Kontoauszug importieren*.
Das Modul ist formatneutral: Es prüft nur die Nachrichtenfamilie (pain.001
Überweisung, pain.008 Lastschrift; camt.052, camt.053, camt.054) jeder
Version; gegen ein Schema nur mit der Option ``xsd_dir`` (siehe unten).
Tryton 8.2 bietet pain.001.001.03, pain.001.001.05, pain.001.001.09 und
pain.001.003.03 für Überweisungen und pain.008.001.02, pain.008.001.04,
pain.008.001.08 und pain.008.003.02 für Lastschriften.
Die Wahl liegt beim Anwender; die Banking-Software und die Bank müssen die
gewählte Version annehmen.

ZIP-Dateien werden nicht verarbeitet (wie im Standard, wegen ZIP-Bomben):
Eine Auszugsdatei, die mit den Bytes ``PK`` beginnt, wird ohne Öffnen
*Fehler* „ZIP wird nicht unterstützt, bitte entpacken und die XML-Dateien
einzeln ablegen“; *Archivieren* von Hand verschiebt sie in den
Fehlerordner.

.. _config-account_banking_folder.xsd_dir:

``xsd_dir``
===========

Optionaler Ordner mit XSD-Dateien für eine Schemaprüfung von camt- und
pain-Dateien, als absoluter Pfad des Tryton-Servers. Er wird nur gelesen und
hat mit ``roots`` und den Austauschverzeichnissen nichts zu tun (er darf
woanders liegen; die Banking-Software verwendet ihn nicht). Leer (der
Standard) bedeutet keine XSD-Prüfung: Das Modul verhält sich wie ohne diese
Option.

Das Modul liest alle ``*.xsd`` des Ordners (nicht rekursiv) bei der ersten
Prüfung eines Laufs, nimmt den ``targetNamespace`` jeder Datei (der
Dateiname wird nur angezeigt) und lädt sie mit einem sicheren Parser: kein
Netz, keine Entities, keine DTD; ``xs:include`` und ``xs:import`` nur aus
demselben Ordner. Eine XSD, die sich nicht laden lässt, wird einmal je Lauf
als Warnung gemeldet und ignoriert. Ein Ordner, der fehlt oder nicht lesbar
ist, ergibt eine Warnung im Lauf und im Server-Log und keine Prüfung.

Je Namensraum darf es mehrere Schemas geben, z. B. das ISO-Schema und die
DK-Schemas ``*_GBIC_4`` und ``*_GBIC_5``: Eine Datei ist gültig, wenn sie
mindestens eines davon besteht. Welche Schemas zählen, entscheidet der
Inhalt des Ordners.

*Prüfen* (Auszugsdateien) und *Prüfen* / *Zahlungsdateien bereitstellen
(OUT)* (Zahlungsdateien) setzen dann das Kennzeichen *XSD* am Eintrag:

* *Nicht geprüft*: kein Schema für den Namensraum der Datei (ein Vermerk im
  Lauf, keine Benachrichtigung) oder keine Option;
* *Gültig*: mit dem Namen des Schemas (Feld *XSD-Schema*);
* *Abweichung*: gegen keines der Schemas gültig; die ersten 5 Meldungen je
  Schema mit ihrer Zeile in *XSD-Meldungen* (höchstens 2000 Zeichen) und bis
  zu 20 im Lauf; eine Warnung im Lauf und die Benachrichtigung
  ``XSD-Abweichung: N``.

Eine Abweichung ist kein Status: Eine Auszugsdatei bleibt *Geprüft*, eine
Zahlungsdatei *Bereit zum Export*, beide stehen im Reiter *Zu prüfen*
(gelb).
Nichts geht automatisch weiter (Cron, *Auszugsdateien abrufen (IN)*,
*Banking-Austausch ausführen*, auch mit *Automatisch importieren* oder
*Automatisch exportieren*); *Zuordnen*, *Importieren*, *Weiter* und
*Exportieren* halten solche Einträge an. Der Anwender entscheidet: *Weiter
trotz XSD-Abweichung* (Auszugsdateien: zuordnen und importieren) oder
*Exportieren trotz XSD-Abweichung* (Zahlungsdateien), jeweils mit
Bestätigung, oder *Verwerfen*. Nachdem die XSD-Dateien ersetzt wurden, prüft
*Erneut verarbeiten* (auch aus *Geprüft* oder *Bereit zum Export* mit einer
Abweichung, ohne Grund) gegen den aktuellen Inhalt des Ordners und geht nach
den üblichen Regeln weiter. Die Datei wird nie geändert (D12).

*Verzeichnisse prüfen* meldet auch den Ordner: lesbar, Zahl der Schemas,
Namensräume und die nicht geladenen XSD-Dateien; es schreibt nichts.

Ordner
======

Tryton legt nie einen Ordner an und löscht keinen.
Die Administration legt alle Ordner eines Austauschverzeichnisses vorher an
und trägt sie im Austauschverzeichnis ein:

* die Ordner der Banking-Software: Kontoauszüge (``IN_CAMT``) und Zahlungen
  (``OUT_PAIN``);
* die Ordner nur für Tryton: Archiv Kontoauszüge, Fehler Kontoauszüge und
  Zwischenordner Zahlungen (auf derselben Freigabe wie ``OUT_PAIN``).

Kein Ordner darf gleich einem anderen sein oder in einem anderen liegen,
innerhalb eines Austauschverzeichnisses und über alle aktiven
Austauschverzeichnisse.
Der Benutzer des Tryton-Servers braucht das Recht, ``IN_CAMT`` zu lesen und
zu schreiben und die anderen Ordner zu schreiben.
*Verzeichnisse prüfen* prüft diese Punkte, ohne eine Datei zu schreiben.

Läufe (Protokolle)
==================

Jeder Aufruf einer Funktion des Moduls mit Zugriff auf die Dateien wird als
Lauf unter *Rechnungswesen › Banking › Banking-Läufe* aufgezeichnet: ein
Lauf je Austauschverzeichnis und Richtung, mit Auslöser, Benutzer, Beginn
und Ende, Ergebnis, Zählern und jedem Schritt als Textzeile.
Dieselben Zeilen gehen ins Server-Log (Logger
``trytond.modules.account_banking_folder``).
Im Server-Log maskiert das Modul IBANs: Länderkennung, Prüfziffer,
``****`` und die letzten vier Zeichen (z. B. ``DE89****3000``), auch in
Dateinamen und im Text eines Fehlers samt Traceback; eine Kontonummer ohne
IBAN-Form wird dort maskiert, wo das Modul sie in eine Zeile schreibt
(``****`` und die letzten vier Zeichen).
Der Lauf, die Einträge, die Meldungen im Client und die Benachrichtigungen
behalten die vollständigen Werte.
Andere Logger werden nicht maskiert: Der Server protokolliert die Aufrufe
des Clients (Logger ``trytond.protocols.dispatcher``), auf der Stufe
``INFO`` gekürzt und auf ``DEBUG`` vollständig, sodass diese Zeilen
Bankdaten enthalten können; betreiben Sie einen Produktivserver nicht auf
``DEBUG`` und beschränken Sie den Zugriff auf die Log-Dateien.
Ein Lauf wird in eigenen Transaktionen festgeschrieben und bleibt, wenn die
Arbeit zurückgerollt wird; er wird danach nie geändert und nie gelöscht,
auch nicht von der Administration.
Ein Lauf, den ein Serverabbruch auf *Läuft* stehen ließ, wird vom nächsten
Lauf desselben Austauschverzeichnisses und derselben Richtung auf
*Abgebrochen* gesetzt, der das als *Wiederanlauf* vermerkt.
Der Import von Kontoauszügen und der Export von Zahlungen tun das, nachdem
sie die Sperre des Austauschverzeichnisses erhalten haben.
*Verzeichnisse prüfen* nimmt keine Sperre; es schließt nur Prüfungen
desselben Austauschverzeichnisses ab, die seit mehr als 10 Minuten laufen,
damit zwei gleichzeitige Prüfungen einander nicht abbrechen.

*Verzeichnisse prüfen* schreibt einen Lauf je markiertem
Austauschverzeichnis mit einem Schritt je Ordner und zeigt das Ergebnis
aller Austauschverzeichnisse in einem Dialog.
Die Läufe eines Austauschverzeichnisses erreichen Sie auch über die
Beziehung *Läufe* des Austauschverzeichnisses.

Ein Lauf *Mit Fehlern* oder *Abgebrochen* steht im Reiter *Offene Fehler*,
solange kein späterer abgeschlossener Lauf (*Erledigt*, *Mit Fehlern* oder
*Abgebrochen*) desselben Austauschverzeichnisses (oder der Läufe ohne
Austauschverzeichnis), derselben Richtung und derselben Funktion existiert
und niemand ihn quittiert hat. Ein späterer Lauf *Abgewiesen* oder *Läuft*
nimmt ihn nicht aus dem Reiter.
*Quittieren* (Schaltfläche am Lauf, auch für mehrere markierte Läufe) fragt
nach einer Notiz und hält Datum, Benutzer und Notiz einmal fest; es lässt
sich nicht rückgängig machen und ändert weder die Schritte noch den Status
noch das Ergebnis.
Die Buchhaltungsadministration quittiert alle Läufe, die Anwender der
Kontoauszüge die Läufe der Kontoauszüge (camt), die Anwender der Zahlungen
die Läufe der Zahlungen (pain).
Bei Kontoauszügen und Zahlungen bleibt der Status der Auszugs- oder
Zahlungsdatei der Arbeitsstatus; das Quittieren eines Laufs ändert keine
Datei.

Auszugsdateien
==============

Jede Datei in ``IN_CAMT`` erhält einen Eintrag in *Rechnungswesen › Banking
› Auszugsdateien (IN)* und durchläuft die Status *Neu*, *Geprüft*, *Bereit
zum Import*, *Importiert* und *Archiviert*; daneben *Ignoriert* (Format
nicht aktiviert), *Duplikat*, *Fehler* und *Verworfen* (Reiter *Zu
prüfen*).
Jeder Schritt ist eine Funktion der Liste, für einen oder mehrere markierte
Einträge:

* *Auszugsdateien abrufen (IN)* (Menüeintrag *Rechnungswesen › Banking ›
  Auszugsdateien abrufen (IN)*, auch eine Aktion der Liste; für ein oder
  alle Austauschverzeichnisse): erfasst die Dateien, die zum Dateimuster
  passen (nicht rekursiv, ohne versteckte Dateien), prüft sie danach und
  ordnet sie zu; es importiert nicht.
* *Prüfen*: Die Datei ist bereit, wenn sie nicht leer ist, älter als das
  Mindestalter, unverändert zwischen zwei Messungen im Abstand von
  2 Sekunden, sich exklusiv öffnen lässt und wohlgeformtes XML ist; sonst
  bleibt sie *Neu* (eine nicht wohlgeformte Datei wird nach einer Stunde zum
  Fehler). Das Format ergibt sich aus dem Namensraum; ein am
  Austauschverzeichnis nicht aktiviertes Format ergibt *Ignoriert*.
  Dieselbe SHA-256 wie eine Datei des Austauschverzeichnisses, die
  importiert wurde (auch wenn sie danach archiviert wurde), oder wie eine
  frühere Datei, die noch in Arbeit ist, ergibt *Duplikat*; Dateien mit
  *Fehler*, *Verworfen*, *Ignoriert* oder *Duplikat* zählen nicht, damit
  eine gescheiterte Datei erneut geliefert werden kann.
* *Zuordnen*: Jeder Kontoauszug wird über seine IBAN dem
  Kontoauszugsjournal eines Unternehmens des Austauschverzeichnisses
  zugeordnet; alle Kontoauszüge einer Datei müssen zu einem Unternehmen
  gehören, und zu den Bankkonten des Austauschverzeichnisses, falls es
  welche hat. Ein bereits importierter Kontoauszug (nicht annulliert) mit
  derselben IBAN und den am Austauschverzeichnis gewählten Merkmalen
  (Auszugs-ID, elektronische Auszugsnummer, Bis-Datum) ergibt *Duplikat*;
  die Nachrichten-ID wird nicht verglichen.
* *Importieren*: liest die Datei einmal, vergleicht ihre SHA-256 mit der
  geprüften, ordnet erneut zu, prüft erneut auf Duplikate und importiert
  genau diese Bytes mit dem Standard-Assistenten *Kontoauszug importieren*
  für das Unternehmen; die Kontoauszüge bleiben im Entwurf. Nach dem Commit
  wird die Datei unter einem temporären Namen in den Archivordner
  Kontoauszüge kopiert, geprüft und umbenannt; das Original wird nur
  entfernt, wenn es unverändert ist.
* *Archivieren* (mit Bestätigung): Ein importierter Eintrag ändert nur
  seinen Status; eine Datei *Ignoriert* kommt in den Archivordner,
  *Duplikat*, *Fehler* und *Verworfen* in den Fehlerordner. Eine Datei wird
  nie überschrieben; ein vorhandener Name erhält einen Zähler
  (``name_1.xml``).
* *Verwerfen* (mit Grund), *Erneut verarbeiten* (aus *Fehler*, *Ignoriert*
  und *Verworfen*; erneut ab dem Schritt mit dem Fehler), *Weiter* (jeder
  Eintrag in einem Zug bis *Importiert* oder bis zum ersten Fehler).

Jede Funktion schreibt einen Lauf je Austauschverzeichnis unter einer Sperre
des Austauschverzeichnisses: Ein zweiter Aufruf für dasselbe
Austauschverzeichnis wird abgewiesen.
Jeder Eintrag und Schritt läuft in einer eigenen Transaktion; der nächste
Lauf vervollständigt zuerst eine Dateiverschiebung, die ein Abbruch
unvollendet ließ.
Eine von Hand gestartete Funktion benachrichtigt den Benutzer nur bei neuen
Dateien, Einträgen, die der Benutzer bearbeiten muss (siehe
*Benachrichtigungen* unten), Duplikaten, Fehlern oder einem abgewiesenen
Lauf.
Die Auszugsdateien sind nur für die Buchhaltungsadministration und die
Anwender der Kontoauszüge sichtbar.

Cron der Auszugsdateien
=======================

Das Modul installiert die Zeitplan-Aktion *Kontoauszüge aus der
Banking-Software verarbeiten (camt)* (*Verwaltung › Zeitplaner › Aktionen*,
Methode ``banking.statement.file|cron_process_camt``) **inaktiv**, ohne
Unternehmen und mit einem Intervall von 15 Minuten; ein Update des Moduls
behält ihre Einstellungen.
Unternehmen an der Zeitplan-Aktion wählen die Austauschverzeichnisse dieser
Unternehmen aus; ohne Unternehmen werden alle verarbeitet. Wenn in einer
neuen Zeitplan-Aktion die Methode gewählt wird, trägt der Standard alle
Unternehmen ein.
Aktivieren Sie sie erst, nachdem die Austauschverzeichnisse eingerichtet und
geprüft sind (*Verzeichnisse prüfen*) und ``exchange`` eingeschaltet ist.

Bei jedem Takt verarbeitet sie jedes aktive Austauschverzeichnis mit
*Kontoauszüge importieren*, einen Lauf je Austauschverzeichnis (Funktion
*Auszugsdateien verarbeiten*) unter der Sperre des Austauschverzeichnisses:

* zuerst der Wiederanlauf: Läufe, die auf *Läuft* stehen geblieben sind,
  werden *Abgebrochen*, unvollendete Dateiverschiebungen werden
  vervollständigt;
* *Auszugsdateien abrufen (IN)*: erfassen, prüfen und zuordnen;
* *Importieren* der Einträge *Bereit zum Import*, nur wenn *Automatisch
  importieren* am Austauschverzeichnis gesetzt ist;
* *Archivieren* der importierten Einträge nach *Tage bis zum Archivieren*
  (nur der Status, die Datei liegt bereits im Archivordner; ``0`` archiviert
  sie im selben Lauf). Problemdateien (*Ignoriert*, *Duplikat*, *Fehler*,
  *Verworfen*) werden nie automatisch archiviert.

Ein Fehler in einem Austauschverzeichnis oder einem Eintrag hält die anderen
nicht auf.
Ein Fehler einer vom Modul aufgerufenen Funktion des Tryton-Standards
(*Kontoauszug importieren*, *Kontoauszugsregeln anwenden*, *SEPA-Nachricht
erledigen*) gibt dem Eintrag die Meldung „Fehler im Tryton-Standard
(<Funktion>): …“, jeder andere Fehler „unerwarteter Fehler: …“ (siehe
:doc:`troubleshooting`).
Ohne ein solches Austauschverzeichnis schreibt der Cron einen Lauf ohne
Austauschverzeichnis.
Der Auslöser des Laufs ist *Cron automatisch* für den Zeitplaner und *Cron
manuell* für *Einmalig ausführen*.

Die Aktion läuft einmal je Takt, auch wenn Unternehmen an ihr eingetragen
sind: Ein Austauschverzeichnis kann zu mehreren Unternehmen gehören, ein
Aufruf je Unternehmen würde es also mehrfach verarbeiten. Unternehmen an der
Aktion wählen nur die Austauschverzeichnisse aus (die mit mindestens einem
der Unternehmen); lassen Sie das Feld leer, um alle Austauschverzeichnisse
zu verarbeiten.

Hält ein anderer Lauf die Sperre eines Austauschverzeichnisses, ist der Lauf
*Abgewiesen*, ohne Benachrichtigung. Im Anzeigemodus (``exchange`` aus oder
ungültige Wurzel) endet der Cron sofort ohne Lauf, ohne Fehler und ohne
Benachrichtigung; das Log des Prozesses, der ihn ausführt (``trytond-cron``,
bei *Einmalig ausführen* ``trytond``), zeigt eine Zeile ``display mode,
nothing processed`` auf der Stufe ``INFO``. Ohne Logging-Konfiguration
protokolliert Tryton nur Fehler: Starten Sie den Prozess mit ``-vv`` (oder
``TRYTOND_LOGGING_LEVEL=20``), um sie zu sehen.

Benachrichtigungen: Ein Benutzer abonniert sie in den Einstellungen
(*Benachrichtigungen*, *Kontoauszüge aus der Banking-Software verarbeiten
(camt)*). Bei neuen Dateien, bei automatisch importierten Dateien
(``importiert: 1 – bitte Kontoauszug prüfen und buchen``), bei Einträgen
*Bereit zum Import*, wenn das Austauschverzeichnis nicht automatisch
importiert, bei Duplikaten
oder Fehlern (auch einem Austauschverzeichnis, das nicht verarbeitet werden
konnte) erhalten die Abonnenten, die einem Unternehmen des
Austauschverzeichnisses angehören, eine Benachrichtigung je
Austauschverzeichnis mit einem Verweis auf die betroffenen Einträge; sonst
keine.
*Einmalig ausführen* benachrichtigt statt der Abonnenten den Benutzer, der
sie gestartet hat.

Sprache der Läufe: Die Schritte, die Zusammenfassung und die Meldungen der
Einträge werden als Text gespeichert. Der Zeitplaner läuft ohne
Benutzersprache, daher schreibt ein Lauf des Crons sie in der Sprache des
Unternehmens des Austauschverzeichnisses (Feld *Sprache* der Partei des
Unternehmens; das erste Unternehmen mit einer Sprache); ohne eine in der
Standardsprache der Datenbank (``en``, sofern beim Anlegen der Datenbank
nicht ``[database] language`` gesetzt war). Setzen Sie die Sprache an der
Partei des Unternehmens, z. B. *Deutsch*, um deutsche Läufe zu erhalten. Ein
von Hand gestarteter Lauf (auch *Einmalig ausführen*, *Banking-Austausch
ausführen*) verwendet die Sprache des Benutzers. Benachrichtigungen werden
in der Sprache jedes Empfängers geschrieben.

Jedes Ereignis wird einmal gemeldet, in dem Lauf, in dem der Eintrag seinen
Status erreicht: Ein Eintrag, der *Bereit zum Import* bleibt, wird nicht
erneut gemeldet. Der Text zeigt nur die Zahlen ungleich 0, z. B. ``neu: 1,
importiert: 1 – bitte Kontoauszug prüfen und buchen; zu importieren: 1``,
unter dem Titel *Auszugsdateien (IN)* oder *Zahlungsdateien (OUT)* (die
Namen der Listen), bei den Cron-Jobs mit dem Namen des
Austauschverzeichnisses davor. Die
verknüpften Einträge kommen in der Reihenfolge Fehler, Handlungsbedarf, neu,
importiert oder exportiert. Das Symbol ist eine Warnung, wenn der Benutzer
handeln muss (zu importieren, zu exportieren, nicht abgeholt, Duplikate,
Fehler, abgewiesene Läufe), sonst eine Information. Funktionen von Hand mit
einem Dialog (z. B. *Verzeichnisse prüfen*) zeigen ihr Ergebnis im Dialog,
wie bisher.

Cron der Zahlungsdateien
========================

Das Modul installiert die Zeitplan-Aktion *Zahlungen für die
Banking-Software verarbeiten (pain)* (Methode
``banking.payment.file|cron_process_pain``) **inaktiv**, ohne Unternehmen und
mit einem Intervall von 15 Minuten, wie den Cron der Auszugsdateien (einmal
je Takt, Unternehmen wählen nur die Austauschverzeichnisse aus,
Anzeigemodus, abgewiesene Läufe ohne Benachrichtigung).

Bei jedem Takt verarbeitet sie jedes aktive Austauschverzeichnis mit
*Zahlungen exportieren*, einen Lauf je Austauschverzeichnis (Funktion
*Zahlungsdateien verarbeiten*) unter der Sperre des Austauschverzeichnisses
und pain:

* zuerst der Wiederanlauf: Läufe, die auf *Läuft* stehen geblieben sind,
  werden *Abgebrochen*, eigene Staging-Dateien ohne festgeschriebenen Export
  werden entfernt, exportierte Dateien, die noch im Zwischenordner liegen,
  werden nach ``OUT_PAIN`` umbenannt (nie erneut erstellt);
* *Zahlungsdateien bereitstellen (OUT)*: die wartenden SEPA-Nachrichten
  erfassen und prüfen;
* *Exportieren* der Einträge *Bereit zum Export*, nur wenn *Automatisch
  exportieren* am Austauschverzeichnis gesetzt ist;
* *Abholung prüfen*, nur wenn *Banking-Software löscht übernommene Dateien*
  gesetzt ist: Ein Eintrag, dessen Datei nicht mehr in ``OUT_PAIN`` liegt,
  wird *Abgeholt*; eine Datei, die nach *Frist für die Abholung (Tage)* noch
  dort liegt, ergibt eine Warnung (*Nicht abgeholt*); die Datei wird nur
  angesehen, nie angefasst;
* *Archivieren* der Einträge *Abgeholt* nach *Tage bis zum Archivieren* (nur
  der Status). Problemeinträge werden nur von Hand archiviert.

Benachrichtigungen (Abonnement *Zahlungen für die Banking-Software
verarbeiten (pain)*), einmal je Ereignis wie bei den Auszugsdateien: bei
neuen Einträgen, bei nach ``OUT_PAIN`` exportierten Dateien (``exportiert: 1
– bitte in der Banking-Software autorisieren und senden``, immer, weil der
Benutzer sie mit der Banking-Software überträgt), bei Einträgen *Bereit zum
Export*, wenn das Austauschverzeichnis nicht automatisch exportiert, bei
Duplikaten, Fehlern oder nicht abgeholten Dateien, sonst keine.

Banking-Austausch ausführen
===========================

Der Menüeintrag *Rechnungswesen › Banking › Banking-Austausch ausführen*
erledigt von Hand genau das, was beide Cron-Jobs tun, für die
Austauschverzeichnisse der Unternehmen des Benutzers: Auszugsdateien wie
*Kontoauszüge aus der Banking-Software verarbeiten (camt)* (Import nur mit
*Automatisch importieren*) und Zahlungsdateien wie *Zahlungen für die
Banking-Software verarbeiten (pain)* (Export nur mit *Automatisch
exportieren*), einen Lauf je Austauschverzeichnis und Richtung mit eigener
Sperre. Eine Richtung läuft nur für Benutzer, die sie bedienen dürfen:
Auszugsdateien für Buchhaltung Administration und Kontoauszug,
Zahlungsdateien für Buchhaltung Administration und Zahlung. Der Benutzer
wird wie bei den Cron-Jobs beschrieben benachrichtigt (neu, exportiert, zu
importieren oder zu exportieren, Duplikate, Fehler, nicht abgeholt) und bei
abgewiesenen Läufen.

Rechte
======

Das Modul hat keine eigenen Gruppen; es verwendet die des Standards:

* *Buchhaltung Administration*: alles, die einzige Gruppe, die die
  Austauschverzeichnisse pflegt (*Rechnungswesen › Einstellungen ›
  Banking*), prüft, archiviert und reaktiviert;
* *Kontoauszug*: liest die Austauschverzeichnisse und die Läufe, bedient die
  Auszugsdateien (*Auszugsdateien (IN)*, *Auszugsdateien abrufen
  (IN)*) und quittiert die Läufe der Kontoauszüge;
* *Zahlung*: liest die Austauschverzeichnisse und die Läufe, bedient die
  Zahlungsdateien (*Zahlungsdateien (OUT)*, *Zahlungsdateien bereitstellen
  (OUT)*) und quittiert die Läufe der Zahlungen.

Anwender der Kontoauszüge sehen die Zahlungsdateien nicht, Anwender der
Zahlungen nicht die Auszugsdateien (weder die Liste noch den Menüeintrag noch
den Reiter des Laufs). *Rechnungswesen* allein gewährt nichts vom Modul. Ein
Benutzer mit dem Kennzeichen *Administrator* darf alle Funktionen ohne diese
Gruppen verwenden, aber nur für die Austauschverzeichnisse, Dateien und
Läufe seiner Unternehmen. Die Dialoge *Banking-Austausch ausführen*,
*Auszugsdateien abrufen (IN)* und *Zahlungsdateien bereitstellen (OUT)*
prüfen die Richtungen und Unternehmen selbst, weil der Client Assistenten
ohne die Zugriffsprüfung des Servers ausführt. Niemand, auch nicht der
Administrator, löscht ein Austauschverzeichnis, einen Lauf oder eine
Auszugs- oder Zahlungsdatei. Das Menü *Rechnungswesen* des Standards wird
nur den Gruppen *Rechnungswesen* und *Buchhaltung Administration* angezeigt:
Geben Sie den Anwendern der Kontoauszüge und der Zahlungen zusätzlich
*Rechnungswesen* oder einen anderen Weg ins Menü.
