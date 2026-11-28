"""Built-in Paddy template data. No executable setup workflow."""

CHANNELS = [
    ('[cspacer]📡 PADDYZOCKT.FUN NETWORK','Willkommen im Netz. Hier verbinden sich Pixel, Menschen und Chaos.',None),
    ('🛰️ UPLINK','',None),
    ('» Gateway «','Alle Verbindungen starten hier. AFK? Bleib trotzdem.','🛰️ UPLINK'),
    ('» AFK Node «','Verbindung aktiv. Nutzer nicht.','🛰️ UPLINK'),
    ('🎮 GAMING SECTOR','',None),
    ('▸ Public Server','Offen für alle. Randoms willkommen, Toxizität nicht.','🎮 GAMING SECTOR'),
    ('▸ Private Lobby','Nur für geladene Gäste.','🎮 GAMING SECTOR'),
    ('▸ Ranked Zone','Fokus. Kein Smalltalk. Nur Siege.','🎮 GAMING SECTOR'),
    ('▸ Casual Mode','Entspannt zocken ohne Druck.','🎮 GAMING SECTOR'),
    ('🎥 BROADCAST TOWER','',None),
    ('▸ LIVE ON AIR 🔴','Paddy streamt gerade. Leise bitte!','🎥 BROADCAST TOWER'),
    ('▸ Recording','YouTube wird gebaut. Nicht stören.','🎥 BROADCAST TOWER'),
    ('▸ Co-Stream Booth','Kollaboration läuft. Zutritt nur mit Invite.','🎥 BROADCAST TOWER'),
    ('▸ Cutting Room','Nachbearbeitung & Planung.','🎥 BROADCAST TOWER'),
    ('💬 SOCIAL HUB','',None),
    ('▸ Lounge','Reden, lachen, Unsinn erzählen.','💬 SOCIAL HUB'),
    ('▸ Late Night','Nur für die, die um 3 Uhr noch wach sind.','💬 SOCIAL HUB'),
    ('▸ Musikbox 🎵','Bot läuft. Requests willkommen.','💬 SOCIAL HUB'),
    ('🔧 SYSTEM CORE','',None),
    ('▸ Admin Terminal','Restricted Access. Du weißt wer du bist.','🔧 SYSTEM CORE'),
    ('▸ Staff Only','Wenn du fragst ob du rein darfst – nein.','🔧 SYSTEM CORE'),
    ('📁 ARCHIV','',None),
    ('▸ /dev/null','Was hier landet, existiert nicht mehr.','📁 ARCHIV'),
]

# Safe starter groups. Existing Server Admin is retained for ownership.
GROUPS = ['🛡️ Administrator','🔨 Moderator','🎧 Community Member',
          '🌱 Newcomer','🤖 Bot','🎥 Stream Guest','🔒 Private Access']
