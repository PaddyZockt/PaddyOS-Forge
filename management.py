"""Target-bound, backed-up management plans. No cascading deletes or retries."""
import copy
from pathlib import Path
from datetime import datetime
from services import inventory, digest, Workflows, SetupFailure
from rights import rows, permission_map

# Security administration is reserved for the template planner, never free-form input.
GROUP_PERMISSIONS={'i_channel_join_power','i_client_talk_power','b_channel_create_temporary',
                   'b_channel_create_permanent','b_channel_create_semi_permanent',
                   'b_channel_modify_name','b_channel_modify_description'}
CHANNEL_PERMISSIONS={'i_channel_needed_join_power','i_channel_needed_talk_power'}

def positive_id(value):
    if not str(value).isdigit() or int(value)<1:raise ValueError('Invalid object ID.')
    return str(int(value))

def text(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or any(ord(c)<32 or ord(c)==127 for c in value):
        raise ValueError('Invalid name or text.')
    return value

class ManagementWorkflow:
    def __init__(self,q,target,audit):self.q=q;self.target=target;self.audit=audit
    def catalog(self):
        raw=self.q.run('permissionlist')
        if not raw or any(not str(r.get('permid','')).isdigit() or not r.get('permname') for r in raw):
            raise ValueError('Permission catalog could not be verified.')
        result={str(r['permid']):r['permname'] for r in raw}
        if len(result)!=len(raw) or len(set(result.values()))!=len(raw):raise ValueError('Ambiguous permission catalog.')
        return result
    def group(self,state,gid):
        matches=[g for g in state['groups'] if str(g.get('sgid'))==gid]
        if len(matches)!=1 or str(matches[0].get('type'))!='1':raise PermissionError('Only regular server groups can be managed.')
        info=rows(self.q,'serverinfo')
        if len(info)!=1 or not info[0].get('virtualserver_default_server_group'):raise ValueError('Default group not verified.')
        g=matches[0]
        if gid==str(info[0]['virtualserver_default_server_group']) or g['name'] in ('Server Admin','Normal','Guest'):
            raise PermissionError('Built-in and default groups are protected.')
        perms=permission_map(rows(self.q,'servergrouppermlist',sgid=gid),self.catalog())
        if any(perms.get(p,{}).get('value',0)>0 for p in ('i_permission_modify_power','i_group_modify_power','b_virtualserver_permission_reset','b_serverinstance_modify_settings')):
            raise PermissionError('Privileged administration groups are protected.')
        members=rows(self.q,'servergroupclientlist',sgid=gid)
        if any(not str(r.get('cldbid','')).isdigit() for r in members):raise ValueError('Incomplete group memberships.')
        return dict(group=copy.deepcopy(g),permissions=perms,members=sorted({str(r['cldbid']) for r in members},key=int))
    def channel(self,state,cid):
        matches=[c for c in state['channels'] if str(c.get('cid'))==cid]
        if len(matches)!=1:raise ValueError('Channel not found.')
        info=rows(self.q,'channelinfo',cid=cid)
        if len(info)!=1 or not info[0].get('channel_unique_identifier') or 'channel_flag_default' not in info[0]:
            raise ValueError('Channel identity or default status not verified.')
        return dict(cid=cid,uid=info[0]['channel_unique_identifier'],name=info[0].get('channel_name'),
                    parent=str(matches[0]['pid']),default=str(info[0]['channel_flag_default']),
                    description=info[0].get('channel_description',''))
    def preview(self,operation,fields):
        if not isinstance(fields,dict):raise ValueError('Invalid fields.')
        fields=copy.deepcopy(fields);state=inventory(self.q);context={};op=None
        def keys(required,optional=()):
            if not set(required)<=set(fields) or not set(fields)<=set(required)|set(optional):raise ValueError('Invalid operation fields.')
        if operation=='group_create':
            keys({'name'});name=text(fields['name'],128)
            if name in {g['name'] for g in state['groups']}:raise ValueError('Group name already exists.')
            context['groups']=sorted((str(g['sgid']),g['name'],str(g['type'])) for g in state['groups'])
            op=dict(command='servergroupadd',fields=dict(name=name,type=1))
        elif operation=='channel_create':
            keys({'name','parent'},{'description'});name=text(fields['name'],128)
            if name in {c['channel_name'] for c in state['channels']}:raise ValueError('Channel name already exists.')
            parent=str(fields['parent'])
            if not parent.isdigit():raise ValueError('Invalid parent ID.')
            parent=str(int(parent));description=fields.get('description','')
            if not isinstance(description,str) or len(description)>2048 or any(ord(c)<32 or ord(c)==127 for c in description):raise ValueError('Invalid description.')
            if parent!='0':context['parent']=self.channel(state,parent)
            context['channels']=sorted((str(c['cid']),str(c['pid']),c['channel_name']) for c in state['channels'])
            op=dict(command='channelcreate',fields=dict(channel_name=name,channel_description=description,cpid=parent,channel_flag_permanent=1))
        elif operation in ('channel_delete','channel_edit','channel_permission'):
            keys({'id'}|({'name','description'} if operation=='channel_edit' else {'permission','value'} if operation=='channel_permission' else set()))
            cid=positive_id(fields['id']);fields['id']=cid;context['channel']=self.channel(state,cid)
            if operation=='channel_delete':
                if context['channel']['default']!='0':raise PermissionError('Default channels cannot be deleted.')
                if any(str(c['pid'])==cid for c in state['channels']):raise PermissionError('Channel has children. Delete or move them separately.')
                clients=self.q.run('clientlist')
                if any(str(c.get('cid'))==cid for c in clients) or int(next(c for c in state['channels'] if str(c['cid'])==cid).get('total_clients',-1))!=0:
                    raise PermissionError('Channel is occupied or occupancy is unknown.')
                op=dict(command='channeldelete',fields=dict(cid=cid,force=0))
            elif operation=='channel_edit':
                name=text(fields['name'],128);description=fields['description']
                if any(str(c['cid'])!=cid and c['channel_name']==name for c in state['channels']):raise ValueError('Channel name already exists.')
                if not isinstance(description,str) or len(description)>2048 or any(ord(c)<32 or ord(c)==127 for c in description):raise ValueError('Invalid description.')
                op=dict(command='channeledit',fields=dict(cid=cid,channel_name=name,channel_description=description))
            else:
                name,value=self.permission(fields,CHANNEL_PERMISSIONS)
                context['permissions']=permission_map(rows(self.q,'channelpermlist',cid=cid),self.catalog())
                op=dict(command='channeladdperm',fields=dict(cid=cid,permsid=name,permvalue=value))
        elif operation in ('group_delete','group_permission'):
            keys({'id'}|({'permission','value'} if operation=='group_permission' else set()))
            gid=positive_id(fields['id']);fields['id']=gid;context['group']=self.group(state,gid)
            if operation=='group_delete':
                if context['group']['members']:raise PermissionError('Group still has members. Remove memberships separately before deleting.')
                op=dict(command='servergroupdel',fields=dict(sgid=gid,force=0))
            else:
                name,value=self.permission(fields,GROUP_PERMISSIONS)
                op=dict(command='servergroupaddperm',fields=dict(sgid=gid,permsid=name,permvalue=value,permskip=0,permnegated=0))
        else:raise ValueError('Unsupported operation.')
        return dict(format='teamspeak-forge-management-plan/v1',target=dict(host=self.target.host,port=self.target.port,sid=self.target.sid),
                    server_uid=state['uid'],operation=operation,request=fields,context=context,write=op)
    def permission(self,fields,allowed):
        name=fields['permission'];value=fields['value']
        if name not in allowed or name not in self.catalog().values():raise PermissionError('Permission is not supported by this editor.')
        if type(value) is not int or not 0<=value<=2147483647 or (name.startswith('b_') and value not in (0,1)):
            raise ValueError('Invalid permission value.')
        return name,value
    def apply(self,plan,backup_path,confirmation='',dry_run=True):
        current=self.preview(plan['operation'],plan['request'])
        if current!=plan:raise ValueError('Object, permissions or memberships changed. Create a new preview.')
        if dry_run:return dict(plan=current,dry_run=True,applied=0)
        keyword='DELETE' if current['operation'].endswith('_delete') else 'APPLY'
        expected=f'{keyword} {self.target.host}:{self.target.port}/{self.target.sid}'
        if confirmation!=expected:raise PermissionError('Explicit confirmation missing.')
        Workflows(self.q,self.target,self.audit).backup(backup_path)
        if self.preview(plan['operation'],plan['request'])!=plan:raise ValueError('State changed during backup. Create a new preview.')
        self.audit.emit('management_start',operation=plan['operation'],plan=digest(plan))
        try:
            result=self.q.mutate(current['write']['command'],**current['write']['fields'])
            final=inventory(self.q);op=current['operation'];fields=current['request']
            if final['uid']!=current['server_uid']:raise ValueError('Server identity changed after management write.')
            if op=='group_delete' and any(str(g['sgid'])==str(fields['id']) for g in final['groups']):raise ValueError('Group deletion not verified.')
            if op=='channel_delete' and any(str(c['cid'])==str(fields['id']) for c in final['channels']):raise ValueError('Channel deletion not verified.')
            if op=='group_create':
                if len([g for g in final['groups'] if g['name']==fields['name'] and str(g['type'])=='1'])!=1:raise ValueError('Group creation not verified.')
            if op=='channel_create':
                if len([c for c in final['channels'] if c['channel_name']==fields['name'] and str(c['pid'])==str(int(fields['parent']))])!=1:raise ValueError('Channel creation not verified.')
            if op=='channel_edit':
                actual=self.channel(final,str(fields['id']))
                if actual['uid']!=current['context']['channel']['uid'] or actual['name']!=fields['name'] or actual['description']!=fields['description']:raise ValueError('Channel edit not verified.')
            if op.endswith('_permission'):
                cmd='channelpermlist' if op=='channel_permission' else 'servergrouppermlist'
                target={'cid' if op=='channel_permission' else 'sgid':str(fields['id'])}
                perms=permission_map(rows(self.q,cmd,**target),self.catalog())
                if perms.get(fields['permission'])!=dict(value=fields['value'],skip=0,negated=0):raise ValueError('Permission write not verified.')
            self.audit.emit('management_verified',operation=op)
            return dict(applied=1,configured_value_verified=True,result=result)
        except Exception as exc:
            self.audit.emit('management_failed',operation=plan['operation'],error_type=type(exc).__name__)
            error=SetupFailure(backup_path);error.stage='management_write_or_verify';error.failed_command=current['write']['command']
            raise error from exc
