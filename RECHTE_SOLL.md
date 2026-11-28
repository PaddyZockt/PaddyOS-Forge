# PaddyZockt – vereinbarte Sollrechte und Umsetzung 0.5.0

| Bereich | Soll | Umsetzung |
|---|---|---|
| Server Admin | Bleibt Owner | Gruppen-IDs ausdrücklich schützen; keine automatischen Owner-Gruppenänderungen |
| Gateway | Standardchannel | Vorlage auf oberster Ebene; bestehender eindeutig benannter Gateway kann im Rechteplan dorthin verschoben werden |
| AFK Node | Stumm | Hohe Sprechschwelle, individuelle Talk-Power-Sperren für nicht geschützte Nutzer, Sprecherflag zurücksetzen; Testserver-Abnahme offen |
| Kategorien | Nicht betretbar | Belegung 0 und Join-Sperren; Owner-Umgehungsrechte bleiben erhalten |
| Admin Terminal | Server Admin, Administrator | Kanalbezogene ACL-Matrix |
| Staff Only | Zusätzlich Moderator | Kanalbezogene ACL-Matrix |
| Private Lobby | Private Access oder Team | Kanalbezogene ACL-Matrix |
| Recording / Co-Stream Booth | Stream Guest oder Team | Kanalbezogene ACL-Matrix |
| Temporäre Channels | Nicht zulassen | Individuelle Sperren für nicht geschützte Nutzer, Dienstabgleich nötig; Owner-Ausnahme bleibt |
| Administrator | Moderator und Community-Gruppen vergeben, niemals Owner | Explizite group_grants; native Schwellen für geschachtelte Mengen; Owner-Schwellen bleiben unverändert |
| Moderator | Nur Community Member / Newcomer vergeben | Explizite group_grants |
| Normale Nutzer | Keine Gruppen-/Channelverwaltung | Gruppenvergabe/Entzug im expliziten Vergabeplan begrenzt; vollständige Channelverwaltungsprüfung offen |

Team: Server Admin, Administrator, Moderator. Administrator-Vergaben in der beigefügten Vorlage: Moderator, Community Member, Newcomer, Bot, Stream Guest und Private Access. Gruppenentzug wird nicht zusätzlich delegiert.

Sichtbarkeit, Bot-Ausnahmen und ein komplettes Administrator-Profil sind nicht hinreichend spezifiziert und werden nicht erfunden. Die gesetzten Konfigurationswerte werden rückgelesen; effektive Rechte müssen am separaten Testserver geprüft werden. Keine Liveänderungen während der Entwicklung.

Seit 0.5.5: Eingebaute Query-Identitäten sind vom Nutzer-Rechteabgleich ausgeschlossen. Positive kanalbezogene Owner-Ausnahmen können im Plan hinzukommen, bevor Sperren auf privaten Channels gesetzt werden; vorhandene Owner-Rechte werden nicht reduziert. Gruppenmitgliedschaften sind im Planexport enthalten.
