"""Template-specific diagnostics; no PaddyZockt names assumed."""
from template_model import validate, pending_settings

def analyze_template(report, template):
    from ui_base import valid_rows,cleaned
    t=validate(template);out=[]
    def add(s,a,m):out.append((s,a,m))
    info=valid_rows(report.get('serverinfo'),'virtualserver_name')
    if not info:add('UNGEPRÜFT','Server','Serverinformationen fehlen.')
    elif 'server_name' in t:
        name=info[0]['virtualserver_name'];add('OK' if name==t['server_name'] else 'ABWEICHUNG','Servername',name)
    else:add('INFO','Servername','Kein Sollname in der Vorlage festgelegt.')
    groups=valid_rows(report.get('groups'),'sgid')
    channels=valid_rows(report.get('channels'),'cid')
    for name in t['groups']:
        hits=[g for g in groups if str(g.get('type'))=='1' and cleaned(g.get('name',''))==name]
        add('OK' if len(hits)==1 else 'ABWEICHUNG' if hits else 'FEHLER','Gruppe',name+': '+('vorhanden' if len(hits)==1 else 'mehrdeutig' if hits else 'fehlt'))
    nodes={}
    for c in t['channels']:
        parent=nodes.get(c.get('parent')) if c.get('parent') else '0'
        hits=[r for r in channels if parent is not None and str(r.get('pid'))==parent and r.get('channel_name')==c['name']]
        nodes[c['id']]=str(hits[0]['cid']) if len(hits)==1 else None
        add('OK' if len(hits)==1 else 'ABWEICHUNG' if hits else 'FEHLER','Channel',c['name']+': '+('Pfad vorhanden' if len(hits)==1 else 'Pfad mehrdeutig' if hits else 'Pfad fehlt'))
        if c.get('default'):
            detail=report.get('channel_details',{}).get(nodes[c['id']],{})
            rows=valid_rows(detail.get('info'),'channel_flag_default')
            add('OK' if rows and rows[0]['channel_flag_default']=='1' else 'ABWEICHUNG' if rows else 'UNGEPRÜFT','Standardchannel',c['name'])
    for setting in pending_settings(t):
        add('UNGEPRÜFT','Soll-Einstellung',str(setting)+'; separate Rechte-Vorschau erforderlich, keine vollständige Wirksamkeitsabnahme.')
    if not groups or not channels:add('UNGEPRÜFT','Datenqualität','Gruppen- oder Channeldaten fehlen.')
    return out
