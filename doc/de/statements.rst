############
Kontoauszüge
############

Dieser Abschnitt richtet sich an die Anwender der Funktion Kontoauszüge (Gruppe
*Kontoauszug*): Sie verfolgt eine Auszugsdatei von der Banking-Software bis
zum festgeschriebenen Kontoauszug in Tryton.

Der Weg einer Auszugsdatei
==========================

#. Die Bank sendet die Kontoauszüge an die Banking-Software; die
   Banking-Software exportiert sie als camt-Dateien in den Auszugsordner
   ``IN_CAMT``.
#. *Rechnungswesen › Banking › Auszugsdateien abrufen (IN)* (englisch
   *Financial › Banking › Fetch Statement Files (IN)*) oder die
   Zeitplan-Aktion findet die neuen Dateien und legt je Datei einen Eintrag
   in *Rechnungswesen › Banking › Auszugsdateien (IN)* (englisch *Financial ›
   Banking › Statement Files (IN)*) an; sie prüft die Einträge und ordnet sie
   sofort zu.
#. *Importieren* (englisch *Import*) gibt genau die Bytes der Datei an den
   Standard-Assistenten *Kontoauszug importieren*; die Kontoauszüge werden
   als Entwürfe im Kontoauszugsjournal des Bankkontos angelegt.
   Nach dem Import wird die Datei in den Archivordner Kontoauszüge
   verschoben.
#. Die Kontoauszüge werden im Tryton-Standard geprüft und festgeschrieben,
   *Rechnungswesen › Auszüge › Auszüge* (englisch *Financial › Statements ›
   Statements*), mit *Prüfen* (englisch *Validate*) und *Festschreiben*
   (englisch *Post*).
   Ist am Austauschverzeichnis *Kontoauszugsregeln anwenden* gesetzt,
   gleichen die Regeln des Moduls *Account Statement Rule* die Positionen
   direkt nach dem Import mit offenen Posten ab.
   (dieser Schritt ist nicht Teil des Moduls, sondern des Standards; siehe
   :doc:`account_statement_rule:index`).

Das Abrufen geschieht für ein Austauschverzeichnis (oder für alle, wenn Sie 
das Feld *Austauschverzeichnis* leer lassen) und drücken Sie *Abrufen* (englisch
*Fetch*).

Die Liste
=========

Die Liste *Auszugsdateien (IN)* hat diese Reiter:

.. list-table::
   :header-rows: 1
   :widths: 25 75

   * - Reiter
     - Einträge
   * - *Offen* (englisch *Open*)
     - *Neu* und *Geprüft*
   * - *Bereit zum Import* (englisch *Ready to Import*)
     - *Bereit zum Import*
   * - *Zu prüfen* (englisch *To Review*)
     - *Ignoriert*, *Duplikat*, *Fehler*, *Verworfen* und *Geprüft* mit einer
       XSD-Abweichung; Zeilen mit Fehlern sind rot, die anderen gelb
   * - *Importiert* (englisch *Imported*)
     - *Importiert*
   * - *Archiviert* (englisch *Archived*)
     - *Archiviert*
   * - *Alle* (englisch *All*)
     - alle Einträge

Jeder Eintrag zeigt die Datei, das Austauschverzeichnis, das Unternehmen,
die Konten, die Zahl der Kontoauszüge und Umsätze, den Status, die letzte
*Meldung*, den Zeitpunkt des Erfassens und des Imports, wahlweise das
Kennzeichen *XSD*.
Das Formular zeigt die angelegten Kontoauszüge, die Dateidaten (SHA-256,
Größe, Pfade), die Zeitpunkte und die Läufe.
Der *Verarbeitungsstatus* gibt an, ob seine Kontoauszüge *Offen* (englisch
*Open*),
*Teilweise verbucht* (englisch *Partially Posted*: mindestens ein
Kontoauszug ist geprüft oder festgeschrieben) oder *Abgeschlossen*
(englisch *Completed*: alle festgeschrieben) sind; annullierte Kontoauszüge
zählen nicht.

Ein Benutzer sieht nur die Einträge seiner Unternehmen: vor der Zuordnung
die Unternehmen des Austauschverzeichnisses, danach das gefundene
Unternehmen.

Status und Funktionen
=====================

.. figure:: ../images/statement_states.svg
   :alt: Neu, Geprüft, Bereit zum Import, Importiert, Archiviert; Ignoriert,
         Duplikat, Fehler und Verworfen im Reiter Zu prüfen; die Funktionen
         sind die Pfeile.
   :width: 100%

   Status einer Auszugsdatei

Die Status sind *Neu* (englisch *New*), *Geprüft* (englisch *Checked*),
*Bereit zum Import* (englisch *Ready to Import*), *Importiert* (englisch
*Imported*), *Archiviert* (englisch *Archived*) und daneben *Ignoriert*
(englisch *Ignored*), *Duplikat* (englisch *Duplicate*), *Fehler* (englisch
*Error*) und *Verworfen* (englisch *Discarded*).

.. list-table:: Übergänge einer Auszugsdatei
   :header-rows: 1
   :widths: 22 28 50

   * - Von
     - Funktion
     - Nach
   * - –
     - *Auszugsdateien abrufen (IN)*
     - *Neu* (danach *Prüfen* und *Zuordnen* im selben Lauf)
   * - *Neu*
     - *Prüfen* (englisch *Check*)
     - *Geprüft*; *Ignoriert* (Format nicht aktiviert), *Duplikat*,
       *Fehler*; bleibt *Neu*, wenn die Datei noch nicht bereit ist
   * - *Geprüft*
     - *Zuordnen* (englisch *Assign*)
     - *Bereit zum Import*; *Duplikat*, *Fehler*
   * - *Bereit zum Import*
     - *Importieren* (englisch *Import*)
     - *Importiert*; *Duplikat*, *Fehler*
   * - *Importiert*
     - *Archivieren* (englisch *Archive*), von Hand oder durch die
       Zeitplan-Aktion nach den Tagen bis zum Archivieren
     - *Archiviert* (nur der Status; die Datei liegt bereits im
       Archivordner)
   * - *Ignoriert*, *Duplikat*, *Fehler*, *Verworfen*
     - *Archivieren*, nur von Hand, mit Bestätigung
     - *Archiviert*; die Datei wird in den Archivordner (*Ignoriert*) oder
       den Fehlerordner (die anderen) verschoben
   * - *Geprüft*, *Bereit zum Import*, *Fehler*
     - *Verwerfen* (englisch *Discard*), mit Grund
     - *Verworfen*
   * - *Fehler*, *Ignoriert*, *Verworfen*
     - *Erneut verarbeiten* (englisch *Reprocess*); für *Verworfen* ist ein
       Grund nötig
     - *Neu*, nach einem Fehler in *Zuordnen* *Geprüft*; danach erneut
       geprüft und zugeordnet
   * - *Geprüft* mit einer XSD-Abweichung
     - *Erneut verarbeiten*, ohne Grund
     - *Neu*; geprüft gegen den aktuellen XSD-Ordner, danach zugeordnet,
       wenn keine Abweichung bleibt
   * - *Neu*, *Geprüft*, *Bereit zum Import*
     - *Weiter* (englisch *Continue*)
     - jeder Eintrag in einem Zug bis *Importiert* oder bis zum ersten
       Fehler oder „nicht bereit“
   * - *Geprüft* mit einer XSD-Abweichung
     - *Weiter trotz XSD-Abweichung* (englisch *Continue despite XSD
       Deviation*), mit Bestätigung
     - zugeordnet und importiert wie bei *Weiter*

Die Schaltflächen stehen im Formular und, für mehrere markierte Einträge, im
Aktionsmenü der Liste.
Ein *Duplikat* wird nie importiert und kann nicht erneut verarbeitet werden;
es wird nur archiviert.

Prüfen
------

Eine Datei ist bereit, wenn sie nicht leer ist, älter als das *Mindestalter*
des Austauschverzeichnisses, unverändert zwischen zwei Messungen im Abstand
von 2 Sekunden, nicht von einem anderen Programm geöffnet und wohlgeformtes
XML.
Eine Datei, die nicht bereit ist, bleibt *Neu* mit dem Grund in *Meldung*
(„nicht bereit: …“); der nächste Lauf prüft sie erneut.
Eine nicht wohlgeformte Datei wird nach einer Stunde zum Fehler.
Das Format wird der Datei entnommen (camt.052, camt.053 oder camt.054, jede
Version); ein am Austauschverzeichnis nicht aktiviertes Format ergibt
*Ignoriert*.

ZIP-Dateien werden nicht verarbeitet: Eine Datei, die ein ZIP-Archiv ist,
wird ohne Öffnen *Fehler* „ZIP wird nicht unterstützt, bitte entpacken und
die XML-Dateien einzeln ablegen“.
Archivieren Sie sie und legen Sie die entpackten XML-Dateien in
``IN_CAMT``.

Zuordnen
--------

Jeder Kontoauszug der Datei wird über seine IBAN dem Kontoauszugsjournal
eines Unternehmens des Austauschverzeichnisses zugeordnet.
Alle Kontoauszüge einer Datei müssen zu einem Unternehmen gehören, und zu
den Bankkonten des Austauschverzeichnisses, falls es welche hat.
Für jedes Konto ist ein Kontoauszugsjournal nötig; ohne eines ist der
Eintrag ein *Fehler*.

Duplikate
---------

Eine Datei ist ein *Duplikat*,

* wenn eine Datei mit demselben Inhalt (SHA-256) desselben
  Austauschverzeichnisses bereits importiert wurde (auch wenn sie danach
  archiviert wurde) oder als früherer Eintrag noch in Arbeit ist; Dateien
  mit *Fehler*, *Verworfen*, *Ignoriert* oder *Duplikat* zählen nicht, damit
  eine korrigierte Datei erneut geliefert werden kann;
* wenn für dieselbe IBAN bereits ein Kontoauszug mit Umsätzen importiert
  wurde (nicht annulliert), mit denselben am Austauschverzeichnis gewählten
  Merkmalen: *Auszugs-ID*, *Elektronische Auszugsnummer*, *Bis-Datum*.
  Mit dem Standard-Assistenten von Hand importierte Kontoauszüge werden
  ebenfalls gefunden.

.. important::
  Ein Duplikate-Merkmal, das am Austauschverzeichnis gewählt ist, aber in der Datei
  fehlt, ergibt einen *Fehler*.

Automatischer Import
--------------------

Die Zeitplan-Aktion *Kontoauszüge aus der Banking-Software verarbeiten
(camt)* ruft die Dateien ab, prüft sie und ordnet sie zu.
Der Job importiert sie nur, wenn das Austauschverzeichnis das Kennzeichen 
*Automatisch importieren* hat; andernfalls warten die Einträge in *Bereit zum Import*,
und eine Benachrichtigung „zu importieren: N“ bittet darum, sie von Hand zu
importieren.
Importierte Einträge werden nach den *Tagen bis zum Archivieren*
archiviert.
Problemdateien werden nie automatisch archiviert.

XSD-Abweichung
--------------

Wenn die Administration XSD-Dateien bereitgestellt hat, prüft *Prüfen* die
Datei auch gegen die Schemas ihres Namensraums.
Die Spalte *XSD* zeigt *Nicht geprüft* (englisch *Not
Checked*), *Gültig* (englisch *Valid*) oder *Abweichung* (englisch
*Deviation*); das Formular zeigt das Schema und die Meldungen in der Gruppe
*XSD-Prüfung* (englisch *XSD Check*).
Die Meldungen der Schemaprüfung stammen aus der XML-Bibliothek und sind
englisch.

Ein Eintrag mit Abweichung bleibt *Geprüft* und steht in *Zu prüfen*.
Er wird weder automatisch zugeordnet noch importiert; *Zuordnen*,
*Importieren* und *Weiter* sind ausgeblendet.
Entscheiden Sie:

* die Datei ist annehmbar: *Weiter trotz XSD-Abweichung*;
* die XSD-Dateien waren falsch oder wurden ersetzt: *Erneut verarbeiten*
  prüft die Datei gegen den aktuellen XSD-Ordner;
* die Datei ist falsch: *Verwerfen*, und bitten Sie die Bank oder den
  Support der Banking-Software um eine korrekte
  Datei.

Ordner
======

Eine Datei verlässt ``IN_CAMT`` nur nach einem erfolgreichen Import (in den
Archivordner) oder durch *Archivieren* von Hand (Problemdateien).
Tryton kopiert sie unter einem temporären Namen, prüft die Kopie und
entfernt das Original nur, wenn es in der Zwischenzeit nicht geändert wurde;
ein vorhandener Name im Zielordner erhält einen Zähler (``name_1.xml``).
Dateien mit *Ignoriert*, *Duplikat*, *Fehler* oder *Verworfen* bleiben in
``IN_CAMT``, bis sie archiviert werden; sehen Sie sich diese danach im Fehlerordner
Kontoauszüge an.

Der Kontoauszug
===============

Die vom Modul angelegten Kontoauszüge sind gewöhnliche Kontoauszüge des
Standards, im Status *Entwurf* (englisch *Draft*).
Der Reiter *Sonstiges* (englisch *Other Info*) des Kontoauszugs zeigt die
*Auszugsdatei* (englisch *Statement File*), die *camt-Kontonummer*,
die *Elektronische Auszugsnummer*, das *camt-Bis-Datum* und die
*camt-Nachrichten-ID*.
Prüfen Sie den Kontoauszug, ergänzen Sie die Positionen, die die Regeln nicht
abgeglichen haben, und schreiben Sie ihn fest.
Die an die Banking-Software exportierten Zahlungen setzt der Standard beim
Prüfen des Kontoauszugs auf *Erfolgreich* (englisch *Succeeded*) oder
*Fehlgeschlagen* (englisch *Failed*), oder es geschieht von Hand (siehe
:doc:`payments`).
