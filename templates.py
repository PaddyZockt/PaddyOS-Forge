"""Built-in Paddy template data. No executable setup workflow."""

# Flacher Aufbau mit Spacern: Trennlinie, zentrierte Ueberschrift, darunter die Channels.
TITLE = '[cspacer0]📡 PADDYZOCKT.FUN NETWORK'
CHANNELS = [
    (TITLE,'Willkommen im Netz. Hier verbinden sich Pixel, Menschen und Chaos.',None),
    ('» Gateway «','Alle Verbindungen starten hier. AFK? Bleib trotzdem.',None),
    ('» AFK Node «','Verbindung aktiv. Nutzer nicht.',None),
    ('[*spacer1]_','',None),
    ('[cspacer1]🎮 GAMING SECTOR','',None),
    ('▸ Public Server','Offen für alle. Randoms willkommen, Toxizität nicht.',None),
    ('▸ Private Lobby','Nur für geladene Gäste.',None),
    ('▸ Ranked Zone','Fokus. Kein Smalltalk. Nur Siege.',None),
    ('▸ Casual Mode','Entspannt zocken ohne Druck.',None),
    ('[*spacer2]_','',None),
    ('[cspacer2]🎥 BROADCAST TOWER','',None),
    ('▸ LIVE ON AIR 🔴','Paddy streamt gerade. Leise bitte!',None),
    ('▸ Recording','YouTube wird gebaut. Nicht stören.',None),
    ('▸ Co-Stream Booth','Kollaboration läuft. Zutritt nur mit Invite.',None),
    ('▸ Cutting Room','Nachbearbeitung & Planung.',None),
    ('[*spacer3]_','',None),
    ('[cspacer3]💬 SOCIAL HUB','',None),
    ('▸ Lounge','Reden, lachen, Unsinn erzählen.',None),
    ('▸ Late Night','Nur für die, die um 3 Uhr noch wach sind.',None),
    ('▸ Musikbox 🎵','Bot läuft. Requests willkommen.',None),
    ('[*spacer4]_','',None),
    ('[cspacer4]🔧 SYSTEM CORE','',None),
    ('▸ Admin Terminal','Restricted Access. Du weißt wer du bist.',None),
    ('▸ Staff Only','Wenn du fragst ob du rein darfst – nein.',None),
    ('[*spacer5]_','',None),
    ('[cspacer5]📁 ARCHIV','',None),
    ('▸ /dev/null','Was hier landet, existiert nicht mehr.',None),
]
SPACERS = {
    '[cspacer0]📡 PADDYZOCKT.FUN NETWORK',
    '[*spacer1]_',
    '[cspacer1]🎮 GAMING SECTOR',
    '[*spacer2]_',
    '[cspacer2]🎥 BROADCAST TOWER',
    '[*spacer3]_',
    '[cspacer3]💬 SOCIAL HUB',
    '[*spacer4]_',
    '[cspacer4]🔧 SYSTEM CORE',
    '[*spacer5]_',
    '[cspacer5]📁 ARCHIV',
}
# Neuer Name -> bisheriger Name (bestehende Channels werden umbenannt, nicht neu angelegt)
RENAMES = {
    '[cspacer0]📡 PADDYZOCKT.FUN NETWORK':'[cspacer]📡 PADDYZOCKT.FUN NETWORK',
    '[cspacer1]🎮 GAMING SECTOR':'🎮 GAMING SECTOR',
    '[cspacer2]🎥 BROADCAST TOWER':'🎥 BROADCAST TOWER',
    '[cspacer3]💬 SOCIAL HUB':'💬 SOCIAL HUB',
    '[cspacer4]🔧 SYSTEM CORE':'🔧 SYSTEM CORE',
    '[cspacer5]📁 ARCHIV':'📁 ARCHIV',
    '[*spacer1]_':'🛰️ UPLINK',
}

# Safe starter groups. Existing Server Admin is retained for ownership.
OWNER = 'Owner'
GROUPS = ['Administrator','Moderator','Community Member',
          'Newcomer','Bot','Stream Guest','Private Access']
GROUP_ICONS = {OWNER:'crown','Administrator':'shield','Moderator':'hammer','Community Member':'headset',
               'Newcomer':'sprout','Bot':'robot','Stream Guest':'camera','Private Access':'lock'}
# Neuer Name -> frueherer Name mit Emoji (das Symbol kommt jetzt als echtes Gruppenicon)
GROUP_RENAMES = {name:emoji+' '+name for name,emoji in zip(GROUPS,['🛡️','🔨','🎧','🌱','🤖','🎥','🔒'])}
