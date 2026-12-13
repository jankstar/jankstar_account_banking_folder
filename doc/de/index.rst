######################
Account Banking Folder
######################

.. rubric:: Einleitung

Das Modul *Account Banking Folder* tauscht Bankdateien zwischen Tryton und
einer Banking-Software über freigegebene Ordner aus. Es unterstützt die Verwaltung der Dateien.
Es werden für die Verarbeitung die Tryton Standard Module *Account Statement* und *Account Payment* verwendet.
Im Modul werden also die Bank-Dateien selbst nicht verarbeitet, sondern nur zwischen Tryton und der Banking-Software transportiert.

Die Banking-Software muss Dateien über freigegebene Ordner verarbeiten können (z. B. SFirm, StarMoney Business).
Es werden also über die Banking-Software diese Dateien entweder für Tryton zur Verfügung gestellt (Kontoauszüge) oder
Dateien von Tryton verarbeitet (Zahlungsdateien). Die Freigabe und Übertragung der Dateien an die Bank erfolgt ausschließlich über die Banking-Software.
Also Authentifizierung, Verschlüsselung und Kommunikation mit der Bank erfolgen ausschließlich über die Banking-Software.

Unterstützte Ordnerstruktur:

* **IN** – Kontoauszüge (camt.053, wahlweise camt.052 und camt.054), die
  die Banking-Software in den Auszugsordner ``IN_CAMT`` exportiert, werden
  abgerufen, geprüft und als Kontoauszüge in Tryton importiert;
* **OUT** – SEPA-Nachrichten von Tryton (pain.001 Überweisungen, pain.008
  Lastschriften) werden in den Zahlungsordner ``OUT_PAIN`` exportiert, wo
  die Banking-Software sie liest; 
  
Der Anwender autorisiert und sendet/empfängt die Bankdaten von der Bank 
ausschließlich über die Banking-Software.

IN und OUT sind aus Sicht von Tryton gemeint, wie die Namen der Ordner.
Die Banking-Software spricht umgekehrt: Sie *exportiert* die Kontoauszüge
und *liest* die Zahlungsdateien.

Dieses Modul funktioniert nur mit einer Banking-Software, die die Dateien über freigegebene Ordner austauscht.
Die Banking-Software muss separat durch den Anwender betrieben werden.

Dieses Modul wurde mit Unterstützung von Claude Code entwickelt – alle Anforderungen,
Spezifikationen, Tests, Korrekturen und Optimierungen wurden von Entwicklern durchgeführt.

Für dieses Programm wird keinerlei Gewährleistung übernommen.
Einzelheiten finden Sie in der GNU General Public License, Version 3 oder höher.

.. rubric:: Was das Modul nicht tut

Das Modul transportiert nur Dateien.
Es erstellt oder ändert nie eine Bankdatei, weder einen Kontoauszug noch
eine Zahlungsdatei:

* Kontoauszüge werden nur vom Standard-Assistenten *Kontoauszug importieren*
  (englisch *Import Statement*) gelesen; Prüfen und Festschreiben der
  Kontoauszüge geschieht im Standard;
* Zahlungsdateien sind die SEPA-Nachrichten des Standards, im Format, das am
  Zahlungsjournal gewählt ist; die Datei in ``OUT_PAIN`` enthält genau die
  Bytes der Nachricht; das Modul wählt nur den Dateinamen;
* das Abgleichen der Auszugspositionen mit offenen Posten übernimmt das
  Standardmodul *Account Statement Rule*, wenn es aktiviert ist.

Das Modul richtet die Banking-Software nicht ein und empfängt keine
Statusmeldungen der Bank (pain.002).

.. rubric:: Wie diese Dokumentation zu lesen ist

Jede Seite richtet sich an eine Rolle.
Namen von Menüeinträgen, Schaltflächen und Status stehen wie in der
deutschen Oberfläche; bei der ersten Nennung folgt die englische
Beschriftung in Klammern.

* :doc:`administration` – für die Buchhaltungsadministration:
  Serveroptionen, Ordner, Austauschverzeichnisse, Zeitplan-Aktionen, Rechte.
* :doc:`statements` – für die Anwender der Kontoauszüge: Auszugsdateien von
  der Banking-Software bis zum festgeschriebenen Kontoauszug.
* :doc:`payments` – für die Anwender der Zahlungen: vom Zahlungslauf bis zur
  Datei, die die Banking-Software sendet.
* :doc:`notifications` – was eine Benachrichtigung bedeutet und was zu tun
  ist.
* :doc:`troubleshooting` – typische Meldungen und wie sie behoben werden.
* :doc:`configuration` – technische Referenz der Serveroptionen und des
  Verhaltens der Funktionen.
* :doc:`releases` – Änderungen der Versionen.

.. toctree::
   :maxdepth: 2

   administration
   statements
   payments
   notifications
   troubleshooting
   configuration
   releases
