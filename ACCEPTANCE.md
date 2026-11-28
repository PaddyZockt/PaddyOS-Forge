# Abnahme 0.8.0

## Zuerst ohne Serveränderungen

1. Neu bauen, starten, Dry-Run eingeschaltet lassen.
2. Verbindung ausfüllen und die eigene Vorlage aktivieren (für Paddy: PaddyZockt).
3. Unter Einrichtung die Setup-Vorschau öffnen. Bestehende Owner-Gruppen ausdrücklich auswählen; auf Paddys bisherigem Server war das Gruppe 6.
4. Den vollständigen Plan mit Setup-Plan speichern exportieren. `blockers` muss leer sein. Die Vorschau nennt den Managed-Modus und dessen Abhängigkeit vom laufenden Abgleich.
5. Setup ausführen anklicken, während Dry-Run weiterhin aktiv ist. Das Ergebnis muss `dry_run: true` und `applied: 0` melden. Keine Objekte dürfen dadurch verändert werden.

Alte 64-/75-Operationen-Rechtepläne nicht wiederverwenden. Die vollständige Einrichtung läuft jetzt über Setup ausführen, nicht über die frühere einzelne ACL-Schaltfläche.

## Kontrollierter Live-Durchlauf nach Planprüfung

- Ein manuelles Backup aufbewahren. Dateiintegrität prüfen. Die echte Wiederherstellbarkeit ist noch nicht abgenommen.
- Mit der geschützten Owner-Identität im TS verbunden bleiben. Nur durchführen, wenn niemand auf den aktuellen Serverbetrieb angewiesen ist.
- Managed-Betriebsweise bewusst entscheiden: Gruppenwechsel werden erst beim erfolgreichen Abgleich umgesetzt. Forge muss dafür geöffnet/verbunden bleiben oder ein gesonderter Dienst laufen.
- Dry-Run ausschalten und Setup ausführen. Für Managed-Zugänge wird `SETUP+SYNC` verlangt. Vor Änderungen wird zusätzlich automatisch gesichert.
- Fortschritt abwarten; bei Fehler stoppen, Fehlerdetails/Protokoll speichern. Nicht blind wiederholen oder automatisch wiederherstellen.
- Erfolgsbericht verlangt keine verbleibenden Struktur-/Einstellungs-/ACL-Differenzen. `effective_permissions_verified` bleibt bewusst false.

## Danach mit echten TS-Identitäten prüfen

- Owner: alle vereinbarten privaten Bereiche erreichbar, Rollen weiterhin verwaltbar.
- Neue Gast-Identität: öffentliche Bereiche erreichbar, private/teambezogene Bereiche und Kategorien gesperrt; temporäre Channel-Erstellung gesperrt.
- Gateway ist Standardchannel auf oberster Ebene.
- AFK Node verhindert Sprache ohne verbleibenden Talkerstatus.
- Private Access öffnet Private Lobby, nicht Recording/Co-Stream.
- Stream Guest öffnet Recording/Co-Stream, nicht Private Lobby.
- Moderator: Staff Only erreichbar, Admin Terminal gesperrt; nur Community Member/Newcomer vergebbar.
- Administrator: Admin Terminal und vereinbarte Team-Bereiche erreichbar; Moderator/Community-Rollen vergebbar, Owner nicht.
- Rolle geben und entfernen: nach abgeschlossenem Abgleich Zugang erneut testen. Vor Ende eines Abgleichs ist noch kein konsistenter neuer Zustand zugesichert.
- Manager schließen: nur auf Testidentitäten prüfen, dass bestehende ACLs gespeichert bleiben und spätere Rollenänderungen noch NICHT automatisch wirken. Bei benötigtem Dauerbetrieb gesonderten Dienst einrichten.

## Einzelverwaltung getrennt

Wegwerfgruppe und leeren Wegwerfchannel erstellen, Text ändern, unterstütztes Recht setzen und wieder löschen. Standardchannel, befüllte Kategorien, Gruppen mit Mitgliedern und System-/Ownergruppen müssen vor unzulässiger Löschung geschützt sein. Ein Löschtest benötigt ein eigenes geprüften Backup und die Bestätigung DELETE.

## English

Build and start in dry-run mode. Activate your actual template; choose protected Owner groups. Preview full setup, save the plan and dry-run Apply setup (`applied=0`). Review blockers and Managed-mode limitations before any live approval. Live operation creates a backup and applies the transaction; stop on errors. Then test Owner/Guest/Private/Stream/Moderator/Administrator behavior with real clients, AFK, default channel, temporary-channel denial, role grant/revocation after sync, and separate disposable-object CRUD. Real restore is still a separate acceptance item.
