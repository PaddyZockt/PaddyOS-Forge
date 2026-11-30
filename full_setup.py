"""One approved template transaction: preflight, backup, structure, ACL, verification.
Managed ACL is an explicit mode. No hidden daemon installation or automatic rollback.
"""
import copy
from services import inventory, digest, Workflows, SetupFailure, error_codes
from template_model import validate
from rights import collect, plan_rights, RightsWorkflow
from profiles import PROFILES
from basic_rights import basic_rights
from icons import png, permission_value


def icon_operations(snapshot,template,owner_id):
    """Welche Gruppen brauchen noch ihr Icon? Verglichen wird als 32-Bit-Zahl ohne Vorzeichen."""
    result=[];blockers=[]
    for name,icon in template.get('group_icons',{}).items():
        gid=owner_id if name==template.get('owner_name') else snapshot['groups'].get(name)
        if gid is None:
            blockers.append('Gruppe fuer Icon fehlt: '+name);continue
        current=snapshot['group_permissions'][gid].get('i_icon_id',{}).get('value')
        if current is None or current%2**32!=permission_value(icon)%2**32:
            result.append(dict(group=name,sgid=gid,icon=icon))
    return result,blockers


def order_operations(rows,template,channel_ids):
    """Welche Channels muessen hinter welchen sortiert werden, damit die Vorlagenreihenfolge entsteht."""
    if not template.get('ordered'):return []
    result=[]
    for parent in dict.fromkeys(c.get('parent') for c in template['channels']):
        pid=channel_ids[parent] if parent else '0'
        siblings=[r for r in rows if str(r['pid'])==pid]
        # channel_order nennt den Vorgaenger (0 = ganz oben); daraus die aktuelle Kette bauen.
        following={str(r.get('channel_order','')):str(r['cid']) for r in siblings}
        chain=[];current='0'
        while current in following and following[current] not in chain:
            current=following[current];chain.append(current)
        chain+=[str(r['cid']) for r in siblings if str(r['cid']) not in chain]
        previous=None
        for c in template['channels']:
            if c.get('parent')!=parent:continue
            cid=channel_ids[c['id']];index=chain.index(cid)
            before=chain[index-1] if index else None
            wanted=channel_ids[previous] if previous else None
            if before!=wanted:
                chain.remove(cid)
                chain.insert(chain.index(wanted)+1 if wanted else 0,cid)
                result.append(dict(channel=c['id'],after=previous))
            previous=c['id']
    return result


def stable_structure(state):
    return dict(uid=state['uid'],groups=sorted((str(g['sgid']),g['name'],str(g['type'])) for g in state['groups']),
                channels=sorted((str(c['cid']),str(c['pid']),c['channel_name']) for c in state['channels']))

def closed(channel):
    """Channels, die schon beim Anlegen nicht betretbar sein duerfen."""
    return channel['access']=='restricted' or bool(channel.get('category') or channel.get('spacer'))


class ProjectedQuery:
    """Read-only model for not-yet-created objects. Existing reads stay live.
    Empty permissions are a planning model, not an assertion about server defaults.
    Actual defaults are collected after creation and must fit the reviewed plan.
    """
    def __init__(self,q,state,template):
        self.q=q;self.state=copy.deepcopy(state);self.created_groups={};self.created_channels={}
        self.group_ids={};self.channel_ids={};self.structure=[];self.edits=[]
        # Collected evidence is reused only inside this preview model. Each new
        # preview creates a fresh model; write-phase identity checks stay live.
        self.observed_channel_info={};self.permission_catalog=None
        groups={}
        for g in self.state['groups']:
            if str(g['type'])=='1':groups.setdefault(g['name'],[]).append(g)
        channels={}
        for c in self.state['channels']:channels.setdefault(c['channel_name'],[]).append(c)
        next_gid=max([int(g['sgid']) for g in state['groups']]+[0])+1
        next_cid=max([int(c['cid']) for c in state['channels']]+[0])+1
        self.group_renames=[]
        for name in template['groups']:
            matches=groups.get(name,[])
            old=template.get('rename_groups',{}).get(name)
            if not matches and old and groups.get(old):
                matches=groups[old]
                if len(matches)==1:
                    self.group_renames.append(dict(sgid=str(matches[0]['sgid']),old=old,new=name))
                    matches[0]['name']=name
            if len(matches)>1:raise ValueError('Ambiguous regular group: '+name)
            if matches:self.group_ids[name]=str(matches[0]['sgid'])
            else:
                gid=str(next_gid);next_gid+=1
                g=dict(sgid=gid,name=name,type='1',n_member_addp='100')
                self.state['groups'].append(g);self.created_groups[gid]=g;self.group_ids[name]=gid
                self.structure.append(dict(kind='group',name=name))
        for c in template['channels']:
            matches=channels.get(c['name'],[])
            renamed=False
            if not matches and c.get('rename_from'):
                matches=channels.get(c['rename_from'],[]);renamed=bool(matches)
            if len(matches)>1:raise ValueError('Ambiguous channel name: '+c['name'])
            parent=self.channel_ids[c['parent']] if c['parent'] else '0'
            if matches:
                existing=matches[0];cid=str(existing['cid'])
                if renamed:
                    self.edits.append(dict(channel=c['id'],fields=dict(channel_name=c['name'])))
                    existing['channel_name']=c['name']
                if str(existing['pid'])!=parent:
                    self.edits.append(dict(channel=c['id'],fields=dict(cpid=parent),parent=c['parent']))
                    existing['pid']=parent
            else:
                cid=str(next_cid);next_cid+=1
                row=dict(cid=cid,pid=parent,channel_name=c['name'],total_clients='0')
                self.state['channels'].append(row)
                self.created_channels[cid]=dict(cid=cid,pid=parent,channel_name=c['name'],
                    channel_description=c.get('description',''),channel_unique_identifier='projected-'+c['id'],
                    channel_flag_default='0',channel_needed_talk_power='0',channel_flag_maxclients_unlimited='0' if closed(c) else '1',channel_maxclients='0' if closed(c) else '-1')
                self.structure.append(dict(kind='channel',id=c['id'],name=c['name'],parent=c['parent'],description=c.get('description',''),
                    initially_closed=closed(c)))
            self.channel_ids[c['id']]=cid
    def run(self,command,**fields):
        if command=='permissionlist':
            result=self.q.run(command,**fields)
            self.permission_catalog=copy.deepcopy(result)
            return result
        if command=='servergrouplist':return copy.deepcopy(self.state['groups'])
        if command=='channellist':return copy.deepcopy(self.state['channels'])
        if command in ('servergrouppermlist','servergroupclientlist') and str(fields['sgid']) in self.created_groups:return []
        if command=='channelinfo':
            cid=str(fields['cid'])
            if cid in self.created_channels:return [copy.deepcopy(self.created_channels[cid])]
            result=copy.deepcopy(self.q.run(command,**fields))
            for edit in self.edits:
                if self.channel_ids[edit['channel']]!=cid or not result:continue
                if 'cpid' in edit['fields']:result[0]['pid']=edit['fields']['cpid']
                if 'channel_name' in edit['fields']:result[0]['channel_name']=edit['fields']['channel_name']
            self.observed_channel_info[cid]=copy.deepcopy(result)
            return result
        if command in ('channelpermlist','channelclientpermlist') and str(fields['cid']) in self.created_channels:return []
        return self.q.run(command,**fields)


def logical_operations(operations,snapshot,template):
    channel_names={str(cid):ident for ident,cid in snapshot['channels'].items()}
    group_names={str(gid):name for name,gid in snapshot['groups'].items()}
    result=[]
    for operation in operations:
        op=copy.deepcopy(operation)
        op.pop('reason',None);op.pop('phase',None)
        for key in ('cid','cpid'):
            if key in op['fields']:
                value=str(op['fields'][key]);op['fields'][key]=channel_names.get(value,'external:'+value)
        if 'sgid' in op['fields']:op['fields']['sgid']=group_names.get(str(op['fields']['sgid']),'unknown')
        result.append(digest(op))
    return result


def future_user_guards(snapshot,template):
    operations=[];blockers=[]
    guest=basic_rights(snapshot['group_permissions'].get(snapshot['default_server_group'],{}))
    for name in template['groups']:
        gid=snapshot['groups'][name]
        if gid in snapshot['protected_groups'] or gid==snapshot['default_server_group']:continue
        own=PROFILES.get(template.get('group_profiles',{}).get(name),{})
        for permission,value in guest.items():
            # Nur Fehlendes ergaenzen: eigene Einstellungen der Gruppe bleiben erhalten.
            if permission in own or permission in snapshot['group_permissions'][gid]:continue
            operations.append(dict(command='servergroupaddperm',fields=dict(sgid=gid,permsid=permission,permvalue=value,permskip=0,permnegated=0),
                reason=f'Grundrecht wie Gaeste: {name}'))
    for name,profile in template.get('group_profiles',{}).items():
        gid=snapshot['groups'][name]
        if gid in snapshot['protected_groups'] or gid==snapshot['default_server_group']:
            blockers.append('Rechteprofil nicht fuer Owner- oder Standardgruppe: '+name);continue
        for permission,value in PROFILES[profile].items():
            wanted=dict(value=value,skip=0,negated=0)
            if snapshot['group_permissions'][gid].get(permission)!=wanted:
                operations.append(dict(command='servergroupaddperm',fields=dict(sgid=gid,permsid=permission,permvalue=value,permskip=0,permnegated=0),
                    reason=f'Rechteprofil {profile}: {name}'))
    if template.get('allow_temporary_channels') is False:
        default=snapshot['channel_groups'].get(snapshot['default_channel_group'],{})
        if default.get('b_channel_create_temporary',{}).get('value',0)>0:
            blockers.append('Default channel group grants temporary-channel creation. Review this override before setup.')
        for gid,permissions in snapshot['group_permissions'].items():
            if gid in snapshot['protected_groups']:continue
            wanted=dict(value=0,skip=1,negated=0)
            if permissions.get('b_channel_create_temporary')!=wanted:
                operations.append(dict(command='servergroupaddperm',fields=dict(sgid=gid,permsid='b_channel_create_temporary',permvalue=0,permskip=1,permnegated=0),
                    reason='Deny temporary channels to current and future members of non-owner groups'))
    if template['groups']:
        powers=[]
        for client in snapshot['protected_clients']:
            direct=snapshot['direct_permissions'].get(client,{}).get('i_group_modify_power')
            power=direct['value'] if direct is not None else max([0]+[
                snapshot['group_permissions'][gid].get('i_group_modify_power',{}).get('value',0)
                for gid,ids in snapshot['members'].items() if client in ids])
            powers.append(power)
        threshold=min(powers,default=0)
        if threshold<=0 or threshold>100:blockers.append('Owner group modification power could not be verified.')
        else:
            for name in template['groups']:
                gid=snapshot['groups'][name]
                if gid in snapshot['protected_groups'] or gid==snapshot['default_server_group']:continue
                current=snapshot['group_permissions'][gid].get('i_group_needed_modify_power',{}).get('value',snapshot['group_metadata'][gid]['needed_modify'])
                if current!=threshold:
                    operations.append(dict(command='servergroupaddperm',fields=dict(sgid=gid,permsid='i_group_needed_modify_power',permvalue=threshold,permskip=0,permnegated=0),
                        reason='Keep template roles manageable by the protected Owner'))
    return operations,blockers


def owner_rename(groups,template,protected_ids):
    """Plant das Umbenennen der Owner-Gruppe. Nur der Name aendert sich."""
    wanted=template.get('owner_name')
    if not wanted:return None,[]
    if len(protected_ids)!=1:return None,['owner_name braucht genau eine ausgewaehlte Owner-Gruppe.']
    regular={str(g['sgid']):g['name'] for g in groups if str(g['type'])=='1'}
    gid=protected_ids[0]
    if regular.get(gid)==wanted:return None,[]
    if gid not in regular:return None,['Owner-Gruppe nicht gefunden.']
    if wanted in regular.values():return None,['Es gibt bereits eine andere Gruppe mit dem Namen '+wanted+'.']
    return dict(sgid=gid,old=regular[gid],new=wanted),[]


class TemplateSetupWorkflow:
    def __init__(self,q,target,audit,template,protected_ids,progress=None):
        self.q=q;self.target=target;self.audit=audit;self.template=validate(template)
        self.policy=copy.deepcopy(self.template)
        for channel in self.policy['channels']:
            if channel['access']=='restricted':channel.setdefault('category',False)
        self.protected_ids=tuple(str(i) for i in protected_ids);self.progress=progress
    def note(self,value):
        if self.progress:self.progress(value)
    def preview(self):
        state=inventory(self.q);model=ProjectedQuery(self.q,state,self.template)
        snapshot=collect(model,self.policy,self.protected_ids,self.progress)
        rights=plan_rights(snapshot,self.policy)
        guards,guard_blockers=future_user_guards(snapshot,self.template)
        catalog={r.get('permname') for r in model.permission_catalog}
        missing={g['fields']['permsid'] for g in guards}-catalog
        if missing:guard_blockers.append('Server permission catalog lacks: '+', '.join(sorted(missing)))
        # Descriptions and parent placement belong to the same explicit template.
        edits=[]
        for c in self.template['channels']:
            cid=model.channel_ids[c['id']]
            if cid not in model.created_channels and 'description' in c:
                info=model.observed_channel_info[cid]
                if len(info)!=1 or not info[0].get('channel_unique_identifier'):raise ValueError('Channel identity not verified.')
                if info[0].get('channel_description','')!=c['description']:
                    edits.append(dict(channel=c['id'],fields=dict(channel_description=c['description'])))
        edits.extend(copy.deepcopy(model.edits))
        order=order_operations(model.state['channels'],self.template,model.channel_ids)
        rename,rename_blockers=owner_rename(state['groups'],self.template,self.protected_ids)
        icons,icon_blockers=[],[]
        if self.template.get('group_icons'):
            if 'i_icon_id' not in catalog:icon_blockers.append('Server permission catalog lacks: i_icon_id')
            elif len(self.protected_ids)==1:icons,icon_blockers=icon_operations(snapshot,self.template,self.protected_ids[0])
            else:icon_blockers.append('Gruppenicons brauchen genau eine ausgewaehlte Owner-Gruppe.')
        identities={str(c['cid']):dict(name=c['channel_name']) for c in state['channels']}
        for cid in set(model.channel_ids.values())-set(model.created_channels):
            rows=model.observed_channel_info[cid]
            if len(rows)!=1 or not rows[0].get('channel_unique_identifier'):raise ValueError('Channel identity not verified.')
            identities[cid]['uid']=rows[0]['channel_unique_identifier']
        return dict(format='teamspeak-forge-full-setup/v1',target=dict(host=self.target.host,port=self.target.port,sid=self.target.sid),
            server_uid=state['uid'],template_sha256=digest(self.template),protected_ids=list(self.protected_ids),
            baseline=digest(stable_structure(state)),existing_identities=identities,
            structure=model.structure,channel_edits=edits,order_operations=order,owner_rename=rename,group_renames=model.group_renames,icon_operations=icons,
            projected_rights=rights,reviewed_effects=logical_operations(rights['operations'],snapshot,self.template),
            future_user_guards=guards,reviewed_guards=logical_operations(guards,snapshot,self.template),
            blockers=rights['blockers']+guard_blockers+rename_blockers+icon_blockers,access_mode='managed-client-acl',requires_continuous_sync=any(
                c['access']=='restricted' or c.get('category') or c.get('muted') for c in self.template['channels']) or 'group_grants' in self.template or 'allow_temporary_channels' in self.template,
            notice='Ordinary private channels are configured as joinable/unlimited after access restrictions; the schema has no custom capacity field. Managed ACL: the template is applied once. Later membership/new-user changes require a running, separately approved synchronizer. No service is installed by setup. Projected defaults are revalidated after object creation. Effective permissions require live acceptance.')
    def apply(self,plan,backup_path,confirmation='',dry_run=True,managed_ack=False):
        current=self.preview()
        if current!=plan:raise ValueError('Template, target or permissions changed. Create a new preview.')
        if dry_run:return dict(plan=current,dry_run=True,applied=0)
        if current['blockers']:raise PermissionError('Template setup blocked: '+'; '.join(current['blockers']))
        if current['requires_continuous_sync'] and not managed_ack:raise PermissionError('Managed ACL limitations must be explicitly acknowledged.')
        expected=f'SETUP {self.target.host}:{self.target.port}/{self.target.sid}'
        if confirmation!=expected:raise PermissionError('Explicit setup confirmation missing.')
        Workflows(self.q,self.target,self.audit).backup(backup_path)
        if self.preview()!=plan:raise ValueError('State changed during backup. Create a new preview.')
        self.audit.emit('full_setup_start',plan=digest(plan))
        stage='structure';completed=0;last=None
        try:
            before=inventory(self.q);model=ProjectedQuery(self.q,before,self.template)
            group_ids={name:gid for name,gid in model.group_ids.items() if gid not in model.created_groups}
            channel_ids={ident:cid for ident,cid in model.channel_ids.items() if cid not in model.created_channels}
            for item in current['structure']:
                self.note('Template setup: '+item['kind']+' '+item['name'])
                if item['kind']=='group':
                    last='servergroupadd';response=self.q.mutate(last,name=item['name'],type=1)
                    if len(response)!=1 or not str(response[0].get('sgid','')).isdigit():raise ValueError('New group ID not verified.')
                    gid=str(response[0]['sgid'])
                    if gid in {str(g['sgid']) for g in before['groups']} or gid in group_ids.values():raise ValueError('New group ID collides with an existing object.')
                    matching=[g for g in self.q.run('servergrouplist') if str(g['sgid'])==gid]
                    if len(matching)!=1 or matching[0]['name']!=item['name'] or str(matching[0]['type'])!='1':raise ValueError('Created group identity not verified.')
                    group_ids[item['name']]=gid
                else:
                    last='channelcreate';fields=dict(channel_name=item['name'],channel_description=item['description'],channel_flag_permanent=1,
                        cpid=channel_ids[item['parent']] if item['parent'] else '0')
                    if item['initially_closed']:fields.update(channel_maxclients=0,channel_flag_maxclients_unlimited=0)
                    response=self.q.mutate(last,**fields)
                    if len(response)!=1 or not str(response[0].get('cid','')).isdigit():raise ValueError('New channel ID not verified.')
                    cid=str(response[0]['cid'])
                    if cid in {str(c['cid']) for c in before['channels']} or cid in channel_ids.values():raise ValueError('New channel ID collides with an existing object.')
                    actual=self.q.run('channelinfo',cid=cid)
                    if len(actual)!=1 or actual[0].get('channel_name')!=item['name'] or not actual[0].get('channel_unique_identifier'):
                        raise ValueError('Created channel identity not verified.')
                    if item['initially_closed'] and (str(actual[0].get('channel_maxclients'))!='0' or str(actual[0].get('channel_flag_maxclients_unlimited'))!='0'):
                        raise ValueError('Closed staging of private/category channel not verified.')
                    channel_ids[item['id']]=cid
                completed+=1
            # Never continue configuration on a replaced existing channel.
            for ident,cid in channel_ids.items():
                old=current['existing_identities'].get(cid)
                actual=self.q.run('channelinfo',cid=cid)
                if len(actual)!=1 or not actual[0].get('channel_unique_identifier'):raise ValueError('Channel identity unavailable after creation.')
                if old and (actual[0].get('channel_name')!=old['name'] or actual[0]['channel_unique_identifier']!=old.get('uid')):raise ValueError('Existing channel was replaced.')
            stage='channel_configuration'
            for edit in current['channel_edits']:
                fields=dict(edit['fields']);cid=channel_ids[edit['channel']]
                if 'parent' in edit:fields['cpid']=channel_ids[edit['parent']] if edit['parent'] else 0
                last='channelmove' if 'cpid' in fields else 'channeledit'
                self.q.mutate(last,cid=cid,**fields);completed+=1
            stage='channel_order'
            # Reihenfolge aus dem echten Stand berechnen, nachdem alles angelegt und verschoben ist.
            for step in order_operations(self.q.run('channellist'),self.template,channel_ids):
                self.note('Template setup: Reihenfolge '+step['channel'])
                last='channeledit'
                self.q.mutate(last,cid=channel_ids[step['channel']],channel_order=int(channel_ids[step['after']]) if step['after'] else 0)
                completed+=1
            stage='group_rename'
            for rename in current['group_renames']+([current['owner_rename']] if current['owner_rename'] else []):
                self.note('Template setup: Gruppe umbenennen '+rename['new'])
                last='servergrouprename';self.q.mutate(last,sgid=rename['sgid'],name=rename['new'])
                if [g['name'] for g in self.q.run('servergrouplist') if str(g['sgid'])==rename['sgid']]!=[rename['new']]:
                    raise ValueError('Group rename not verified.')
                completed+=1
            stage='rights_preflight'
            actual=collect(self.q,self.policy,self.protected_ids,self.progress)
            rights=plan_rights(actual,self.policy)
            if rights['blockers']:raise PermissionError('; '.join(rights['blockers']))
            # Creation must not authorize new effects caused by unexpected defaults/races.
            reviewed=set(current['reviewed_effects'])
            if not set(logical_operations(rights['operations'],actual,self.template))<=reviewed:
                raise ValueError('Actual server defaults or membership changes require additional effects. Create a new full preview; no ACL writes were attempted.')
            guards,guard_blockers=future_user_guards(actual,self.template)
            if guard_blockers:raise PermissionError('; '.join(guard_blockers))
            if not set(logical_operations(guards,actual,self.template))<=set(current['reviewed_guards']):raise ValueError('Unreviewed future-user protection targets.')
            stage='future_user_protection'
            from rights import permission_map,rows
            guard_catalog={str(r['permid']):r['permname'] for r in self.q.run('permissionlist')} if guards else {}
            # Der Schreibschutz laesst als Grundrecht nur genau die Werte der Gast-Gruppe durch.
            self.q.base_allowed=frozenset(basic_rights(actual['group_permissions'].get(actual['default_server_group'],{})).items())
            by_group={}
            for guard in guards:by_group.setdefault(str(guard['fields']['sgid']),[]).append(guard)
            for gid,group_guards in by_group.items():
                for guard in group_guards:
                    last=guard['command'];self.q.mutate(last,**guard['fields']);completed+=1
                # Einmal je Gruppe zuruecklesen statt nach jedem einzelnen Recht.
                info=permission_map(rows(self.q,'servergrouppermlist',sgid=gid),guard_catalog)
                for guard in group_guards:
                    wanted=dict(value=guard['fields']['permvalue'],skip=guard['fields']['permskip'],negated=0)
                    name=guard['fields']['permsid']
                    if info.get(name)!=wanted:raise ValueError('Template group safeguard not verified: '+name)
                    actual['group_permissions'][gid][name]=wanted
                    if name=='i_group_needed_modify_power':actual['group_metadata'][gid]['needed_modify']=wanted['value']
            rights=plan_rights(actual,self.policy)
            stage='rights_apply'
            # Reuse the same mandatory backup for the complete transaction.
            rw=RightsWorkflow(self.q,self.target,self.audit,self.policy,self.protected_ids,self.progress)
            # Eben frisch gelesen und gleich danach komplett geprueft: nicht doppelt lesen.
            rw.apply_verified(rights,backup_path,recheck=False,verify=False)
            completed+=len(rights['operations'])
            stage='group_icons'
            uploaded=set()
            for item in current['icon_operations']:
                self.note('Template setup: Icon '+item['group'])
                if item['icon'] not in uploaded:
                    last='ftinitupload';self.q.upload_icon(png(item['icon']));uploaded.add(item['icon'])
                last='servergroupaddperm'
                # Neu angelegte Gruppen haben erst jetzt ihre echte ID.
                sgid=self.protected_ids[0] if item['group']==self.template.get('owner_name') else group_ids[item['group']]
                self.q.mutate(last,sgid=sgid,permsid='i_icon_id',permvalue=permission_value(item['icon']),permskip=0,permnegated=0)
                completed+=1
            stage='final_verification';final=self.preview()
            if final['structure'] or final['channel_edits'] or final['order_operations'] or final['owner_rename'] or final['group_renames'] or final['icon_operations'] or final['projected_rights']['operations'] or final['future_user_guards'] or final['blockers']:
                raise ValueError('Template final verification still contains differences.')
            self.audit.emit('full_setup_configured_values_verified',count=completed)
            return dict(applied=completed,configured_values_verified=True,effective_permissions_verified=False,
                        requires_continuous_sync=current['requires_continuous_sync'],backup=str(backup_path),plan=final)
        except Exception as exc:
            self.audit.emit('full_setup_failed',stage=stage,error_type=type(exc).__name__,command=last,**error_codes(exc))
            error=SetupFailure(backup_path);error.stage=stage;error.failed_command=last;error.completed_operations=completed
            raise error from exc
