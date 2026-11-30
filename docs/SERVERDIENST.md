# TeamSpeak Forge ACL-Dienst – vorbereitet, nicht installiert

Der zusätzliche Python-Prozess kann unabhängig vom Windows-Manager laufen, beispielsweise im LXC auf Unraid mit Netzwerkzugriff auf den SSH-ServerQuery-Port. Er wird nicht in den TeamSpeak-/Pelican-Spielecontainer eingebaut. Diese Anleitung beschreibt die Vorbereitung; eine Installation oder Liveaktivierung wurde nicht durchgeführt.

## Vor jeder Liveaktivierung

Erst auf einem separaten TS3-Testserver prüfen: Ownerzugriff, Private Access ohne Stream Guest, Stream Guest ohne Private Access, beide Gruppen, Moderator, normales Mitglied, unbekannter neuer Nutzer, Gruppenentzug, Sprecherstatus im AFK-Channel, Kategorien, Gruppenvergabe und Dienstfehler. Die Unit-Tests sind keine echte TeamSpeak-Wirksamkeitsabnahme.

## Dateien vorbereiten

1. Im Manager aktive Vorlage und Owner-IDs über Rechte-Vorschau prüfen.
2. `Serverdienst vorbereiten` exportiert `acl.json` mit Host, Port, SID, Benutzername, geprüftem Fingerprint, Server-UID, geschützten Gruppen und Vorlage. **Kein Passwort.** Livebetrieb ist ausgeschaltet.
3. Für systemd sind `/opt/teamspeak-forge`, `/etc/teamspeak-forge` und `/var/lib/teamspeak-forge` vorgesehen. Ein eigener unprivilegierter Dienstnutzer `tsforge` benötigt Leserechte auf Code/Konfiguration und Schreibrechte nur auf sein Status-/Backupverzeichnis.
4. Abhängigkeiten aus `requirements.txt` in eine virtuelle Python-Umgebung installieren. `acl_service.py`, `rights.py`, `rights_transport.py`, `query.py`, `services.py`, `backup_core.py`, `template_model.py`, `templates.py`, `profiles.py`, `basic_rights.py` und `icons.py` müssen zusammenliegen. Am einfachsten den gesamten Quellordner übertragen.
5. Query-Passwort separat über `TSFORGE_QUERY_PASSWORD` bereitstellen. systemd-Vorlage: `service/query.env.example`, separat in `/etc/teamspeak-forge/query.env` mit restriktiven Rechten ablegen. Passwort weder in JSON noch in Befehlsargumenten speichern.

Die exportierte Konfiguration enthält Serverdaten und sollte ebenfalls nur berechtigten Administratoren zugänglich sein.

## Einmaliger Dry-Run

Mit einer korrekt vorbereiteten Umgebung:

```sh
/opt/teamspeak-forge/.venv/bin/python /opt/teamspeak-forge/acl_service.py --config /etc/teamspeak-forge/acl.json --state-dir /var/lib/teamspeak-forge
```

Ohne `--apply` gibt es keine Rechteänderungen und keine Backups. Das Ergebnis steht in `status.json`. `--watch` wiederholt den Abgleich nach Abschluss des vorherigen Zyklus; das konfigurierte Intervall ist eine zusätzliche Pause, keine garantierte maximale Reaktionszeit. Bei kleinen Servern können schon die seriellen Query-Abfragen Minuten dauern.

## Systemd-Vorlage

`service/teamspeak-forge-acl.service` ist eine vorbereitete Unit. Ihr ExecStart führt **nur Dry-Runs** aus. Sie hat keinen automatischen Neustart nach Fehlern. Kopieren/Installieren/Aktivieren der Unit ist nicht Bestandteil dieser Lieferung und wurde nicht ausgeführt.

## Livebetrieb – erst nach erfolgreicher Testserver-Abnahme

Livebetrieb benötigt gleichzeitig:

- bewusstes `live_enabled: true` in der vollständig geprüften Konfiguration;
- `--apply`;
- `--approved-policy` mit dem SHA256 der gesamten Konfiguration.

Den Hash kann man ohne Verbindung und ohne Passwort ausgeben:

```sh
/opt/teamspeak-forge/.venv/bin/python /opt/teamspeak-forge/acl_service.py --config /etc/teamspeak-forge/acl.json --state-dir /var/lib/teamspeak-forge --print-policy
```

Nach einer Änderung an der Konfiguration ist eine erneute Prüfung und ein neuer Hash nötig. Die spätere Livefreigabe gilt für die **Policy**, also auch für zukünftige Gruppen-/Nutzeränderungen innerhalb dieser Policy. Einzelne Nutzer werden nicht bei jedem Zyklus erneut manuell bestätigt.

Es gibt absichtlich keinen fertig aktivierten Live-Startbefehl in der Unit. Falls später freigegeben, müssen die geprüften Optionen gezielt in die Unit übernommen werden.

## Betrieb und Fehler

- `status.json`: letzter Zustand und Plan. `checking` bedeutet laufende Prüfung, nicht fertig geprüft. Zeitstempel überwachen.
- `acl-audit.jsonl`: lokale Ereignisse ohne Passwörter oder rohe Serverantworten.
- `backups/`: vor tatsächlichen Änderungen verifizierte Query-Snapshots. Unveränderte Zustände erzeugen keine wiederkehrenden Backups.
- Fehler stoppt den Dienst. Bei unklaren Schreibantworten keine automatische Wiederholung und kein automatischer Restore.
- Bei einem Prozessabsturz kann `acl-service.lock` zurückbleiben. Erst prüfen, dass kein Dienstprozess mehr läuft; dann bewusst die verwaiste Sperre entfernen. Nicht mehrere Instanzen mit verschiedenen Policies auf denselben Server richten.
- Zuletzt gespeicherte Freigaben bestehen bei Dienststillstand weiter. Entzogene Gruppen können bis zum nächsten erfolgreichen Abgleich Zugang behalten. Unberechtigte Online-Nutzer werden erst beim erfolgreichen Abgleich in den öffentlichen Standardchannel verschoben.
- Kein dauernder Windows-Manager nötig. Der zusätzliche Serverdienst selbst muss für den laufenden Abgleich verfügbar sein.
- Keine geplanten Backups: der Zeitzyklus prüft Rechte; Snapshots werden ausschließlich bei einer konkreten, aktiv freigegebenen Änderung erstellt.

## Nicht enthalten

Kein Installer, keine automatische Aktualisierung, kein laufender Dienst, keine abgeschlossene Windows-/Testserver-Abnahme. Keine automatische Wiederherstellung früherer Nutzerrechte bei Policyentfernung. Kein universelles Admin-Rechteprofil und keine vollständige Sichtbarkeitsverwaltung.
