"""Portable, declarative templates. No code, commands, credentials or remote fetches."""
import copy
import json
import re
from templates import CHANNELS, GROUPS, SPACERS, RENAMES, OWNER, GROUP_ICONS, GROUP_RENAMES
from profiles import PROFILES
from icons import ICONS

MAX_BYTES = 256 * 1024
SCHEMA = 'teamspeak-forge-template/v1'
SPACER_NAME = re.compile(r'^\[(\*|c|l|r)?spacer[^\]]*\]')

def _text(v, label, limit=128):
    if not isinstance(v, str) or not v.strip() or len(v)>limit or any(ord(c)<32 for c in v):
        raise ValueError(f'{label}: ungültiger Text (maximal {limit} Zeichen).')
    return v

def validate(value):
    if not isinstance(value, dict): raise ValueError('Vorlage muss ein JSON-Objekt sein.')
    allowed={'schema','name','description','groups','channels','server_name','allow_temporary_channels','group_grants','ordered','group_profiles','owner_name','group_icons','rename_groups'}
    if set(value)-allowed: raise ValueError('Unbekannte Vorlagenfelder: '+', '.join(sorted(set(value)-allowed)))
    if value.get('schema')!=SCHEMA: raise ValueError('Unbekannte Vorlagenversion.')
    _text(value.get('name'),'Vorlagenname')
    if 'description' in value: _text(value['description'],'Beschreibung',2048)
    if 'server_name' in value: _text(value['server_name'],'Servername')
    if 'allow_temporary_channels' in value and type(value['allow_temporary_channels']) is not bool:
        raise ValueError('allow_temporary_channels muss true oder false sein.')
    if 'owner_name' in value:
        _text(value['owner_name'],'owner_name',30)
        if isinstance(value.get('groups'),list) and value['owner_name'] in value['groups']:raise ValueError('owner_name darf keine Vorlagengruppe sein.')
    if 'ordered' in value and type(value['ordered']) is not bool: raise ValueError('ordered muss true oder false sein.')
    groups=value.get('groups');channels=value.get('channels')
    if not isinstance(groups,list) or len(groups)>100: raise ValueError('groups: maximal 100 Namen.')
    for g in groups: _text(g,'Gruppenname')
    if len(set(groups))!=len(groups): raise ValueError('Doppelte Gruppennamen.')
    profiles=value.get('group_profiles',{})
    if not isinstance(profiles,dict) or any(g not in groups or p not in tuple(PROFILES) for g,p in profiles.items()):
        raise ValueError('group_profiles: Gruppe aus groups mit Profil '+' oder '.join(PROFILES)+'.')
    icons=value.get('group_icons',{})
    owner=value.get('owner_name')
    if not isinstance(icons,dict) or any((g not in groups and g!=owner) or i not in ICONS for g,i in icons.items()):
        raise ValueError('group_icons: Gruppe (oder owner_name) mit Icon '+', '.join(ICONS)+'.')
    renames=value.get('rename_groups',{})
    if not isinstance(renames,dict) or any(new not in groups for new in renames):raise ValueError('rename_groups: neuer Name muss in groups stehen.')
    for old in renames.values():_text(old,'rename_groups',30)
    if len(set(renames.values()))!=len(renames) or set(renames.values())&(set(groups)|{owner}):
        raise ValueError('rename_groups: alte Namen muessen eindeutig und nicht mehr in Benutzung sein.')
    grants=value.get('group_grants',{})
    if not isinstance(grants,dict) or any(actor not in groups for actor in grants):raise ValueError('group_grants: unbekannte Rolle.')
    for actor,targets in grants.items():
        if not isinstance(targets,list) or any(not isinstance(n,str) or n not in groups for n in targets):raise ValueError('group_grants: unbekannte Zielgruppe; Owner darf nicht vergeben werden.')
        if len(set(targets))!=len(targets) or actor in targets:raise ValueError('group_grants: doppelte Ziele oder Selbstvergabe.')
    if not isinstance(channels,list) or not 1<=len(channels)<=200: raise ValueError('channels: 1 bis 200 Einträge.')
    seen={};names=set();defaults=0
    for c in channels:
        if not isinstance(c,dict) or set(c)-{'id','name','description','parent','access','allowed_groups','default','muted','category','spacer','rename_from'}:
            raise ValueError('Unbekannte oder ungültige Channelfelder.')
        ident=c.get('id')
        if not isinstance(ident,str) or not re.fullmatch('[a-z][a-z0-9_-]{0,47}',ident) or ident in seen:
            raise ValueError('Channel-ID fehlt, ist doppelt oder ungültig.')
        _text(c.get('name'),'Channelname',128)
        if c['name'] in names: raise ValueError('Version 1 verlangt global eindeutige Channelnamen.')
        if 'description' in c and c['description']!='': _text(c['description'],'Channelbeschreibung',2048)
        parent=c.get('parent')
        if parent is not None and (not isinstance(parent,str) or parent not in seen):
            raise ValueError('Elternchannel muss vor dem Kind definiert sein.')
        for flag in ('default','muted','category','spacer'):
            if flag in c and type(c[flag]) is not bool: raise ValueError(flag+' muss true oder false sein.')
        access=c.get('access','public')
        if access not in ('public','restricted'): raise ValueError('access: public oder restricted.')
        allowed_groups=c.get('allowed_groups',[])
        if not isinstance(allowed_groups,list) or any(not isinstance(g,str) or g not in groups+['Server Admin'] for g in allowed_groups):
            raise ValueError('allowed_groups verweist auf unbekannte Gruppen.')
        if len(set(allowed_groups))!=len(allowed_groups): raise ValueError('Doppelte erlaubte Gruppen.')
        if access=='restricted' and not allowed_groups: raise ValueError('Geschützter Channel benötigt allowed_groups.')
        if access=='public' and allowed_groups: raise ValueError('Öffentlicher Channel darf keine allowed_groups enthalten.')
        if c.get('default') and (parent is not None or access!='public' or c.get('category')):
            raise ValueError('Standardchannel muss öffentlich, betretbar und auf oberster Ebene sein.')
        if parent is not None and seen[parent].get('spacer'): raise ValueError('Ein Spacer kann keine Unterchannels haben.')
        if c.get('spacer'):
            if parent is not None or access!='public' or c.get('default') or 'muted' in c or 'category' in c:
                raise ValueError('Spacer: oeffentlich, oberste Ebene, ohne default, muted und category.')
            if not SPACER_NAME.match(c['name']): raise ValueError('Spacername muss mit [spacer], [cspacer] oder [*spacer] beginnen.')
        if 'rename_from' in c: _text(c['rename_from'],'rename_from',128)
        defaults+=bool(c.get('default'));seen[ident]=c;names.add(c['name'])
    previous=[c['rename_from'] for c in channels if 'rename_from' in c]
    if len(set(previous))!=len(previous) or set(previous)&names:
        raise ValueError('rename_from muss eindeutig sein und darf keinem neuen Namen entsprechen.')
    if defaults>1: raise ValueError('Nur ein Standardchannel erlaubt.')
    return copy.deepcopy(value)

def loads(text):
    if len(text.encode('utf-8'))>MAX_BYTES: raise ValueError('Vorlage überschreitet 256 KiB.')
    def pairs(items):
        result={}
        for k,v in items:
            if k in result: raise ValueError('Doppelter JSON-Schlüssel: '+k)
            result[k]=v
        return result
    return validate(json.loads(text,object_pairs_hook=pairs))

def dumps(template): return json.dumps(validate(template),ensure_ascii=False,indent=2)

def structure(template):
    t=validate(template);nodes={c['id']:c['name'] for c in t['channels']}
    return t['groups'],[(c['name'],c.get('description',''),nodes.get(c.get('parent'))) for c in t['channels']]

def pending_settings(template):
    t=validate(template);pending=[]
    for k in ('server_name','allow_temporary_channels','group_grants','ordered','group_profiles','owner_name','group_icons','rename_groups'):
        if k in t: pending.append(dict(setting=k,desired=t[k]))
    for c in t['channels']:
        for k in ('default','muted','category','spacer','rename_from','access'):
            if k in c and (k=='access' and c[k]=='restricted' or k!='access'):
                pending.append(dict(channel=c['name'],setting=k,desired=c[k],allowed_groups=c.get('allowed_groups',[])))
    return pending

def example():
    return dict(schema=SCHEMA,name='Community Starter',description='Beispiel für einen öffentlichen Community-Server.',
        groups=['Community Member','Moderator'],channels=[
        dict(id='welcome',name='Willkommen',description='Ankommen und miteinander sprechen.',parent=None,access='public'),
        dict(id='lounge',name='Lounge',description='Gemeinsam Zeit verbringen.',parent=None,access='public')])

def paddy():
    ids={name:'channel_'+str(i) for i,(name,_,_) in enumerate(CHANNELS)}
    team=['Server Admin',GROUPS[0],GROUPS[1]]
    restricted={'▸ Admin Terminal':team[:2],'▸ Staff Only':team,
                '▸ Private Lobby':team+[GROUPS[6]],'▸ Recording':team+[GROUPS[5]],'▸ Co-Stream Booth':team+[GROUPS[5]]}
    result=dict(schema=SCHEMA,name='PaddyZockt Network',server_name='📡 PaddyZockt.fun Network',
                allow_temporary_channels=False,ordered=True,owner_name=OWNER,groups=list(GROUPS),channels=[],
                group_profiles={GROUPS[0]:'admin',GROUPS[1]:'moderator'},
                group_grants={GROUPS[0]:list(GROUPS[1:]),GROUPS[1]:[GROUPS[2],GROUPS[3]]})
    result['group_icons']=dict(GROUP_ICONS)
    result['rename_groups']=dict(GROUP_RENAMES)
    for name,desc,parent in CHANNELS:
        c=dict(id=ids[name],name=name,description=desc,parent=ids.get(parent),access='restricted' if name in restricted else 'public')
        if name in restricted:c['allowed_groups']=restricted[name]
        if name=='» AFK Node «':c['muted']=True
        if name=='» Gateway «':c['default']=True
        if name in SPACERS:c['spacer']=True
        if name in RENAMES:c['rename_from']=RENAMES[name]
        result['channels'].append(c)
    return validate(result)

AI_PROMPT='''Erstelle eine TeamSpeak-Servervorlage für TeamSpeak Forge. Frage zuerst nach Serverzweck, Sprache, Gruppen, Channelstruktur, Beschreibungen und gewünschten Zugängen. Frage konkret nach Standardchannel, AFK, Kategorien, privaten Bereichen und temporären Channels. Erfinde keine fehlenden Sicherheitsentscheidungen.
Gib danach ausschließlich JSON ohne Markdown aus. Schema: teamspeak-forge-template/v1.
Erlaubte oberste Felder: schema, name, description (optional), server_name (optional), allow_temporary_channels (optional bool), owner_name (optional, max. 30: neuer Name der bestehenden Owner-Gruppe; ihre Rechte und Mitglieder bleiben unveraendert), group_icons (optional: Objekt Gruppe oder owner_name -> eines von crown, shield, hammer, headset, sprout, robot, camera, lock; Gruppennamen dann ohne Emojis), rename_groups (optional: Objekt neuer Name -> bisheriger Name einer bestehenden Gruppe), ordered (optional bool: Reihenfolge der Channels wie in der Liste herstellen), group_profiles (optional: Objekt Gruppe -> "admin" oder "moderator"; nur Gruppen aus groups), groups (Liste eindeutiger Gruppennamen, max. 100), group_grants (optional: Objekt Rolle -> Liste vergebbarer Gruppen; Rollen und Ziele aus groups, keine Selbstvergabe, niemals Server Admin; nur explizit gewünschte Vergaben; Entzug bleibt geschützten Ownern vorbehalten), channels (1-200 Objekte).
Channel: id (eindeutig, Kleinbuchstaben/Ziffern/_/-, beginnt mit Buchstabe, max. 48), name (global eindeutig, max. 128 Zeichen), description (optional, max. 2048), parent (null oder ID eines vorher definierten Channels), access (public/restricted), allowed_groups (nur bei restricted, nicht leer; Gruppen aus groups oder Server Admin), default/muted/category/spacer (optional bool), rename_from (optional: bisheriger Name eines bestehenden Channels, der umbenannt werden soll). Ueberschriften als Spacer anlegen statt als Eltern-Channel: spacer true, parent null, access public, Name wie [cspacer1]UEBERSCHRIFT; Trennlinie als [*spacer1]_ mit eindeutiger Nummer. Maximal ein default, öffentlich, keine Kategorie, parent null. Keine Steuerzeichen. Keine unbekannten Felder.
Keine Befehle, Skripte, Zugangsdaten, Hostnamen oder API-Schlüssel einfügen. Die Vorlage ist eine Sollbeschreibung, keine Erlaubnis für Liveänderungen. Die vollständige Setup-Vorschau plant Struktur, Servername, Beschreibungen, Standardstatus, Stummschaltung, Kategorien und unterstützte Rechte gemeinsam. Managed-Zugänge werden benutzerbezogen gesetzt und benötigen für spätere Gruppenwechsel einen laufenden Abgleich; das Tool verlangt hierfür eine ausdrückliche Bestätigung. Vorlagenimport allein führt nichts aus. Ein Abgleich kann im geöffneten Manager laufen; ein dauerhaft laufender Serverdienst muss separat eingerichtet werden. Ohne Abgleich bleiben zuletzt gespeicherte Zugänge bestehen. Die Profile admin und moderator vergeben feste Verwaltungsrechte unterhalb der Owner-Rechte. Sichtbarkeit ist noch nicht umgesetzt. Explizite group_grants werden separat geplant; nicht geschachtelte Vergabemengen werden blockiert.
Beispiel:\n'''+dumps(example())
