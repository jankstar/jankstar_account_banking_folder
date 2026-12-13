###############
Fehlerbehebung
###############

Das Modul schreibt den Grund eines Problems in das Feld *Meldung* der
Auszugs- oder Zahlungsdatei und in die Schritte des Laufs (*Rechnungswesen ›
Banking › Banking-Läufe*).
Die Texte unten sind die deutschen Meldungen; Teile in spitzen Klammern
werden ausgefüllt.
Eine Meldung, die mit „Fehler im Tryton-Standard“ beginnt, stammt aus einer
Funktion des Tryton-Standards, die das Modul aufgerufen hat, siehe `Fehler
des Tryton-Standards`_.
Eine Meldung, die mit „unerwarteter Fehler:“ beginnt, ist ein Fehler des
Moduls selbst; melden Sie ihn mit dem Server-Log.

Austausch ausgeschaltet oder Wurzel ungültig
============================================

„Der Dateiaustausch mit der Banking-Software ist auf diesem Server ausgeschaltet (Option „exchange“ im Abschnitt [account_banking_folder]); es wird keine Datei gelesen oder geschrieben.“
   Der Server ist im Anzeigemodus, wie auf Testsystemen beabsichtigt.
   Auf dem Produktivsystem setzt die Serveradministration ``exchange =
   True`` und startet den Server neu.

„Die Wurzel der Austauschverzeichnisse ist nicht konfiguriert …“, „Die Serverkonfiguration nennt <n> Wurzeln …; unterstützt wird nur eine Wurzel.“, „Die Wurzel „<Wurzel>“ der Austauschverzeichnisse ist kein absoluter Pfad.“
   Die Option ``roots`` fehlt, ist mehrfach angegeben oder relativ.
   Die Serveradministration korrigiert sie (siehe :doc:`configuration`).

Die Zeitplan-Aktionen tun im Anzeigemodus nichts und schreiben keinen Lauf;
nur das Server-Log zeigt eine Zeile.

Ordner
======

*Verzeichnisse prüfen* zeigt eine Zeile je Ordner:

„nicht vorhanden (Tryton legt keine Ordner an)“
   Legen Sie den Ordner auf der Freigabe an oder korrigieren Sie den Pfad im
   Austauschverzeichnis.

„kein Recht zum Schreiben“, „kein Recht zum Lesen und Schreiben“, „ist kein Ordner“
   Geben Sie dem Benutzer des Tryton-Servers die Rechte auf den Ordner oder
   korrigieren Sie den Pfad.

„nicht auf derselben Freigabe wie <Ausgang Zahlungen (OUT_PAIN)>“
   Der Zwischenordner Zahlungen muss auf derselben Freigabe wie
   ``OUT_PAIN`` liegen; verlegen Sie ihn dorthin.

„liegt außerhalb der Wurzel der Austauschverzeichnisse“
   Der Ordner oder ein symbolischer Link in seinem Pfad führt aus der Wurzel
   heraus.
   Verwenden Sie einen Ordner unterhalb der Wurzel.

Beim Speichern eines Austauschverzeichnisses
--------------------------------------------

„… gleich dem Ordner … oder mit ihm verschachtelt.“
   Jeder Ordner jedes aktiven Austauschverzeichnisses muss getrennt sein.

„Das Unternehmen „<Unternehmen>“ hat bereits das aktive Austauschverzeichnis „<anderes>“ ohne Bankkonten; „<Verzeichnis>“ braucht Bankkonten.“
   Tragen Sie Bankkonten in eines der beiden Austauschverzeichnisse ein oder
   archivieren Sie eines.

„Das Bankkonto „<Konto>“ … steht bereits im aktiven Austauschverzeichnis „<anderes>“.“
   Ein Bankkonto gehört nur zu einem aktiven Austauschverzeichnis.

„Sie können das Austauschverzeichnis „<Verzeichnis>“ nicht ändern, weil Sie nicht allen seinen Unternehmen angehören.“
   Bitten Sie einen Benutzer mit allen Unternehmen des
   Austauschverzeichnisses.

Läufe (Protokolle)
==================

*Abgewiesen* – „Ein anderer Lauf verarbeitet gerade die Auszugsdateien des Austauschverzeichnisses „<Verzeichnis>“.“ (oder Zahlungsdateien)
   Ein Lauf desselben Austauschverzeichnisses und derselben Richtung
   arbeitete gerade, z. B. die Zeitplan-Aktion.
   Es wurde nichts verarbeitet; starten Sie später erneut.

*Abgebrochen* – „Lauf durch einen unerwarteten Fehler abgebrochen: …“
   Der Lauf hat angehalten; bereits fertige Einträge behalten ihren Status.
   Der nächste Lauf vervollständigt, was offen geblieben ist
   (*Wiederanlauf*).
   Lesen Sie den Fehler, beheben Sie die Ursache und starten Sie die Funktion
   erneut.

Reiter *Offene Fehler*
   Ein Lauf mit Fehlern bleibt dort, bis ein späterer Lauf desselben
   Austauschverzeichnisses, derselben Richtung und derselben Funktion endet
   oder bis er quittiert wird (*Quittieren*, mit einer Notiz).

Auszugsdateien
==============

„nicht bereit: Datei ist jünger als das Mindestalter“, „nicht bereit: Datei ändert sich noch“, „nicht bereit: Datei ist von einem anderen Programm geöffnet“, „nicht bereit: Datei ist leer“
   Die Banking-Software schreibt die Datei noch.
   Nichts zu tun; der nächste Lauf prüft erneut.

„nicht bereit: nicht wohlgeformt und jünger als eine Stunde“; später „Das Dokument „<Datei>“ ist kein wohlgeformtes XML: …“
   Die Datei ist kaputt oder unvollständig.
   Lassen Sie die Banking-Software sie erneut exportieren; *Archivieren* Sie
   die kaputte (sie kommt in den Fehlerordner).

„Das Dokument „<Datei>“ ist kein camt.052, camt.053 oder camt.054 (Namensraum „…“).“
   Die Datei ist kein Kontoauszug.
   Prüfen Sie das Dateimuster des Austauschverzeichnisses und den Export der
   Banking-Software.

„Format camt.052 am Austauschverzeichnis nicht aktiviert“ (Status *Ignoriert*)
   Das Format ist am Austauschverzeichnis ausgeschaltet.
   Schalten Sie es ein und *Erneut verarbeiten*, oder *Archivieren* Sie die
   Datei.

„ZIP wird nicht unterstützt, bitte entpacken und die XML-Dateien einzeln ablegen“
   *Archivieren* Sie die ZIP-Datei, entpacken Sie sie und legen Sie die
   XML-Dateien in ``IN_CAMT``.

„Kein Unternehmen des Austauschverzeichnisses hat ein Kontoauszugsjournal für das Konto <IBAN>.“
   Legen Sie das Kontoauszugsjournal mit diesem Bankkonto an
   (*Rechnungswesen › Einstellungen › Auszüge › Journale*), oder fügen Sie
   das Unternehmen dem Austauschverzeichnis hinzu; danach *Erneut
   verarbeiten*.

„Mehrere Unternehmen haben ein Kontoauszugsjournal für das Konto <IBAN>: …“, „Die Kontoauszüge der Datei gehören zu mehreren Unternehmen: …“
   Eine Datei muss zu einem Unternehmen gehören; korrigieren Sie die
   Kontoauszugsjournale oder die Austauschverzeichnisse.

„Das Konto <IBAN> ist kein Bankkonto des Austauschverzeichnisses „<Verzeichnis>“.“
   Das Austauschverzeichnis ist auf Bankkonten beschränkt; fügen Sie das
   Konto hinzu oder verwenden Sie das richtige Austauschverzeichnis.

„Das Merkmal „<Merkmal>“ der Duplikatprüfung fehlt im Kontoauszug …“
   Die Datei hat keine Auszugs-ID, keine elektronische Auszugsnummer oder
   kein Bis-Datum, obwohl das Merkmal am Austauschverzeichnis gewählt ist.
   Wählen Sie andere Merkmale am Austauschverzeichnis und *Erneut
   verarbeiten*.

„gleiche Datei (SHA-256) wie Auszugsdatei …“, „Kontoauszug bereits importiert: …“ (Status *Duplikat*)
   Die Datei oder ihr Kontoauszug ist bereits in Tryton.
   Prüfen Sie, dass kein Kontoauszug fehlt, danach *Archivieren*.

„Die Datei wurde nach dem Prüfen geändert: …“, „Datei nicht mehr vorhanden: …“
   Die Datei in ``IN_CAMT`` wurde nach dem Prüfen geändert oder entfernt.
   *Erneut verarbeiten*; wenn sie fort ist, *Archivieren* Sie den Eintrag.

„XSD-Abweichung: nicht weiterverarbeitet; von Hand mit „Weiter trotz XSD-Abweichung“ fortsetzen“
   Siehe *XSD-Abweichung* in :doc:`statements`.

Zahlungsdateien
===============

„für das Bankkonto des Zahlungsjournals ist kein aktives Austauschverzeichnis mit Zahlungsexport zuständig“
   Kein aktives Austauschverzeichnis mit *Zahlungen exportieren* enthält das
   Unternehmen und das Bankkonto des Zahlungsjournals.
   Korrigieren Sie das Austauschverzeichnis, danach *Erneut verarbeiten*.

„Familie pain.008 passt nicht zur Art „Überweisung“ des Zahlungslaufs“
   Das Zahlungsjournal verwendet ein falsches Format.
   Korrigieren Sie das Format des Zahlungsjournals und führen Sie die
   Zahlungen erneut aus.

„mehrere Nachrichten zum Zahlungslauf: „<Zahlungslauf>“ hat <n> wartende Nachrichten“
   Annullieren Sie die Nachrichten, die nicht gesendet werden sollen, danach
   *Erneut verarbeiten*.

„Nachricht nicht mehr wartend (Status …)“
   Die SEPA-Nachricht wurde im Standard auf *Entwurf*, *Annulliert* oder
   *Erledigt* gesetzt.
   Setzen Sie sie nach einer Korrektur wieder auf *Wartend* und *Erneut
   verarbeiten*.

„Nachricht seit der Prüfung geändert“
   Die SEPA-Nachricht wurde im Standard geändert.
   *Erneut verarbeiten* prüft sie erneut.

„von Hand erledigt, nicht exportiert“
   Die SEPA-Nachricht wurde vor dem Export im Standard auf *Erledigt*
   gesetzt.
   Das Modul exportiert sie nicht mehr.

„<Datei>: die Datei fehlt im Zwischenordner (Staging); nichts exportiert“, „<Datei>: die Datei im Zwischenordner (Staging) weicht von der Nachricht ab; nichts exportiert“
   Der Export wurde festgeschrieben, aber die Datei im Zwischenordner ist
   fort oder geändert, daher wird sie nicht nach ``OUT_PAIN`` umbenannt.
   Das Modul erstellt sie nie erneut: Klären Sie mit der Bank, ob die
   Zahlungen gesendet wurden, und entscheiden Sie dann von Hand.

Exportierte Dateien bleiben in ``OUT_PAIN``
   Das ist beabsichtigt: Nach dem Export verschiebt oder löscht Tryton die
   Datei nie, auch nicht mit *Abholung prüfen*, *Übernahme bestätigen* oder
   *Archivieren*; diese ändern nur den Status des Eintrags.
   Lassen Sie die Banking-Software die Dateien nach dem Lesen löschen, oder
   räumen Sie den Ordner in der Administration auf (siehe *Dateien in
   OUT_PAIN* in :doc:`payments`).

„<Datei>: im Zahlungsordner liegt bereits eine Datei dieses Namens; neuer Name …“
   Nur eine Warnung: Der Export hat die nächste Nummer erhalten.

„nach <n> Tagen nicht abgeholt“
   Die Datei liegt noch in ``OUT_PAIN``.
   Prüfen Sie in der Banking-Software, dass der Ordner ``OUT_PAIN``
   durchsucht wird.

„Das Austauschverzeichnis „<Verzeichnis>“ hat kein „Export ab“; keine Nachricht bereitgestellt.“
   Tragen Sie *Export ab* am Austauschverzeichnis ein.

Duplikate („die Nachricht wurde bereits als … exportiert“, „der Zahlungslauf wurde bereits in … exportiert“, „die Ende-zu-Ende-Referenzen … wurden bereits in … exportiert“, …)
   Diese Zahlungen wurden bereits exportiert; nichts wird zweimal
   exportiert.
   Prüfen Sie den Zahlungslauf, danach *Archivieren* Sie den Eintrag.

„XSD-Abweichung: nicht exportiert; von Hand mit „Exportieren trotz XSD-Abweichung“ exportieren“
   Siehe *XSD-Abweichung* in :doc:`payments`.

Fehler des Tryton-Standards
===========================

Das Modul ruft drei Funktionen des Tryton-Standards auf:

* *Kontoauszug importieren* (englisch *Import Statement*) – der
  Standard-Assistent, der die camt-Datei liest und die Kontoauszüge anlegt;
* *Kontoauszugsregeln anwenden* (englisch *Apply Statement Rules*) – die
  Regeln des Moduls *Account Statement Rule* nach dem Import;
* *SEPA-Nachricht erledigen* (englisch *Do SEPA Message*) – setzt die
  SEPA-Nachricht beim Export auf *Erledigt*.

Wenn eine solche Funktion abgelehnt wird oder scheitert, wird der Eintrag *Fehler*
mit „Fehler im Tryton-Standard (<Funktion>): <Meldung>“.
Der Schritt wird vollständig zurückgerollt: Es wird kein Kontoauszug
angelegt, die camt-Datei bleibt in ``IN_CAMT``; es kommt keine Zahlungsdatei
nach ``OUT_PAIN``, die Datei im Zwischenordner wird entfernt und die
SEPA-Nachricht bleibt *Wartend*.
Der Lauf zeigt den Schritt als Fehler, und die Benachrichtigung zählt ihn als
„Fehler: N“.

Die Meldung ist der Text des Standards, in der Sprache des Benutzers.
Scheitert der Standard mit einem Programmierfehler, wird die Art des Fehlers
angefügt (z. B. „KeyError: …“), und das Server-Log enthält den Traceback;
melden Sie ihn der Betreuung der Tryton-Installation.

Beispiel: „Fehler im Tryton-Standard (Kontoauszug importieren): Für das Feld "Endsaldo" im Datensatz "<Kontoauszug>" von "Buchhaltung Kontoauszug" ist ein Wert erforderlich.“
   Das Kontoauszugsjournal prüft nach *Saldo* (englisch *Balance*), aber die
   camt-Datei hat keinen Saldo (``Bal``, Anfangssaldo ``OPBD`` und
   Schlusssaldo ``CLBD``) für den Kontoauszug.
   Lassen Sie entweder die Banking-Software die Kontoauszüge mit Salden
   exportieren, oder ändern Sie die Prüfung des Kontoauszugsjournals
   (*Rechnungswesen › Einstellungen › Auszüge › Journale*, Feld
   *Validierungstyp*, z. B. *Betrag* oder *Anzahl der Positionen*); danach
   *Erneut verarbeiten* Sie den Eintrag und importieren ihn erneut.

XSD-Ordner
==========

„Der XSD-Ordner „<Ordner>“ (Option xsd_dir) ist nicht verwendbar (<Grund>); keine XSD-Prüfung.“
   Der Ordner der Option ``xsd_dir`` fehlt, ist kein Ordner, nicht lesbar
   oder kein absoluter Pfad.
   Die Dateien werden ohne XSD-Prüfung verarbeitet; die
   Serveradministration korrigiert die Option.

„XSD „<Datei>“ nicht geladen und ignoriert: …“
   Die XSD-Datei ist nicht gültig, hat einen DOCTYPE oder bindet eine Datei
   ein, die nicht im selben Ordner liegt.
   Legen Sie die eingebundenen Dateien in denselben Ordner oder entfernen
   Sie die Datei.

„ohne XSD-Prüfung (kein Schema zum Namensraum „…“)“
   Nur eine Information: Für diese Version gibt es keine XSD-Datei.
