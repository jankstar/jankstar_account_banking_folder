.. _releases-index:

==================
Versionshinweise
==================

8.2.0
=====

Umstellung auf Tryton 8.2.

* Tryton 8.2 (``trytond >=8.2, <8.3``); das Modul arbeitet wie in 8.0.0.
* Die Zahlungsjournale von Tryton 8.2 bieten zusätzlich pain.001.001.09 und
  pain.008.001.08; das Modul transportiert sie wie die anderen Versionen.
* Ein Benutzer mit dem Kennzeichen *Administrator* darf alle Funktionen des
  Moduls ohne Gruppen verwenden, nur für die Unternehmen des Benutzers;
  niemand löscht.
* Unternehmen an den Zeitplan-Aktionen wählen die Austauschverzeichnisse aus
  (beim Wählen der Methode trägt der Standard alle Unternehmen ein).
* Ein Fehler des Standards beim Lesen einer Auszugsdatei behält die Art des
  Fehlers (z. B. ``KeyError``) in der Meldung des Eintrags.
* *Banking-Austausch ausführen*, *Auszugsdateien abrufen (IN)* und
  *Zahlungsdateien bereitstellen (OUT)* prüfen die Rechte des Benutzers
  selbst.

8.0.0
=====

Erste Version, für Tryton 8.0.

* Austauschverzeichnisse mit Ordnern relativ zu einer Wurzel des Servers,
  für ein oder mehrere Unternehmen, wahlweise auf Bankkonten beschränkt;
  *Verzeichnisse prüfen*; archivieren, reaktivieren und kopieren statt
  löschen.
* Auszugsdateien (IN): abrufen, prüfen, zuordnen, importieren mit dem
  Standard-Assistenten *Kontoauszug importieren*, archivieren;
  Duplikatprüfung nach Inhalt und nach Merkmalen des Kontoauszugs;
  geprüftes Verschieben in den Archiv- oder Fehlerordner.
* Zahlungsdateien (OUT): die wartenden SEPA-Nachrichten bereitstellen und
  prüfen, genau ihre Bytes über einen Zwischenordner nach ``OUT_PAIN``
  exportieren, die Abholung prüfen oder bestätigen, archivieren; nie
  zweimal exportiert.
* Zeitplan-Aktionen *Kontoauszüge aus der Banking-Software verarbeiten
  (camt)* und *Zahlungen für die Banking-Software verarbeiten (pain)*
  (inaktiv installiert), der Menüeintrag *Banking-Austausch ausführen*,
  Benachrichtigungen der Ereignisse.
* Laufprotokoll *Banking-Läufe* mit offenen Fehlern und Quittieren.
* Optionale XSD-Prüfung gegen die Dateien der Option ``xsd_dir``;
  ZIP-Dateien werden nicht verarbeitet.
* Deutsche Übersetzung.
