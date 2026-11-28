# Changelog

## 1.1.5 – 2026-11-28 (nur Beta)

### Neu
- **Automatische Updates über GitHub:** Die App sucht beim Start und alle 6 Stunden nach einer neuen Version
  (GitHub Releases, ohne Anmeldung), lädt sie im Hintergrund, prüft Größe und SHA-256-Prüfsumme und zeigt dann
  „Update verfügbar“ mit den Änderungen. „Jetzt installieren & neu starten“ aktualisiert sofort; bei „Später“
  wird das Update beim nächsten Beenden still installiert. Die normale Version nimmt nur normale Releases,
  die Beta auch Vorabversionen – jede nur ihren eigenen Installer.
- Einstellungen → Über → Updates: automatische Suche an/aus, „Jetzt nach Updates suchen“, Release-Seite.
- `build.ps1 -Publish`: veröffentlicht nach dem Build auf GitHub (Code pushen, Release mit Installer und
  Änderungen aus dem CHANGELOG; Beta als Vorabversion).

## 1.1.4 – 2026-11-28 (nur Beta)

### Behoben
- **Absturz (Zugriffsverletzung in Qt)**, vor allem auf Spielerliste, Instanzen, Bans/Listen, Mitgliedern und
  Massen-Ban: Tabellen meldeten Inhaltsänderungen als „Layout geändert“ ohne Vorankündigung. Der Sortier-/Filter-
  Proxy verlor dadurch seine Zeilenzuordnung und griff beim Malen oder bei Mausbewegungen auf freigegebenen Speicher
  zu. Änderungen werden jetzt korrekt als Datenänderung gemeldet; ein Stresstest prüft das in einem eigenen Prozess.

## 1.1.3 – 2026-10-09 (nur Beta)

### Geändert
- **2FA mit Authenticator-Apps** (Authy, Google Authenticator …): Ist ein E-Mail-Code verfügbar, wird er zuerst
  abgefragt, sonst der Code aus der Authenticator-App, zuletzt der Wiederherstellungscode. Mit
  „Stattdessen: …“ lässt sich die Methode wechseln; beim E-Mail-Code gibt es „Code erneut senden“
  (höchstens alle 30 Sekunden).

## 1.1.2 – 2026-10-05 (nur Beta)

### Geändert
- **Installer erkennt vorhandene Installationen** (über den Windows-Uninstall-Eintrag, notfalls am Standardordner)
  und aktualisiert sie an ihrem Ort – mit Hinweis „Version X gefunden in …, wird auf Y aktualisiert“.
- **Installationsordner frei wählbar** bei Neuinstallation (weiterhin ohne Adminrechte). Der Installer lehnt
  Laufwerks-Stammordner und nicht beschreibbare Ordner ab und fragt nach, wenn der Ordner schon fremde Dateien enthält.
- Deinstallation entfernt nur noch die eigenen Dateien, nie den ganzen gewählten Ordner.
- Einstellungen → Darstellung: Schriftgröße als feste Stufen (Klein, Normal, Groß, Sehr groß); Eckenradius
  entfernt (immer Standard); Farbfelder stehen direkt neben ihren Namen; Theme heißt nur noch „Dunkel“.
- Spielerliste: Untertitel ohne „wie in VRCX“.

## 1.1.1 – 2026-10-05 (nur Beta)

### Neu
- **Spielerliste** (wie „Player List“ in VRCX): Welt-Kopf mit Vorschaubild, Autor, Instanztyp, Region, Instanz-Nr.,
  Plattformen, Spielerzahl und Zeit in der Instanz, Beschreibung, Kapazität, Erstellt/Aktualisiert, Besuche.
  Tabelle mit Profilbild, Timer (Zeit seit Beitritt), Anzeigename und Rang in Vertrauensfarben, Status, Merkmale
  (Du, Gruppenmitglied, Freund, VRC+), Plattform, Sprachen, Bio-Links und eigener Notiz; sortier- und durchsuchbar.
  Doppelklick öffnet das Moderationspanel, Rechtsklick Profil, Website, Bio-Links und Kopieren.

## 1.1.0 – 2026-10-04 (nur Beta)

### Neu
- **Übersicht** (neue Startseite einer Gruppe, wie die Gruppenseite auf vrchat.com): Banner, Icon, Name, Online-/
  Mitgliederzahl, Kurzcode zum Kopieren, neueste Posts, nächstes Event, Sprachen, Links, Beschreibung und Regeln.
- **Events**: Gruppenkalender mit anstehenden/vergangenen Events; erstellen, bearbeiten, löschen
  (Titel, Beschreibung, Zeit, Kategorie, Sichtbarkeit, Sprachen, Plattformen, Benachrichtigung). Recht: Kalender verwalten.
- **Mitglieder als Karten** (wie VRCX): Banner, Profilbild und Name; Umschalter Liste/Karten, Suche, Rollenfilter
  und Aktionen gelten in beiden Ansichten.
- **Gruppeneinstellungen**: Sprachen über drei Auswahlfelder statt Texteingabe; Links als Liste mit Entfernen-Knopf
  und „Link hinzufügen“; **Icon und Banner ändern** – Bild hochladen (Icons werden quadratisch zugeschnitten) oder
  aus eigenen hochgeladenen Bildern wählen, übernommen mit „Speichern“.
- **Cache**: eigener Speicherort wählbar (vorhandene Bilder werden mitgenommen), „Standard wiederherstellen“,
  „Ordner öffnen“; „Cache leeren“ gut sichtbar.
- Über: GitHub-Link des Entwicklers.

## 1.0.9 – 2026-10-04 (nur Beta)

### Neu
- Login: Option „Passwort merken (automatisch neu anmelden)“ – standardmäßig aus. Wie bei VRCX meldet sich die App
  selbst neu an, wenn VRChat die Sitzung beendet (beim Start und während der Nutzung). Zusammen mit dem gemerkten
  2FA-Gerät ist dafür kein Code nötig. Das Passwort liegt DPAPI-verschlüsselt in der Datenbank, ist nie Teil von
  Exporten/Backups und wird bei „Abmelden + vergessen“, beim Entfernen des Accounts oder bei falschem Passwort gelöscht.

## 1.0.8 – 2026-10-04 (nur Beta)

### Neu
- Instanzen: Die aktuelle Instanz hat Tabs „Spieler“ und „Instanz-Infos“ – die Spielerliste bekommt den ganzen Platz.
- Moderationspanel: Knopf „Auf der Website ansehen“ öffnet das VRChat-Profil (vrchat.com) im Browser.
- Login: Das 2FA-Cookie („Gerät merken“) wird getrennt verschlüsselt gespeichert. Läuft die Sitzung bei VRChat ab,
  reicht beim nächsten Login das Passwort – ohne E-Mail-Code. „Abmelden + vergessen“ löscht es mit.

### Behoben
- Instanzen: Profilbilder von Spielern, die keine Gruppenmitglieder sind, fehlten; sie werden jetzt nachgeladen
  und zwischengespeichert.

## 1.0.7 – 2026-10-04

### Geändert
- Keine separaten Fenster mehr: Dialoge (Bestätigungen, 2FA, Rollen, Posts, Details, Fehler, Hinweise) erscheinen
  eingebettet und abgedunkelt im Hauptfenster; das Moderationspanel gleitet als Seitenleiste von rechts herein
  (Klick daneben oder Esc schließt es). Nur die Windows-Dateiauswahl und die Farbauswahl bleiben Systemdialoge.

## 1.0.6 – 2026-10-03

### Neu
- Massen-Ban: Eingabe auch kommagetrennt (Nutzer1, Nutzer2, Nutzer3), mischbar mit einer Zeile pro User.

## 1.0.5 – 2026-10-02

### Neu
- Massen-Ban: Testlauf-Checkbox (Standard: an). Prüft alle User wie beim echten Ban (Rechte, Rollenhierarchie),
  sendet aber nichts an VRChat und speichert nichts. Zum echten Bannen den Haken entfernen.

### Behoben
- Quellcode/Tests laufen immer im normalen Kanal; nur die gebaute EXE trägt den Beta-Kanal.

## 1.0.4 – 2026-10-02

### Neu
- Beta-Kanal: `build.ps1 -Beta` erzeugt eine vollständig getrennte Beta (eigener Name, AppId, Ordner, Daten)
  als ZIP zum Verschicken, mit Beta-Hinweis beim ersten Start und „BETA“-Abzeichen.

### Geändert
- Absturzberichte und App-Log sind jetzt auf Englisch.
- Installer und Uninstaller sind auf Englisch (inkl. der Frage zum Löschen persönlicher Daten).

## 1.0.3 – 2026-10-02

### Neu
- **Absturzberichte:** Native Abstürze (z. B. in Qt) werden mit Python-Stack aller Threads mitgeschrieben,
  ebenso Fehler aus Hintergrund-Threads und Qt-Warnungen. Wurde die App unerwartet beendet, entsteht beim nächsten
  Start automatisch ein Bericht (`%LOCALAPPDATA%\VRChatGroupManager\logs\crash`) und ein Hinweis mit
  „Bericht öffnen/kopieren“. Berichte enthalten keine Logins oder Tokens.
- **Sprache:** Deutsch und Englisch, wählbar unter *Einstellungen → Darstellung* (Standard: Systemsprache);
  Wechsel mit „Jetzt neu starten“. Weitere Sprachen brauchen nur noch eine zusätzliche Textdatei.

### Behoben
- Nativer Absturz (Zugriffsverletzung in Qt6Core): Pythons Speicherbereinigung konnte kurzlebige Qt-Objekte der
  Hintergrund-Aufgaben in einem Worker-Thread freigeben. Ergebnisse laufen jetzt über einen einzigen dauerhaften
  Dispatcher, und die Speicherbereinigung läuft nur noch im UI-Thread.
- Stack-Überlauf bei Fehlerketten: Der Fehlerdialog wird nie mehr verschachtelt geöffnet (höchstens einer
  gleichzeitig, Folgefehler landen nur im Log/Bericht).

## 1.0.2 – 2026-10-02

### Behoben
- Login: Enter im 2FA-Fenster hat „Abbrechen“ ausgelöst – das Fenster schloss sich und der Login ging verloren.
  Enter bestätigt jetzt den Code; ein Abbruch wird klar angezeigt. Doppeltes Absenden desselben Codes ist gesperrt.
- Einstellungen/Profil: Die Markierung im Tab-Umschalter blieb nach dem ersten Wechsel am falschen Tab stehen.
- Login-Ablauf wird im App-Log protokolliert (ohne Passwörter, Codes oder Tokens).

## 1.0.1 – 2026-10-02

### Behoben
- Absturzmeldung „Internal C++ object (QVariantAnimation) already deleted“ beim erneuten Überfahren von
  Karten, Buttons, Seitenleiste und Tabellenzeilen. Hover-Animationen werden jetzt pro Element wiederverwendet.

## 1.0.0 – 2026-10-02

Kompletter Neuaufbau als native Windows-App (PySide6) mit Installer.

### Neu
- Oberfläche im VRCX-Stil: einklappbare Seitenleiste mit gleitendem Indikator, Karten, Skeletons, Toasts,
  weiche Seitenwechsel und Hover-Übergänge; Bilder blenden beim Laden ein.
- Themes: Dunkel (VRCX), Hell, AMOLED-Schwarz, Nord, Mitternachtsblau; Akzent- und Einzelfarben, Schriftgröße,
  Eckenradius live änderbar; Themes als JSON exportieren/importieren; respektiert „Animationen reduzieren“.
- Automatik: Auto-Login mit letztem Account, Gruppen + Rechte werden automatisch geladen, letzte Gruppe öffnet sich,
  VRChat-Logordner wird automatisch gefunden, Aktualisierung nur der sichtbaren Seite.
- Dashboard, Ban-Liste (mit lokalen Gründen), Beitrittsanfragen, Einladungen, Rollen (CRUD, Rechte, Reihenfolge),
  Gruppeneinstellungen (inkl. Regeln), Ankündigung & Posts, Audit-Log mit Typen/Filtern/Seiten,
  Moderationsübersicht mit Case-IDs und CSV/JSON-Export.
- Rechteprüfung vor jeder Aktion (Gruppenrechte + Rollenhierarchie), ausgegraute Aktionen mit Begründung.
- Massen-Ban löst Usernamen/Links zu IDs auf und zeigt vor dem Bannen eine Vorschau.
- Datenbank (SQLite) mit Exportformat `.vrcgm` (ZIP + JSON) und täglicher automatischer Sicherung.
- Installer/Uninstaller (Inno Setup), Installation ohne Adminrechte, Update ohne Datenverlust.

### Sicherheit
- Sessions DPAPI-verschlüsselt; `accounts.json` aus dem Altbestand wird migriert und gelöscht.
- Tokens werden in Logs und Fehlerdetails geschwärzt.

### Entfernt
- customtkinter-Oberfläche und `vrchatapi`-SDK (Altbestand in `legacy/`).
