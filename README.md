# VRChat Group Manager

Windows-Desktop-App zum Verwalten einer VRChat-Gruppe und zum Moderieren laufender Gruppen-Instanzen –
optisch an [VRCX](https://github.com/vrcx-team/VRCX) angelehnt, Oberfläche auf Deutsch.

## Installieren

1. `VRChatGroupManager-Setup-<version>.exe` ausführen (keine Adminrechte nötig).
   Installiert wird nach `%LOCALAPPDATA%\Programs\VRChat Group Manager`.
2. **Hinweis zu SmartScreen:** Der Installer ist nicht code-signiert. Windows zeigt beim ersten Start deshalb
   „Der Computer wurde durch Windows geschützt“. Über **Weitere Informationen → Trotzdem ausführen** geht es weiter.
3. Updates: einfach die neue Setup-Datei ausführen. Läuft die App, wird sie vorher sauber beendet.
   Logins, Moderationshistorie und Einstellungen bleiben erhalten.
4. Deinstallieren über *Einstellungen → Apps*. Der Uninstaller fragt, ob auch persönliche Daten
   (Logins, Moderationshistorie, Einstellungen, Cache) gelöscht werden sollen – Standard: **Nein**.

Die App ist eine native Windows-Anwendung (`VRChatGroupManager.exe`); es werden keine `.py`- oder `.bat`-Dateien
ausgeliefert oder ausgeführt.

## Bauen (ein Befehl)

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Das Skript legt `.venv` an, installiert die Abhängigkeiten, führt alle Tests aus, baut die App (PyInstaller, onedir),
startet die gebaute App testweise (Smoke-Test), installiert bei Bedarf Inno Setup per `winget` und erzeugt den
Installer. Am Ende wird der Pfad zur Setup-Datei ausgegeben (`dist\VRChatGroupManager-Setup-<version>.exe`).
Die Versionsnummer kommt ausschließlich aus `pyproject.toml`.

Optionen: `-Clean` (alles neu), `-SkipTests`, `-Beta`.

### Beta zum Verschicken

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1 -Beta
```

Erzeugt `dist-beta\VRChatGroupManager-Beta-<version>.zip` (Beta-Installer + README.txt in Englisch/Deutsch).
Die Beta ist vollständig von der normalen Version getrennt: eigener AppId, eigener Programmordner
(`…\Programs\VRChat Group Manager Beta`), eigene EXE (`VRChatGroupManagerBeta.exe`), eigene Daten
(`%APPDATA%\VRChatGroupManagerBeta`), eigener Mutex. Sie zeigt beim ersten Start im Anmeldefenster einen
Beta-Hinweis und trägt ein „BETA“-Abzeichen. `dist\` und eine installierte normale Version bleiben unberührt.

## Daten & Datenformat

| Was | Wo |
|---|---|
| Datenbank (SQLite, `vrcgm.db`) | `%APPDATA%\VRChatGroupManager` |
| Automatische Sicherungen (täglich, letzte 10) | `%APPDATA%\VRChatGroupManager\backups` |
| Bild-Cache, Logs (mit Rotation) | `%LOCALAPPDATA%\VRChatGroupManager` |

**Export:** *Einstellungen → Daten → Datenbank exportieren* erzeugt eine `.vrcgm`-Datei. Das ist ein normales
ZIP-Archiv mit `manifest.json` (Formatkennung `vrcgm-backup`, Formatversion, App-Version) und einer JSON-Datei pro
Tabelle (`data/mod_cases.json`, `data/ban_notes.json`, `data/settings.json`, `data/themes.json`, …).
Import wahlweise *zusammenführen* (ohne Duplikate) oder *ersetzen*.
Logins/Sessions sind **nie** im Export enthalten. Die Moderationshistorie lässt sich zusätzlich als CSV/JSON exportieren.

## Sprache

Deutsch und Englisch (*Einstellungen → Darstellung → Sprache*, Standard: Systemsprache). Neue Sprache:
`src/vrcgm/i18n/<code>.py` mit denselben Schlüsseln wie `de.py` anlegen und in `i18n/__init__.py` eintragen –
ein Test prüft Vollständigkeit und Platzhalter.

## Absturzberichte

Bei Abstürzen (auch nativen in Qt) schreibt die App einen Bericht nach
`%LOCALAPPDATA%\VRChatGroupManager\logs\crash\`. Beim nächsten Start erscheint ein Hinweis mit „Bericht öffnen“ /
„Bericht kopieren“; außerdem unter *Einstellungen → Daten → Absturzberichte*. Berichte enthalten keine Logins/Tokens.

## Sicherheit

- Passwörter werden nur mit „Passwort merken“ (opt-in, wie VRCX) gespeichert. Passwort und Sessions (Cookies) liegen mit Windows DPAPI verschlüsselt in der Datenbank und sind nicht Teil von Exporten.
- Eine alte `accounts.json` (Klartext) wird beim ersten Start übernommen, verschlüsselt und danach gelöscht.
- Cookies gehen nur an `vrchat.cloud`/`vrchat.com`, nie an CDN-Weiterleitungen; Logs enthalten keine Tokens.

## VRChat-API

Es gibt keine offizielle VRChat-API. Verwendet werden ausschließlich Endpunkte aus der Community-Spezifikation
([vrchatapi/specification](https://github.com/vrchatapi/specification)). Jede Aktion ist in der App sichtbar
gekennzeichnet: **VRCHAT API**, **LOCAL** (nur in diesem Tool) oder **⚠ NICHT VERFÜGBAR**
(z. B. Kick aus einer Instanz – dafür gibt es keinen Endpunkt).

## Entwicklung

```powershell
.venv\Scripts\python -m pytest -q                 # Tests (API-Mocks, Parser, Speicher, UI gegen Fake-API)
$env:PYTHONPATH="src"; .venv\Scripts\python -m vrcgm   # App aus dem Quellcode starten
.venv\Scripts\python tools\screenshots.py shots      # alle Seiten als PNG rendern (Fake-API, kein Login)
```

Struktur: `src/vrcgm/api` (Client, Endpunkte, Fehler), `core` (LogWatcher, Location-Parser, Rechte, Aktionen),
`storage` (SQLite, DPAPI, Export), `ui` (Fenster, Seiten, Widgets, Theme), `i18n` (alle Texte zentral).
Der Altbestand liegt unverändert in `legacy/`.
