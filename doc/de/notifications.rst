##################
Benachrichtigungen
##################

Das Modul benachrichtigt, wenn etwas geschehen ist oder wenn der Anwender
handeln muss.
Ohne ein solches Ereignis gibt es keine Benachrichtigung; der Lauf unter
*Rechnungswesen › Banking › Banking-Läufe* ist immer der Nachweis.

Wer Benachrichtigungen erhält
=============================

* Zeitplan-Aktionen: die Benutzer, die *Kontoauszüge aus der
  Banking-Software verarbeiten (camt)* oder *Zahlungen für die
  Banking-Software verarbeiten (pain)* in ihren Einstellungen abonniert haben
  (Feld *Benachrichtigungen*, englisch *Notifications*) und die einem
  Unternehmen des Austauschverzeichnisses angehören.
* *Einmalig ausführen* einer Zeitplan-Aktion, *Banking-Austausch ausführen*
  und die Funktionen der Listen: der Benutzer, der sie gestartet hat.
* *Verzeichnisse prüfen* zeigt sein Ergebnis in einem Dialog, nicht als
  Benachrichtigung.

Der Titel ist *Auszugsdateien (IN)* (englisch *Statement Files
(IN)*) oder *Zahlungsdateien (OUT)* (englisch *Payment Files
(OUT)*).
Der Text nennt das Austauschverzeichnis (bei den Zeitplan-Aktionen) und
zählt die Ereignisse, z. B.::

   Directory 1: neu: 2, importiert: 2 – bitte Kontoauszug prüfen und buchen

Nur Zahlen ungleich 0 werden gezeigt.
Eine Benachrichtigung verknüpft die betroffenen Einträge, in der Reihenfolge
Fehler, Handlungsbedarf (einschließlich XSD-Abweichungen), neu, importiert
oder exportiert.
Sie ist in der Sprache des Empfängers geschrieben.

Jedes Ereignis wird einmal gemeldet, in dem Lauf, in dem ein Eintrag seinen
Status erreicht: Ein Eintrag, der *Bereit zum Import* oder *Bereit zum
Export* bleibt, wird beim nächsten Takt nicht erneut gemeldet.
Ein Eintrag, der im selben Lauf neu ist und importiert oder exportiert
wird, ist kein Handlungsbedarf.

Was die Benachrichtigungen bedeuten
===================================

.. list-table:: Auszugsdateien (IN)
   :header-rows: 1
   :widths: 30 10 30 30

   * - Text
     - Symbol
     - Bedeutung
     - Was zu tun ist
   * - neu: N (englisch *new: N*)
     - Info
     - N Auszugsdateien wurden aus ``IN_CAMT`` abgerufen
     - nichts; sie werden weiterverarbeitet
   * - importiert: N – bitte Kontoauszug prüfen und buchen (englisch
       *imported: N – please check and post the statements*)
     - Info
     - N Dateien wurden importiert; ihre Kontoauszüge sind Entwürfe
     - die Kontoauszüge unter *Rechnungswesen › Auszüge › Auszüge* prüfen und
       festschreiben
   * - zu importieren: N (englisch *to import: N*)
     - Warnung
     - N Dateien sind *Bereit zum Import*; das Austauschverzeichnis
       importiert nicht automatisch
     - sie in *Auszugsdateien (IN)*, Reiter *Bereit zum Import*, importieren
   * - XSD-Abweichung: N (englisch *XSD deviation: N*)
     - Warnung
     - N Dateien sind *Geprüft*, bestehen aber keine der XSD-Dateien ihres
       Namensraums
     - *XSD-Meldungen* ansehen; *Weiter trotz XSD-Abweichung*, *Erneut
       verarbeiten* nach dem Ersetzen der XSD-Dateien oder *Verwerfen*
   * - Duplikate: N (englisch *duplicates: N*)
     - Warnung
     - N Dateien wurden bereits importiert (gleicher Inhalt oder gleicher
       Kontoauszug)
     - prüfen, dass nichts fehlt; die Duplikate *Archivieren*
   * - Fehler: N (englisch *errors: N*)
     - Warnung
     - N Dateien haben einen Fehler, oder ein Austauschverzeichnis konnte
       nicht verarbeitet werden
     - *Meldung* des Eintrags und die Schritte des Laufs lesen, die Ursache
       beheben (siehe :doc:`troubleshooting`), *Erneut verarbeiten*
   * - abgewiesen: N (englisch *refused: N*)
     - Warnung
     - nur von Hand: Ein anderer Lauf verarbeitete dasselbe
       Austauschverzeichnis
     - auf den anderen Lauf warten, dann erneut starten

.. list-table:: Zahlungsdateien (OUT)
   :header-rows: 1
   :widths: 30 10 30 30

   * - Text
     - Symbol
     - Bedeutung
     - Was zu tun ist
   * - neu: N (englisch *new: N*)
     - Info
     - N wartende SEPA-Nachrichten wurden bereitgestellt
     - nichts; sie werden weiterverarbeitet
   * - exportiert: N – bitte in der Banking-Software autorisieren und senden
       (englisch *exported: N – please authorize and send them in the banking
       software*)
     - Info
     - N Dateien liegen in ``OUT_PAIN``; immer gemeldet, weil die
       Banking-Software für jede eine Autorisierung braucht
     - die Überweisungsaufträge in der Banking-Software autorisieren und
       senden
   * - zu exportieren: N (englisch *to export: N*)
     - Warnung
     - N Dateien sind *Bereit zum Export*; das Austauschverzeichnis
       exportiert nicht automatisch
     - sie in *Zahlungsdateien (OUT)*, Reiter *Bereit zum Export*,
       exportieren
   * - nicht abgeholt: N (englisch *not picked up: N*)
     - Warnung
     - N exportierte Dateien liegen nach der Frist für die Abholung noch in
       ``OUT_PAIN``
     - in der Banking-Software nachsehen, ob der Ordner ``OUT_PAIN``
       durchsucht wird
   * - XSD-Abweichung: N (englisch *XSD deviation: N*)
     - Warnung
     - N Dateien sind *Bereit zum Export*, bestehen aber keine der
       XSD-Dateien ihres Namensraums
     - *XSD-Meldungen* ansehen; *Exportieren trotz XSD-Abweichung*, *Erneut
       verarbeiten* nach dem Ersetzen der XSD-Dateien oder *Verwerfen*
   * - Duplikate: N (englisch *duplicates: N*)
     - Warnung
     - N SEPA-Nachrichten oder Zahlungen wurden bereits exportiert
     - den Zahlungslauf prüfen; die Duplikate *Archivieren*
   * - Fehler: N (englisch *errors: N*)
     - Warnung
     - N Dateien haben einen Fehler, oder ein Austauschverzeichnis konnte
       nicht verarbeitet werden
     - *Meldung* und die Schritte des Laufs lesen (siehe
       :doc:`troubleshooting`)
   * - abgewiesen: N (englisch *refused: N*)
     - Warnung
     - nur von Hand: Ein anderer Lauf verarbeitete dasselbe
       Austauschverzeichnis
     - auf den anderen Lauf warten, dann erneut starten

Das Symbol ist eine Warnung, sobald ein Teil Handeln verlangt; sonst ist es
eine Information.
Eine Datei *Geprüft* oder *Bereit zum Export* ohne Schema für ihren
Namensraum ist *Nicht geprüft*; das wird im Lauf vermerkt, aber nicht
gemeldet.
