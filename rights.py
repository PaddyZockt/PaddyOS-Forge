"""Reviewed policy plans and an opt-in, server-bound channel ACL synchronizer.

No background work is started by importing this module. This implements configured
permission values, not a replacement for TeamSpeak's effective-permission engine.
"""
import copy
from datetime import datetime
from pathlib import Path
from template_model import validate
from services import inventory, digest, SetupFailure, error_codes
from query import QueryError

JOIN='i_channel_join_power'
NEEDED='i_channel_needed_join_power'
TALK='i_client_talk_power'
TALKER='b_client_set_flag_talker'
TEMP='b_channel_create_temporary'
WATCH=(JOIN,TALK,TALKER,TEMP)
LIMIT=1000

def is_system_client(record):
    return str(record.get('uid','')).lower() in {'serveradmin','serverquery'}


def rows(q,command,**fields):
    try:return q.run(command,**fields)
    except QueryError as exc:
        # TeamSpeak's empty-result code; permission/transport errors are not empty.
        if exc.code==1281:return []
        raise


def permission_map(raw,catalog):
    result={}
    for r in raw:
        name=r.get('permsid')
        if name is None:name=catalog.get(str(r.get('permid')))
        if not isinstance(name,str) or name not in catalog.values():raise ValueError('Unbekannte Rechte-ID; Rechteprüfung abgebrochen.')
        if name in result:raise ValueError('Doppelte Rechte-ID in Antwort.')
        try:
            result[name]=dict(value=int(r['permvalue']),skip=int(r.get('permskip',0)),negated=int(r.get('permnegated',0)))
        except (KeyError,ValueError,TypeError) as exc:raise ValueError('Unvollständige Rechteantwort.') from exc
    return result


def resolve_channels(state,template):
    nodes={};missing=[]
    for c in template['channels']:
        pid=nodes.get(c.get('parent')) if c.get('parent') else '0'
        hits=[r for r in state['channels'] if pid is not None and str(r['pid'])==pid and r['channel_name']==c['name']]
        if not hits and c.get('default'):
            hits=[r for r in state['channels'] if r['channel_name']==c['name']]
        if len(hits)!=1:
            missing.append(c['name']);nodes[c['id']]=None
        else:nodes[c['id']]=str(hits[0]['cid'])
    if missing:raise ValueError('Rechte erst nach eindeutiger Strukturauflösung: '+', '.join(missing))
    return nodes


def collect(q,template,protected_group_ids,progress=None):
    """A bounded snapshot; every failed read aborts, rather than granting by omission."""
    if progress:
        q=ProgressReads(q,progress)
    t=validate(template);state=inventory(q)
    protected={str(i) for i in protected_group_ids}
    regular=[g for g in state['groups'] if str(g['type'])=='1']
    if not protected or not protected<={str(g['sgid']) for g in regular}:
        raise ValueError('Bestehende Owner-Gruppen müssen explizit über reguläre Gruppen-IDs geschützt sein.')
    header=q.run('serverinfo')
    if len(header)!=1 or header[0].get('virtualserver_unique_identifier')!=state['uid']:
        raise ValueError('Serveridentität beim Lesen abweichend.')
    default_server_group=str(header[0].get('virtualserver_default_server_group',''))
    if default_server_group not in {str(g['sgid']) for g in regular}:
        raise ValueError('Standard-Servergruppe ist nicht eindeutig lesbar.')
    catalog={}
    for r in q.run('permissionlist'):
        if not r.get('permname') or not str(r.get('permid','')).isdigit():raise ValueError('Unvollständiger Rechtekatalog.')
        if str(r['permid']) in catalog or r['permname'] in catalog.values():raise ValueError('Mehrdeutiger Rechtekatalog.')
        catalog[str(r['permid'])]=r['permname']
    required=set(WATCH+(NEEDED,))
    if 'group_grants' in t:required.update(('i_group_needed_member_add_power','i_group_member_add_power','i_group_member_remove_power','i_group_needed_member_remove_power'))
    if not required<=set(catalog.values()):raise ValueError('Benötigte Rechte fehlen im Serverkatalog.')
    group_names={};members={};group_perms={}
    for g in regular:
        gid=str(g['sgid']);name=g['name']
        if name in group_names:raise ValueError('Reguläre Gruppen nicht eindeutig: '+name)
        group_names[name]=gid
        group_perms[gid]=permission_map(rows(q,'servergrouppermlist',sgid=gid),catalog)
        # Any administration-capable group is preserved, independently of its name.
        perms=group_perms[gid]
        if any(perms.get(p,{}).get('value',0)>0 for p in ('i_permission_modify_power','i_group_modify_power')):
            protected.add(gid)
        # The implicit default group cannot be enumerated through this API.
        # Read its actual memberships per database client below instead.
        group_members=[] if gid==default_server_group else rows(q,'servergroupclientlist',sgid=gid)
        invalid=[r for r in group_members if not str(r.get('cldbid','')).isdigit()]
        if invalid:
            keys=', '.join(sorted({str(k) for r in invalid for k in r}))
            raise ValueError(f'Unvollständige Gruppenmitgliedschaften (SGID {gid}; Antwortfelder: {keys}).')
        members[gid]=sorted({str(r['cldbid']) for r in group_members},key=int)
    for name in t['groups']:
        if name not in group_names:raise ValueError('Vorlagengruppe fehlt: '+name)
    channel_ids=resolve_channels(state,t)
    clients={};start=0
    while True:
        batch=rows(q,'clientdblist',start=start,duration=100)
        for index,r in enumerate(batch,1):
            if not str(r.get('cldbid','')).isdigit():
                keys=', '.join(sorted(str(k) for k in r))
                raise ValueError(f'Clientidentität fehlt (clientdblist, Zeile {start+index}; Antwortfelder: {keys}).')
            if not r.get('client_unique_identifier'):
                detail=rows(q,'clientdbinfo',cldbid=str(r['cldbid']))
                if len(detail)!=1 or str(detail[0].get('cldbid',''))!=str(r['cldbid']) or not detail[0].get('client_unique_identifier'):
                    raise ValueError('Clientidentität auch über clientdbinfo nicht verifiziert.')
                r=dict(r,client_unique_identifier=detail[0]['client_unique_identifier'])
            ident=str(r['cldbid'])
            if ident in clients:raise ValueError('Clientpagination wiederholt IDs.')
            clients[ident]=dict(uid=r['client_unique_identifier'])
        if len(clients)>LIMIT:raise ValueError('Rechteabgleich unterstützt höchstens 1000 Datenbankclients.')
        if len(batch)<100:break
        start+=100
    for client in clients:
        if is_system_client(clients[client]):continue
        actual=rows(q,'servergroupsbyclientid',cldbid=client)
        if not actual or any(not str(r.get('sgid','')).isdigit() for r in actual):
            raise ValueError('Gruppenzugehörigkeit nicht verifiziert für Datenbankclient '+client+'.')
        ids={str(r['sgid']) for r in actual}
        known={str(g['sgid']) for g in state['groups']}
        if not ids<=known:raise ValueError('Unbekannte Gruppe in Clientantwort.')
        persisted={gid for gid,ids2 in members.items() if gid!=default_server_group and client in ids2}
        actual_regular=ids&set(members)
        if actual_regular-{default_server_group}!=persisted:
            raise ValueError('Gruppenmitgliedschaften während Lesen geändert. Erneut prüfen.')
        if default_server_group in actual_regular:members[default_server_group].append(client)
    members[default_server_group].sort(key=int)
    all_members={i for ids in members.values() for i in ids}
    if not all_members<=set(clients):raise ValueError('Gruppen und Clientdatenbank sind inkonsistent; erneut prüfen.')
    protected_clients={i for g in protected for i in members[g]}
    if not protected_clients:raise ValueError('Kein Owner/Admin-Mitglied gefunden. Keine automatische Änderung.')
    direct_permissions={}
    for client in clients:
        if is_system_client(clients[client]):continue
        direct_permissions[client]=permission_map(rows(q,'clientpermlist',cldbid=client),catalog)
        if any(direct_permissions[client].get(p,{}).get('value',0)>0 for p in ('i_permission_modify_power','i_group_modify_power')):
            protected_clients.add(client)
    group_channels=q.run('channelgrouplist')
    channel_group_permissions={}
    for g in group_channels:
        if not str(g.get('cgid','')).isdigit():raise ValueError('Unvollständige Channelgruppen.')
        if str(g.get('type','1'))!='1':continue
        channel_group_permissions[str(g['cgid'])]=permission_map(rows(q,'channelgrouppermlist',cgid=g['cgid']),catalog)
    if not group_channels:raise ValueError('Channelgruppen fehlen.')
    info=q.run('serverinfo')
    if len(info)!=1 or info[0].get('virtualserver_unique_identifier')!=state['uid']:
        raise ValueError('Serveridentität während Lesen geändert.')
    details={}
    affected=[c for c in t['channels'] if c.get('access')=='restricted' or c.get('category') or c.get('muted')]
    if len(affected)*len(clients)>10000:raise ValueError('Zu viele Channel/Client-Kombinationen (maximal 10000).')
    for c in t['channels']:
        cid=channel_ids[c['id']]
        channel_info=q.run('channelinfo',cid=cid)
        if len(channel_info)!=1 or not channel_info[0].get('channel_unique_identifier'):raise ValueError('Eindeutige Channelinformationen fehlen.')
        stable={k:channel_info[0][k] for k in ('cid','pid','channel_name','channel_unique_identifier','channel_needed_talk_power','channel_maxclients','channel_flag_maxclients_unlimited','channel_flag_default') if k in channel_info[0]}
        details[cid]=dict(info=stable,permissions=permission_map(rows(q,'channelpermlist',cid=cid),catalog),clients={})
        if c in affected:
            for client in clients:
                if is_system_client(clients[client]):continue
                details[cid]['clients'][client]=permission_map(rows(q,'channelclientpermlist',cid=cid,cldbid=client),catalog)
    online=[]
    for r in q.run('clientlist',flags=('voice',)):
        if str(r.get('client_type'))!='0':continue
        dbid=str(r.get('client_database_id',''))
        if dbid not in clients or not str(r.get('clid','')).isdigit() or not str(r.get('cid','')).isdigit():
            raise ValueError('Online-Clientidentität fehlt.')
        online.append(dict(clid=str(r['clid']),cid=str(r['cid']),cldbid=dbid,is_talker=str(r.get('client_is_talker','0'))))
    client_permissions={}
    if 'allow_temporary_channels' in t:
        for client in clients:
            if client not in protected_clients and not is_system_client(clients[client]):
                client_permissions[client]=direct_permissions[client]
    return dict(uid=state['uid'],groups=group_names,group_permissions=group_perms,members=members,
                protected_groups=sorted(protected,key=int),protected_clients=sorted(protected_clients,key=int),
                channel_groups=channel_group_permissions,clients=clients,channels=channel_ids,
                details=details,client_permissions=client_permissions,server_name=info[0].get('virtualserver_name'),
                default_server_group=default_server_group,group_metadata={str(g['sgid']):dict(needed_add=int(g.get('n_member_addp',0)),needed_remove=int(g.get('n_member_removep',100)),needed_modify=int(g.get('n_modifyp',100))) for g in regular},
                direct_permissions=direct_permissions,default_channel_group=str(info[0].get('virtualserver_default_channel_group','')),online=sorted(online,key=lambda r:int(r['clid'])))


def plan_rights(snapshot,template):
    t=validate(template);s=snapshot;ops=[];blockers=[];matrix=[]
    def operation(command,fields,reason,phase=1):
        ops.append(dict(command=command,fields=fields,reason=reason,phase=phase))
    def permission(command,target,name,value,current,reason,phase=1):
        existing=current.get(name)
        wanted=dict(value=value,skip=0,negated=0)
        if command=='clientaddperm':wanted['skip']=1
        if existing==wanted:return
        fields=dict(target,permsid=name,permvalue=value)
        if command=='clientaddperm':fields.update(permskip=1)
        operation(command,fields,reason,phase)
    protected=set(s['protected_clients'])
    fallback=next((s['channels'][c['id']] for c in t['channels'] if c.get('default')),None)
    for c in t['channels']:
        cid=s['channels'][c['id']];detail=s['details'][cid];current=detail['permissions']
        restricted=c.get('access')=='restricted';category=c.get('category',False);muted=c.get('muted',False)
        if c.get('spacer'):
            # Ueberschrift/Trennlinie: nur Belegung 0, keine Rechte pro Benutzer (spart viele Befehle).
            if str(detail['info'].get('channel_maxclients'))!='0' or str(detail['info'].get('channel_flag_maxclients_unlimited'))!='0':
                operation('channeledit',dict(cid=cid,channel_maxclients=0,channel_flag_maxclients_unlimited=0),'Spacer nicht betretbar')
            continue
        if restricted:
            allowed_ids=set()
            for name in c['allowed_groups']:
                gid=s['groups'].get(name)
                if gid is None and name=='Server Admin':
                    # Die Owner-Gruppe darf umbenannt sein; gemeint sind die geschuetzten Gruppen.
                    for owner in s['protected_groups']:allowed_ids.update(s['members'].get(owner,[]))
                elif gid is None:blockers.append('Erlaubte Gruppe fehlt: '+name)
                else:allowed_ids.update(s['members'][gid])
            for client in protected:
                p=detail['clients'].get(client,{}).get(JOIN)
                if p and p['value']<1:
                    blockers.append(c['name']+': geschützter Admin '+client+' hat eine individuelle Zugangssperre; keine automatische Überschreibung.')
            if not protected<=allowed_ids:
                blockers.append(c['name']+': schließt geschützte Administratoren aus; Ownerrechte bleiben unverändert.')
        else:allowed_ids=set(s['clients'])
        if restricted or category:
            for gid,perms in s['group_permissions'].items():
                p=perms.get(JOIN,{})
                if p.get('skip') and p.get('value',0)>0 and gid not in s['protected_groups']:
                    blockers.append('Gruppe '+gid+': Join-Skip würde neue Nutzer vor dem Abgleich durchlassen.')
            default_group=s.get('default_channel_group')
            if default_group not in s['channel_groups']:
                blockers.append('Standard-Channelgruppe ist nicht eindeutig lesbar.')
            elif s['channel_groups'][default_group].get(JOIN,{}).get('value',0)>0:
                blockers.append('Standard-Channelgruppe erlaubt neuen Nutzern zu hohe Join-Stärke.')
            permission('channeladdperm',dict(cid=cid),JOIN,0,current,'Standardzugang begrenzen',0)
            permission('channeladdperm',dict(cid=cid),NEEDED,1,current,'Zugang nur mit kanalbezogener Freigabe',0)
            if restricted:
                for client in sorted(protected,key=int):
                    if is_system_client(s['clients'][client]) or client not in allowed_ids:continue
                    existing=detail['clients'].get(client,{}).get(JOIN)
                    if existing is None:
                        values=[s['group_permissions'][gid].get(JOIN,{}).get('value',0) for gid,ids in s['members'].items() if client in ids]
                        values.append(s['direct_permissions'].get(client,{}).get(JOIN,{}).get('value',0))
                        floor=max([1]+values)
                        permission('channelclientaddperm',dict(cid=cid,cldbid=client),JOIN,floor,detail['clients'].get(client,{}),
                                   'Owner-/Admin-Zugang durch positive Channel-Ausnahme erhalten',-1)
            for client in sorted(s['clients'],key=int):
                if client in protected or is_system_client(s['clients'][client]):continue
                allowed=client in allowed_ids and not category
                matrix.append(dict(cid=cid,channel=c['name'],cldbid=client,allowed=allowed))
                permission('channelclientaddperm',dict(cid=cid,cldbid=client),JOIN,int(allowed),
                    detail['clients'][client],'Zugang freigeben' if allowed else 'Zugang sperren',2 if allowed else 0)
        # Public means explicitly public, even when stale channel join ACLs remain.
        else:
            permission('channeladdperm',dict(cid=cid),NEEDED,0,current,'Öffentlicher Channel',2)
        if 'muted' in c:
            value=2147483647 if muted else 0
            if str(detail['info'].get('channel_needed_talk_power'))!=str(value):
                operation('channeledit',dict(cid=cid,channel_needed_talk_power=value),'AFK-Sprachschwelle setzen')
            if muted:
                for client,perms in detail['clients'].items():
                    if client in protected:continue
                    permission('channelclientaddperm',dict(cid=cid,cldbid=client),TALK,0,perms,'AFK-Sprachrecht begrenzen',0)
                    permission('channelclientaddperm',dict(cid=cid,cldbid=client),TALKER,0,perms,'AFK-Talker-Ausnahme begrenzen',0)
        if 'category' in c:
            wanted=0 if category else -1
            unlimited=0 if category else 1
            if str(detail['info'].get('channel_maxclients'))!=str(wanted) or str(detail['info'].get('channel_flag_maxclients_unlimited'))!=str(unlimited):
                operation('channeledit',dict(cid=cid,channel_maxclients=wanted,channel_flag_maxclients_unlimited=unlimited),'Kategorie-Belegung setzen')
        for client in s.get('online',[]):
            if client['cid']!=cid:continue
            if muted and client['is_talker']=='1':
                operation('clientedit',dict(clid=client['clid'],client_is_talker=0),'AFK-Sprecherstatus zurücksetzen',0)
            if (restricted or category) and client['cldbid'] not in protected and (category or client['cldbid'] not in allowed_ids):
                if not fallback or fallback==cid:
                    blockers.append('Öffentlicher Standardchannel als Ausweichziel fehlt.')
                else:operation('clientmove',dict(clid=client['clid'],cid=fallback),'Nicht berechtigten Nutzer in Standardchannel verschieben',0)
        if c.get('default') and str(detail['info'].get('pid','0'))!='0':
            # Verschieben geht nur mit channelmove; channeledit mit cpid scheiterte am echten Server.
            operation('channelmove',dict(cid=cid,cpid=0),'Standardchannel auf oberste Ebene verschieben',0)
        if c.get('default') and str(detail['info'].get('channel_flag_default'))!='1':
            operation('channeledit',dict(cid=cid,channel_flag_default=1),'Standardchannel setzen')
    if 'server_name' in t and s['server_name']!=t['server_name']:
        operation('serveredit',dict(virtualserver_name=t['server_name']),'Servername setzen')
    if 'allow_temporary_channels' in t:
        if t['allow_temporary_channels']:
            blockers.append('Automatisches Erteilen temporärer Channelrechte ist nicht unterstützt.')
        else:
            for client,perms in s['client_permissions'].items():
                permission('clientaddperm',dict(cldbid=client),TEMP,0,perms,'Temporäre Channels für normale Nutzer sperren',0)
    if 'group_grants' in t:
        delegation=plan_delegation(s,t)
        ops.extend(delegation['operations']);blockers.extend(delegation['blockers'])
    # Revocations precede grants. Every field was generated by this compiler.
    ops.sort(key=lambda o:o['phase'])
    return dict(version=1,server_uid=s['uid'],template_sha256=digest(t),baseline=digest(s),
                protected_groups=s['protected_groups'],protected_clients=s['protected_clients'],
                excluded_system_clients=sorted([i for i,r in s['clients'].items() if is_system_client(r)],key=int),
                membership_evidence=[dict(sgid=gid,name=name,client_ids=s['members'][gid]) for name,gid in s['groups'].items()],
                policy_access=[dict(channel=c['name'],allowed_groups=c.get('allowed_groups',[]),access=c.get('access','public'),category=c.get('category',False)) for c in t['channels']],
                online=copy.deepcopy(s.get('online',[])),client_identities={i:r['uid'] for i,r in s['clients'].items()},
                channel_identities={cid:dict(name=d['info'].get('channel_name'),uid=d['info'].get('channel_unique_identifier')) for cid,d in s['details'].items()},
                operations=ops,blockers=sorted(set(blockers)),access_matrix=matrix,
                effective_permissions_verified=False,
                notice='Gruppenänderungen wirken beim nächsten erfolgreichen Dienstabgleich. '
                       'Owner-Gruppen bleiben unverändert. Bestehende individuelle Owner-Rechte werden nicht reduziert; bei privaten Channels können positive Zugangs-Ausnahmen ergänzt werden. Vergabeschwellen anderer Gruppen nur gemäß expliziter Gruppenmatrix. '
                       'Nicht berechtigte Online-Nutzer werden in den öffentlichen Standardchannel verschoben. '
                       'Sichtbarkeit und ein vollständiges Administrator-Rechteprofil sind nicht umfasst. '
                       'Bei Dienststillstand bleiben zuletzt gespeicherte Zugänge bestehen; Gruppenänderungen werden dann nicht umgesetzt.')


class RightsWorkflow:
    def __init__(self,q,target,audit,template,protected_group_ids,progress=None):
        self.q=q;self.target=target;self.audit=audit;self.template=validate(template)
        self.protected_ids=tuple(str(i) for i in protected_group_ids)
        self.progress=progress
    def preview(self):return plan_rights(collect(self.q,self.template,self.protected_ids,self.progress),self.template)
    def apply(self,plan,backup_path,confirmation='',dry_run=True):
        current=self.preview()
        if current!=plan:raise ValueError('Rechte, Mitgliedschaften oder Vorlage geändert; neue Vorschau erforderlich.')
        if dry_run:return current
        if current['blockers']:raise PermissionError('Rechteplan ist blockiert: '+'; '.join(current['blockers']))
        phrase=f'RIGHTS {self.target.host}:{self.target.port}/{self.target.sid}'
        if confirmation!=phrase:raise PermissionError('Exakte Rechtebestätigung fehlt.')
        if not current['operations']:return dict(plan=current,applied=0,verified_configured_values=True)
        from services import Workflows
        Workflows(self.q,self.target,self.audit).backup(backup_path)
        if self.preview()!=plan:raise ValueError('Rechte während Backup geändert; neue Vorschau erforderlich.')
        return self.apply_verified(plan,backup_path)

    def apply_verified(self,plan,backup_path,recheck=True,verify=True):
        """Internal phase for a previously confirmed, backed-up template transaction.

        recheck/verify may only be disabled when the caller planned from a fresh read
        and runs its own full verification afterwards.
        """
        from backup_core import load_snapshot
        record=load_snapshot(backup_path)
        if (record.get('host'),record.get('port'),record.get('virtual_server_id'),record.get('server_uid'))!=(self.target.host,self.target.port,self.target.sid,plan['server_uid']):
            raise PermissionError('Verified backup does not belong to this plan target.')
        current=self.preview() if recheck else plan
        if current!=plan or current['blockers']:raise ValueError('Rights plan changed before writes.')
        self.audit.emit('rights_start',plan=digest(plan),count=len(plan['operations']))
        completed=0;op=None;index=0
        try:
            for index,op in enumerate(current['operations'],1):
                if self.progress:self.progress(f"Rechte setzen: {index}/{len(current['operations'])} · {op['command']}")
                if 'cid' in op['fields']:
                    cid=str(op['fields']['cid'])
                    identity=current['channel_identities'].get(cid)
                    actual=self.q.run('channelinfo',cid=cid)
                    if not identity or len(actual)!=1 or actual[0].get('channel_name')!=identity['name'] or actual[0].get('channel_unique_identifier')!=identity['uid']:
                        raise ValueError('Channelidentität geändert.')
                if 'cldbid' in op['fields']:
                    ident=str(op['fields']['cldbid'])
                    actual=rows(self.q,'clientdbinfo',cldbid=ident)
                    if len(actual)!=1 or actual[0].get('client_unique_identifier')!=current['client_identities'].get(ident):
                        raise ValueError('Client-Datenbankidentität geändert.')
                if op['command'] in ('clientmove','clientedit'):
                    expected=next(r for r in plan_snapshot_online(self.q) if r['clid']==op['fields']['clid'])
                    original=next((r for r in current.get('online',[]) if r['clid']==expected['clid']),None)
                    if original is None or original['cldbid']!=expected['cldbid'] or original['cid']!=expected['cid']:
                        raise ValueError('Online-Clientidentität geändert.')
                self.q.mutate(op['command'],**op['fields'])
                completed+=1
            if not verify:
                self.audit.emit('rights_written',count=completed)
                return dict(applied=completed,verified_configured_values=False)
            final=self.preview()
            if final['operations'] or final['blockers']:
                raise ValueError('Abschlussprüfung nicht sauber: Rechte oder Mitgliedschaften geändert.')
            self.audit.emit('rights_configured_values_verified',count=len(current['operations']))
            return dict(plan=final,applied=len(current['operations']),verified_configured_values=True)
        except Exception as exc:
            # Nur IDs, Rechtenamen und Fehlercodes protokollieren, keine Servertexte.
            target={k:v for k,v in (op['fields'] if op else {}).items() if k in ('cid','cpid','sgid','cldbid','clid','permsid')}
            self.audit.emit('rights_failed',error_type=type(exc).__name__,command=op['command'] if op else None,
                            step=index,total=len(current['operations']),target=target,**error_codes(exc))
            error=SetupFailure(backup_path)
            error.completed_operations=completed
            error.failed_command=op['command'] if op else None
            error.step=f"{index}/{len(current['operations'])}"
            error.target=target
            error.stage='apply_or_verify'
            raise error from exc


def plan_snapshot_online(q):
    return [dict(clid=str(r['clid']),cldbid=str(r['client_database_id']),cid=str(r.get('cid',''))) for r in q.run('clientlist') if str(r.get('client_type'))=='0' and 'client_database_id' in r]


class ProgressReads:
    def __init__(self,q,progress):self.q=q;self.progress=progress;self.count=0
    def run(self,command,**fields):
        self.count+=1
        self.progress(f'Rechte lesen: Abfrage {self.count} · {command}')
        return self.q.run(command,**fields)


def plan_delegation(s,t):
    """Compile nested grant sets to native thresholds, never editing Owner groups.

    Explicit policy governs granting only. Removal is not delegated here.
    Incomparable sets cannot be represented by one native scalar and are blocked.
    """
    rules=t['group_grants'];ops=[];blockers=[]
    unique=sorted({tuple(sorted(v)) for v in rules.values() if v},key=lambda a:(len(a),a))
    for a,b in zip(unique,unique[1:]):
        if not set(a)<=set(b):blockers.append('Gruppenvergaben sind nicht geschachtelt; native Vergabestärke wäre zu weitreichend.')
    if len(unique)>5:blockers.append('Maximal fünf geschachtelte Vergabestufen unterstützt.')
    levels={a:(i+1)*10 for i,a in enumerate(unique)}
    max_level=max(levels.values(),default=0)
    for name,gid in s['groups'].items():
        current=s['group_permissions'][gid].get('i_group_needed_member_add_power',{}).get('value',s['group_metadata'][gid]['needed_add'])
        if gid==s.get('default_server_group'):
            if any(name in targets for targets in rules.values()):
                blockers.append('Die automatische Standardgruppe kann nicht manuell vergeben werden: '+name)
            continue
        if gid in s['protected_groups']:
            if current<=max_level:blockers.append('Geschützte Gruppe '+gid+' hat eine zu niedrige Vergabeschwelle. Keine automatische Änderung.')
            continue
        desired=min((level for targets,level in levels.items() if name in targets),default=max_level+10)
        # Never make an unrelated existing group easier to assign.
        if name not in t['groups']:desired=max(current,desired)
        if current!=desired:
            ops.append(dict(command='servergroupaddperm',fields=dict(sgid=gid,permsid='i_group_needed_member_add_power',permvalue=desired,permnegated=0,permskip=0),
                reason='Vergabeschwelle gemäß expliziter Gruppenmatrix',phase=0))
    # Role removal is Owner-only. Newly created groups can otherwise retain
    # a Query-only removal threshold (100), locking native Server Admins out.
    owner_remove=[]
    for client in s['protected_clients']:
        direct=s['direct_permissions'].get(client,{}).get('i_group_member_remove_power')
        value=direct['value'] if direct is not None else max([0]+[
            s['group_permissions'][gid].get('i_group_member_remove_power',{}).get('value',0)
            for gid,ids in s['members'].items() if client in ids])
        owner_remove.append(value)
    removal_threshold=min(owner_remove,default=0)
    if removal_threshold<=0 or removal_threshold>100:
        blockers.append('Owner-Gruppenentzug ist nicht ausreichend verifiziert. Keine automatische Änderung der Entzugsschwellen.')
    else:
        for name in t['groups']:
            gid=s['groups'][name]
            if gid in s['protected_groups'] or gid==s.get('default_server_group'):continue
            current=s['group_permissions'][gid].get('i_group_needed_member_remove_power',{}).get('value',s['group_metadata'][gid]['needed_remove'])
            if current!=removal_threshold:
                ops.append(dict(command='servergroupaddperm',fields=dict(sgid=gid,permsid='i_group_needed_member_remove_power',permvalue=removal_threshold,permnegated=0,permskip=0),
                    reason='Rollenentzug durch geschützte Owner ermöglichen; normale Nutzer erhalten Entzugsstärke 0',phase=0))
    for client,perms in s['direct_permissions'].items():
        if client in s['protected_clients']:continue
        assigned={name for name,gid in s['groups'].items() if client in s['members'][gid]}
        targets=set().union(*(set(rules.get(name,[])) for name in assigned))
        desired=levels.get(tuple(sorted(targets)),0)
        if targets and tuple(sorted(targets)) not in levels:blockers.append('Nicht darstellbare kombinierte Vergaberollen für Client '+client)
        current=perms.get('i_group_member_add_power')
        wanted=dict(value=desired,skip=1,negated=0)
        if current!=wanted:
            ops.append(dict(command='clientaddperm',fields=dict(cldbid=client,permsid='i_group_member_add_power',permvalue=desired,permskip=1),
                reason='Gruppen vergeben: '+(', '.join(sorted(targets)) or 'keine'),phase=2 if desired else 0))
    for client,perms in s['direct_permissions'].items():
        if client in s['protected_clients']:continue
        if perms.get('i_group_member_remove_power')!=dict(value=0,skip=1,negated=0):
            ops.append(dict(command='clientaddperm',fields=dict(cldbid=client,permsid='i_group_member_remove_power',permvalue=0,permskip=1),
                reason='Gruppenentzug bleibt geschützten Ownern vorbehalten',phase=0))
    return dict(operations=ops,blockers=blockers)
