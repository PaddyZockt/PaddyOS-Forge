# PaddyOS Forge

**TeamSpeak-3-Server automatisch einrichten:** Gruppen, Channels, Rechte, Rollen und Gruppenicons aus einer Vorlage. Mit Vorschau, bevor irgendetwas geändert wird.

> **Testversion 0.10.0.** An einem echten Server bisher nur vom Entwickler erprobt. Mach vor dem Einsatz ein eigenes Backup deines Servers.
> Inoffizielles Projekt, nicht mit TeamSpeak Systems verbunden. Lizenz: [MIT](LICENSE).

![Vorschau aller Änderungen](docs/images/vorschau.png)

## Was das Programm kann

- **Vier Schritte:** Verbinden, Vorlage wählen, Vorschau ansehen, einrichten.
- **Vorlagen** als lesbare JSON-Datei. Zwei sind dabei: ein einfaches Beispiel und das PaddyZockt-Netzwerk.
- **KI-Prompt:** kopieren, einer KI geben, ihre Fragen beantworten und die erzeugte Vorlage importieren.
- **Aufbau mit Spacern:** Überschriften und Trennlinien, feste Reihenfolge, bestehende Channels umbenennen und verschieben.
- **Rollen:** geschützte Owner-Gruppe, Profile für Administrator und Moderator, eigene 16×16-Gruppenicons.
- **Sicherheit:** Backup vor der ersten Änderung, Nachprüfung am Ende, Abbruch beim ersten Fehler. Vorhandene Channels und Gruppen werden beim Einrichten nicht gelöscht.
- Deutsch und Englisch, hell und dunkel.

![Vorlage wählen](docs/images/vorlage.png)

## Voraussetzungen

- Windows 10 oder 11
- Ein TeamSpeak-**3**-Server, den du verwaltest (TeamSpeak 6 ist noch nicht unterstützt)
- **SSH-ServerQuery** aktiviert (`query_protocols` enthält `ssh`, Standard-Port 10022) und das Passwort von `serveradmin`
- Für Gruppenicons muss der Dateiübertragungs-Port erreichbar sein (Standard 30033)

## Starten

**Fertiges Programm:** ZIP aus den [Releases](https://github.com/PaddyZockt/PaddyOS-Forge/releases) herunterladen, entpacken, `PaddyOSForge.exe` starten. Die Prüfsumme liegt als `.sha256` daneben.

> **Warnungen von Windows oder Virenscannern:** Die Datei ist noch nicht signiert. Windows SmartScreen kann deshalb warnen, und einzelne Virenscanner können sie melden (Version 0.9.0 wurde von Malwarebytes als `RiskWare.Downloader.Python` eingestuft). Schalte deinen Schutz dafür nicht ab. Nimm stattdessen den Weg über den Quellcode oder melde die Erkennung als [Issue](https://github.com/PaddyZockt/PaddyOS-Forge/issues).

**Aus dem Quellcode** (Python 3.12 oder neuer):

```powershell
py -3 -m pip install -r requirements.txt
py -3 manager.py
```

## Updates
Unten links **„Nach Updates suchen“**. Das fertige Programm sucht auch selbst (beim Start und alle 6 Stunden, abschaltbar unter Einstellungen) und fragt dafür nur die Release-Liste dieses Projekts bei GitHub ab. Installiert wird erst nach deinem Ja: Forge lädt das Paket, vergleicht die SHA-256-Prüfsumme, tauscht die Programmdateien und startet neu. Einstellungen und Backups bleiben. Versionen bis 0.9.2 haben noch keinen Updater und müssen einmal von Hand aktualisiert werden.

## Gut zu wissen

### Rollenwechsel brauchen einen Abgleich
Zugänge zu geschützten Channels werden **pro Benutzer** gesetzt. Bekommt später jemand eine Rolle oder verliert sie, wirkt das erst nach einem erneuten Abgleich:

- Häkchen „Danach Rollenwechsel automatisch abgleichen“ setzen: läuft, solange Forge geöffnet und verbunden ist.
- Oder den vorbereiteten [Serverdienst](docs/SERVERDIENST.md) selbst einrichten. Er wird nicht automatisch installiert.

Ohne Abgleich bleiben die zuletzt gesetzten Zugänge bestehen.

### Rollen bauen auf den Gast-Rechten auf
Bekommt jemand eine Servergruppe, nimmt TeamSpeak ihn aus der Gast-Gruppe. Forge gibt deshalb jeder Vorlagenrolle zuerst das, was Gäste auf deinem Server dürfen (ohne Verwaltungsrechte), und ergänzt nur, was der Rolle fehlt. Bis Version 0.9.1 fehlte das.

### Owner behalten alles
Die gewählte Owner-Gruppe wird nicht eingeschränkt. Sie kann auch Channels betreten, die für andere gesperrt sind. Ob Sperren wirken, prüfst du am besten mit einer zweiten Identität ([Prüfliste](docs/ABNAHME.md)).

### Backups enthalten sensible Daten
Backups, Pläne und Protokolle liegen unter `%LOCALAPPDATA%\PaddyZocktNetworkManager`. Gib sie nicht weiter. Das Passwort wird nie gespeichert. Die Wiederherstellung über Forge ist noch nicht an einem echten Server bestätigt, verlass dich zusätzlich auf das Backup deines Hosters.

## Vorlagen

| Feld | Bedeutung |
|---|---|
| `groups`, `channels` | Rollen und Channels in gewünschter Reihenfolge |
| `access`, `allowed_groups` | öffentlich oder nur für bestimmte Gruppen |
| `spacer`, `ordered` | Überschriften und feste Reihenfolge |
| `rename_from`, `rename_groups`, `owner_name` | Vorhandenes umbenennen |
| `group_grants`, `group_profiles`, `group_icons` | wer Rollen vergibt, Verwaltungsrechte, Icons |

Beispiele liegen im Ordner [examples](examples).

## Für Entwickler

```powershell
py -3 -m unittest discover -s tests
```

- `tools/einrichten.py`: Einrichten im Terminal, ändert erst nach Eingabe von `SETUP+SYNC`.
- `EXE_erstellen.bat`: Build auf dem eigenen PC. GitHub baut bei jedem Stand auf `main`; ein Tag wie `v0.9.1` legt einen Release-Entwurf an.
- Technische Referenzen: [docs/TECHNISCHE_QUELLEN.md](docs/TECHNISCHE_QUELLEN.md)

## English summary

PaddyOS Forge sets up a TeamSpeak 3 server (groups, channels, permissions, roles, group icons) from a JSON template over SSH ServerQuery. It previews every change, creates a backup first and verifies the result. German and English interface. Unofficial test release; use at your own risk.
