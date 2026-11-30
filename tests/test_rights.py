import copy
import io
from contextlib import redirect_stderr
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from rights import collect,plan_rights,RightsWorkflow,JOIN,NEEDED,TALK,TALKER,TEMP
from services import Target,Audit,SetupFailure
from query import QueryError,Query
from rights_transport import validate_write
from template_model import SCHEMA
from acl_service import sync_once,validate_config,policy_digest,main
from test_safety import PAYLOAD
from profiles import PROFILES


def policy():
    return dict(schema=SCHEMA,name='ACL test',groups=['Private','Stream'],allow_temporary_channels=False,
        server_name='Test Community',channels=[
        dict(id='welcome',name='Welcome',parent=None,access='public',default=True),
        dict(id='private',name='Private Lobby',parent=None,access='restricted',allowed_groups=['Server Admin','Private']),
        dict(id='recording',name='Recording',parent=None,access='restricted',allowed_groups=['Server Admin','Stream']),
        dict(id='afk',name='AFK',parent=None,access='public',muted=True),
        dict(id='category',name='Category',parent=None,access='public',category=True)])

class RightsFake:
    def __init__(self):
        self.calls=[];self.writes=[];self.fail_write=False;self.error_on=None
        self.groups=[dict(sgid='6',name='Server Admin',type='1',n_member_addp='75'),dict(sgid='10',name='Private',type='1'),
                     dict(sgid='11',name='Stream',type='1'),dict(sgid='8',name='Guest',type='1')]
        self.members={'6':['100'],'10':['101','103'],'11':['102','103'],'8':['104']}
        self.clients={str(i):{'cldbid':str(i),'client_unique_identifier':'uid'+str(i)} for i in range(100,105)}
        names=[JOIN,NEEDED,TALK,TALKER,TEMP,'i_permission_modify_power','i_group_modify_power','i_group_needed_member_add_power','i_group_member_add_power','i_group_member_remove_power','i_group_needed_member_remove_power','i_group_needed_modify_power']
        names+=sorted({p for profile in PROFILES.values() for p in profile}-set(names))+['i_icon_id']
        self.catalog=[dict(permid=str(i+1),permname=n) for i,n in enumerate(names)]
        self.gp={g['sgid']:{} for g in self.groups}
        self.gp['6']={JOIN:dict(value=75,skip=1,negated=0),'i_permission_modify_power':dict(value=75,skip=0,negated=0)}
        self.gp['6']['i_group_member_remove_power']=dict(value=75,skip=0,negated=0)
        self.gp['6']['i_group_modify_power']=dict(value=75,skip=0,negated=0)
        self.cgp={'8':{},'5':{JOIN:dict(value=75,skip=0,negated=0)}}
        self.channels=[dict(cid=str(i+1),pid='0',channel_name=c['name']) for i,c in enumerate(policy()['channels'])]
        self.info={r['cid']:dict(cid=r['cid'],pid=r['pid'],channel_name=r['channel_name'],channel_unique_identifier='channel-uid-'+r['cid'],channel_flag_default='1' if r['cid']=='1' else '0',
                              channel_needed_talk_power='0',channel_maxclients='-1',channel_flag_maxclients_unlimited='1',seconds_empty='100') for r in self.channels}
        self.cp={r['cid']:{} for r in self.channels};self.ccp={};self.clientp={}
        self.server_name='Before';self.uid='server-uid';self.defaultcg='8'
        self.online=[dict(clid='1',cid='2',client_type='0',client_database_id='104',client_is_talker='0'),
                     dict(clid='2',cid='4',client_type='0',client_database_id='102',client_is_talker='1')]
    def permrows(self,m):
        return [dict(permsid=n,permvalue=str(p['value']),permskip=str(p['skip']),permnegated=str(p['negated'])) for n,p in m.items()]
    def run(self,cmd,**kw):
        self.calls.append((cmd,copy.deepcopy(kw)))
        if self.error_on==cmd:raise QueryError(2568,'insufficient permissions')
        if cmd=='servergrouplist':return copy.deepcopy(self.groups)
        if cmd=='channellist':return copy.deepcopy(self.channels)
        if cmd=='serverinfo':return [dict(virtualserver_unique_identifier=self.uid,virtualserver_name=self.server_name,virtualserver_default_channel_group=self.defaultcg,virtualserver_default_server_group='8')]
        if cmd=='permissionlist':return copy.deepcopy(self.catalog)
        if cmd=='servergrouppermlist':return self.permrows(self.gp[str(kw['sgid'])])
        if cmd=='servergroupsbyclientid':return [dict(sgid=g,cldbid=str(kw['cldbid'])) for g,ids in self.members.items() if str(kw['cldbid']) in ids]
        if cmd=='servergroupclientlist':return [dict(cldbid=i) for i in self.members[str(kw['sgid'])]]
        if cmd=='clientdbinfo':return [copy.deepcopy(self.clients[str(kw['cldbid'])])]
        if cmd=='clientdblist':return copy.deepcopy(list(self.clients.values())[kw['start']:kw['start']+kw['duration']])
        if cmd=='channelgrouplist':return [dict(cgid=g,type='1') for g in self.cgp]
        if cmd=='channelgrouppermlist':return self.permrows(self.cgp[str(kw['cgid'])])
        if cmd=='channelinfo':
            self.info[str(kw['cid'])]['seconds_empty']=str(int(self.info[str(kw['cid'])]['seconds_empty'])+1)
            return [copy.deepcopy(self.info[str(kw['cid'])])]
        if cmd=='channelpermlist':return self.permrows(self.cp[str(kw['cid'])])
        if cmd=='channelclientpermlist':return self.permrows(self.ccp.get((str(kw['cid']),str(kw['cldbid'])),{}))
        if cmd=='clientpermlist':return self.permrows(self.clientp.get(str(kw['cldbid']),{}))
        if cmd=='clientlist':return copy.deepcopy(self.online)
        raise AssertionError(cmd)
    def tune_throttle(self):return 0
    def upload_icon(self,data):self.calls.append(('upload_icon',{'size':len(data)}));self.uploads=getattr(self,'uploads',[])+[data]
    def snapshot(self):self.calls.append(('snapshot',{}));return PAYLOAD
    def mutate(self,cmd,**kw):
        validate_write(cmd,kw,getattr(self,'base_allowed',()))
        self.calls.append((cmd,copy.deepcopy(kw)));self.writes.append((cmd,copy.deepcopy(kw)))
        if self.fail_write:raise ConnectionError('lost')
        if cmd in ('channeladdperm','channelclientaddperm','clientaddperm'):
            if cmd=='channeladdperm':dest=self.cp[str(kw['cid'])]
            elif cmd=='channelclientaddperm':dest=self.ccp.setdefault((str(kw['cid']),str(kw['cldbid'])),{})
            else:dest=self.clientp.setdefault(str(kw['cldbid']),{})
            dest[kw['permsid']]=dict(value=kw['permvalue'],skip=kw.get('permskip',0),negated=0)
        elif cmd=='channelmove':
            cid=str(kw['cid']);self.info[cid]['pid']=str(kw['cpid'])
            next(c for c in self.channels if c['cid']==cid)['pid']=str(kw['cpid'])
        elif cmd=='channeledit':
            # Am echten Server am 20.10.2026 abgelehnt (Fehlercode nicht protokolliert).
            if 'cpid' in kw:raise QueryError(1538,'invalid parameter')
            cid=str(kw['cid'])
            for k,v in kw.items():
                if k!='cid':self.info[cid][k]=str(v)
            if kw.get('channel_flag_default'):
                for other in self.info:
                    if other!=cid:self.info[other]['channel_flag_default']='0'
        elif cmd=='servergroupaddperm':
            dest=self.gp[str(kw['sgid'])];dest[kw['permsid']]=dict(value=kw['permvalue'],skip=kw['permskip'],negated=kw['permnegated'])
            if kw['permsid']=='i_group_needed_modify_power':next(g for g in self.groups if g['sgid']==str(kw['sgid']))['n_modifyp']=str(kw['permvalue'])
            if kw['permsid'] in ('i_group_needed_member_add_power','i_group_needed_member_remove_power'):
                key='n_member_addp' if kw['permsid']=='i_group_needed_member_add_power' else 'n_member_removep'
                next(g for g in self.groups if g['sgid']==str(kw['sgid']))[key]=str(kw['permvalue'])
        elif cmd=='serveredit':self.server_name=kw['virtualserver_name']
        elif cmd=='servergrouprename':next(g for g in self.groups if g['sgid']==str(kw['sgid']))['name']=kw['name']
        elif cmd in ('clientmove','clientedit'):
            row=next(r for r in self.online if r['clid']==str(kw['clid']))
            if cmd=='clientmove':row['cid']=str(kw['cid'])
            else:row['client_is_talker']=str(kw['client_is_talker'])
        else:raise AssertionError(cmd)
        return []

class RightsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.q=RightsFake();self.t=policy();self.audit=Audit(self.root/'audit')
        self.w=RightsWorkflow(self.q,Target('test',10022,1),self.audit,self.t,['6'])
    def snapshot(self):return collect(self.q,self.t,['6'])
    def apply(self):return self.w.apply(self.w.preview(),self.root/'backup',confirmation='RIGHTS test:10022/1',dry_run=False)
    def config(self):
        return dict(format='teamspeak-forge-acl-service/v1',host='test',port=10022,sid=1,username='serveradmin',
            fingerprint='SHA256:'+'A'*43,server_uid='server-uid',protected_group_ids=['6'],template=policy(),interval_seconds=60,live_enabled=False)
    def test_independent_permissions(self):
        p=self.w.preview();m={(r['cid'],r['cldbid']):r['allowed'] for r in p['access_matrix']}
        self.assertTrue(m['2','101']);self.assertFalse(m['3','101'])
        self.assertTrue(m['3','102']);self.assertFalse(m['2','102'])
        self.assertTrue(m['2','103']);self.assertTrue(m['3','103'])
    def test_owner_never_overwritten(self):
        p=self.w.preview();self.assertEqual(p['protected_clients'],['100'])
        self.assertFalse(any(o['fields'].get('cldbid')=='100' and o['fields'].get('permvalue',0)<=0 for o in p['operations']))
        self.assertFalse(any(o['command'].startswith('servergroup') for o in p['operations']))
    def test_owner_exclusion_blocks(self):
        self.t['channels'][1]['allowed_groups']=['Private']
        self.assertTrue(plan_rights(self.snapshot(),self.t)['blockers'])
    def test_admin_power_detection(self):
        self.q.gp['10']['i_group_modify_power']=dict(value=1,skip=0,negated=0)
        s=self.snapshot();self.assertIn('10',s['protected_groups']);self.assertIn('101',s['protected_clients'])
    def test_unprotected_skip_blocks(self):
        self.q.gp['11'][JOIN]=dict(value=50,skip=1,negated=0)
        self.assertTrue(self.w.preview()['blockers'])
    def test_default_channelgroup_power_blocks(self):
        self.q.cgp['8'][JOIN]=dict(value=50,skip=0,negated=0)
        self.assertTrue(self.w.preview()['blockers'])
    def test_other_channelgroup_not_automatic_block(self):self.assertEqual(self.w.preview()['blockers'],[])
    def test_missing_owner_rejected(self):
        with self.assertRaises(ValueError):collect(self.q,self.t,[])
        with self.assertRaises(ValueError):collect(self.q,self.t,['99'])
    def test_missing_member_identity_rejected(self):
        del self.q.clients['101']
        with self.assertRaises(ValueError):self.w.preview()
    def test_group_read_failure_does_not_grant(self):
        self.q.error_on='servergroupclientlist'
        with self.assertRaises(QueryError):self.w.preview()
        self.assertEqual(self.q.writes,[])
    def test_permission_read_failure_not_empty(self):
        self.q.error_on='channelclientpermlist'
        with self.assertRaises(QueryError):self.w.preview()
    def test_unknown_permission_rejected(self):
        self.q.catalog=[r for r in self.q.catalog if r['permname']!=JOIN]
        with self.assertRaises(ValueError):self.w.preview()
    def test_dry_run_no_writes_or_backup(self):
        p=self.w.preview();self.w.apply(p,self.root/'backup')
        self.assertFalse(self.q.writes);self.assertFalse((self.root/'backup').exists())
    def test_confirmation_required(self):
        with self.assertRaises(PermissionError):self.w.apply(self.w.preview(),self.root/'backup',dry_run=False)
        self.assertFalse(self.q.writes)
    def test_stale_memberships_rejected(self):
        p=self.w.preview();self.q.members['10'].remove('101')
        with self.assertRaises(ValueError):self.w.apply(p,self.root/'backup',confirmation='RIGHTS test:10022/1',dry_run=False)
        self.assertFalse(self.q.writes)
    def test_tampered_plan_rejected(self):
        p=self.w.preview();p['operations'][0]['fields']['permvalue']=100
        with self.assertRaises(ValueError):self.w.apply(p,self.root/'backup',confirmation='RIGHTS test:10022/1',dry_run=False)
    def test_backup_first_and_idempotent(self):
        result=self.apply();self.assertTrue(result['verified_configured_values'])
        cmds=[c for c,k in self.q.calls]
        self.assertLess(cmds.index('snapshot'),cmds.index(self.q.writes[0][0]))
        self.assertEqual(self.w.preview()['operations'],[])
        self.assertFalse(self.w.preview()['effective_permissions_verified'])
    def test_denials_before_grants(self):
        p=self.w.preview();phases=[o['phase'] for o in p['operations']];self.assertEqual(phases,sorted(phases))
    def test_unauthorized_occupant_moved(self):
        self.apply();self.assertEqual(self.q.online[0]['cid'],'1')
    def test_afk_talker_reset(self):
        self.apply();self.assertEqual(self.q.online[1]['client_is_talker'],'0')
        self.assertEqual(self.q.info['4']['channel_needed_talk_power'],'2147483647')
    def test_failed_backup_blocks_all_writes(self):
        (self.root/'backup').write_text('already exists')
        with self.assertRaises(FileExistsError):self.apply()
        self.assertFalse(self.q.writes)
    def test_failure_no_automatic_restore(self):
        self.q.fail_write=True
        with self.assertRaises(SetupFailure):self.apply()
        self.assertFalse(any(cmd=='serversnapshotdeploy' for cmd,k in self.q.calls))
    def test_revoke_existing_access(self):
        self.apply();self.q.members['10'].remove('101');self.q.members['8'].append('101')
        p=self.w.preview()
        self.assertTrue(any(o['command']=='channelclientaddperm' and o['fields']==dict(cid='2',cldbid='101',permsid=JOIN,permvalue=0) for o in p['operations']))
    def test_new_client_not_granted_other_private_channel(self):
        self.apply();self.q.clients['105']=dict(cldbid='105',client_unique_identifier='new-user');self.q.members['11'].append('105')
        p=self.w.preview();m={(r['cid'],r['cldbid']):r['allowed'] for r in p['access_matrix']}
        self.assertFalse(m['2','105']);self.assertTrue(m['3','105'])
    def test_volatile_seconds_empty_not_in_baseline(self):self.assertEqual(self.w.preview(),self.w.preview())
    def test_missing_channel_blocks(self):
        self.q.channels=self.q.channels[:-1]
        with self.assertRaises(ValueError):self.w.preview()
    def test_default_migration_unique_name(self):
        self.q.channels[0]['pid']='99';self.q.info['1']['pid']='99'
        self.assertTrue(any(o['command']=='channelmove' and o['fields']==dict(cid='1',cpid=0) for o in self.w.preview()['operations']))
    def test_nested_default_channel_is_moved_and_apply_completes(self):
        # Lage vom 20.10.2026: Der Standardchannel liegt unter einem anderen Channel.
        self.q.channels[0]['pid']='5';self.q.info['1']['pid']='5'
        self.assertTrue(self.apply()['verified_configured_values'])
        self.assertEqual(self.q.info['1']['pid'],'0')
    def test_channel_edit_may_not_move_channels(self):
        with self.assertRaises(ValueError):validate_write('channeledit',dict(cid='1',cpid=0))
    def test_failure_names_command_and_error_code_without_server_text(self):
        original=self.q.mutate
        def mutate(cmd,**fields):
            if cmd=='channeladdperm':raise QueryError(2568,'secret remote text',failed_permid=139)
            return original(cmd,**fields)
        self.q.mutate=mutate
        with self.assertRaises(SetupFailure) as caught:self.apply()
        log=(self.root/'audit').read_text(encoding='utf-8')
        event=[json.loads(line) for line in log.splitlines()][-1]
        self.assertEqual((event['event'],event['command'],event['error_code'],event['failed_permid']),('rights_failed','channeladdperm',2568,139))
        self.assertEqual(event['step'],len(self.q.writes)+1)
        self.assertIn('permsid',event['target'])
        self.assertNotIn('secret remote text',log)
        text=caught.exception.describe()
        for part in ('channeladdperm','2568',str(event['step'])):self.assertIn(part,text)
    def test_service_dry_run_default(self):
        out=sync_once(self.q,self.config(),self.audit,self.root/'backups')
        self.assertTrue(out['dry_run']);self.assertFalse(self.q.writes)
    def test_service_config_disabled(self):
        with self.assertRaises(PermissionError):sync_once(self.q,self.config(),self.audit,self.root/'backups',False)
        self.assertFalse(self.q.writes)
    def test_service_wrong_uid_no_write(self):
        c=self.config();c['server_uid']='wrong';c['live_enabled']=True
        with self.assertRaises(ValueError):sync_once(self.q,c,self.audit,self.root/'backups',False)
        self.assertFalse(self.q.writes)
    def test_service_approval_hash_binds_all_settings(self):
        c=self.config();h=policy_digest(c);c['template']['name']='changed';self.assertNotEqual(h,policy_digest(c))
    def test_service_config_rejects_password(self):
        c=self.config();c['password']='secret'
        with self.assertRaises(ValueError):validate_config(c)
    def test_narrow_transport_rejects_admin_permissions(self):
        for cmd,fields in [('clientaddperm',dict(cldbid='100',permsid='i_permission_modify_power',permvalue=100,permskip=1)),
            ('channeladdperm',dict(cid='2',permsid=JOIN,permvalue=100)),('serveredit',dict(virtualserver_maxclients=1000))]:
            with self.assertRaises(ValueError):validate_write(cmd,fields)
    def test_service_rejects_unapproved_live_start_before_network(self):
        c=self.config();c['live_enabled']=True;f=self.root/'cfg';f.write_text(json.dumps(c))
        with patch('acl_service.Query') as q, redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):main(['--config',str(f),'--state-dir',str(self.root/'state'),'--apply'])
        q.assert_not_called()

    def test_protected_individual_denial_blocks_without_overwrite(self):
        self.q.ccp['2','100']={JOIN:dict(value=0,skip=0,negated=0)}
        self.assertTrue(self.w.preview()['blockers'])
        self.assertFalse(any(o['fields'].get('cldbid')=='100' and o['fields'].get('permvalue',0)<=0 for o in self.w.preview()['operations']))
    def test_session_reuse_does_not_move_other_identity(self):
        p=self.w.preview();original=self.q.mutate
        def mutate(cmd,**fields):
            result=original(cmd,**fields)
            if len(self.q.writes)==1:self.q.online[0]['client_database_id']='101'
            return result
        self.q.mutate=mutate
        with self.assertRaises(SetupFailure):self.w.apply(p,self.root/'backup','RIGHTS test:10022/1',False)
        self.assertFalse(any(cmd=='clientmove' for cmd,f in self.q.writes))
    def test_channel_id_reuse_stops_before_next_channel_write(self):
        p=self.w.preview();original=self.q.mutate
        def mutate(cmd,**fields):
            result=original(cmd,**fields)
            if len(self.q.writes)==1:
                for info in self.q.info.values():info['channel_unique_identifier']='replacement'
            return result
        self.q.mutate=mutate
        with self.assertRaises(SetupFailure):self.w.apply(p,self.root/'backup','RIGHTS test:10022/1',False)
        self.assertEqual(len(self.q.writes),1)
    def test_rights_read_progress(self):
        messages=[];collect(self.q,self.t,['6'],messages.append)
        self.assertGreater(len(messages),10);self.assertIn('Rechte lesen:',messages[0])
    def test_service_print_hash_without_password_or_network(self):
        c=self.config();f=self.root/'cfg';f.write_text(json.dumps(c))
        with patch('acl_service.Query') as q,patch('builtins.print') as out:
            self.assertEqual(main(['--config',str(f),'--state-dir',str(self.root/'state'),'--print-policy']),0)
            out.assert_called_once_with(policy_digest(c));q.assert_not_called()
    def test_service_no_op_does_not_create_recurring_backup(self):
        c=self.config();c['live_enabled']=True
        sync_once(self.q,c,self.audit,self.root/'backups',False)
        count=len(list((self.root/'backups').glob('*.json')))
        sync_once(self.q,c,self.audit,self.root/'backups',False)
        self.assertEqual(count,len(list((self.root/'backups').glob('*.json'))))

    def test_nested_group_grants_apply_and_readback(self):
        self.t['group_grants']={'Private':['Stream']}
        self.w.template=copy.deepcopy(self.t)
        result=self.apply();self.assertTrue(result['verified_configured_values'])
        self.assertEqual(self.q.gp['11']['i_group_needed_member_add_power']['value'],10)
        self.assertEqual(self.q.clientp['101']['i_group_member_add_power']['value'],10)
        self.assertEqual(self.q.clientp['102']['i_group_member_add_power']['value'],0)
        self.assertEqual(self.q.clientp['101']['i_group_member_remove_power']['value'],0)
        self.assertFalse(any(cmd=='servergroupaddperm' and f['sgid']=='6' for cmd,f in self.q.writes))
    def test_incomparable_group_grants_are_blocked(self):
        self.t['groups']+=['RoleA','RoleB']
        self.q.groups+=[dict(sgid='20',name='RoleA',type='1'),dict(sgid='21',name='RoleB',type='1')]
        self.q.gp.update({'20':{},'21':{}});self.q.members.update({'20':[],'21':[]})
        self.t['group_grants']={'RoleA':['Private'],'RoleB':['Stream']}
        self.w.template=copy.deepcopy(self.t)
        self.assertTrue(any('nicht geschachtelt' in b for b in self.w.preview()['blockers']))
    def test_owner_grant_threshold_never_lowered(self):
        self.t['group_grants']={'Private':['Stream']};self.w.template=copy.deepcopy(self.t)
        self.q.groups[0]['n_member_addp']='0'
        self.assertTrue(any('Geschützte Gruppe 6' in b for b in self.w.preview()['blockers']))
    def test_direct_admin_permissions_preserved(self):
        self.q.clientp['104']={'i_permission_modify_power':dict(value=75,skip=1,negated=0)}
        p=self.w.preview();self.assertIn('104',p['protected_clients'])
        self.assertFalse(any(o['fields'].get('cldbid')=='104' for o in p['operations']))
    def test_temporary_channel_enable_not_silently_granted(self):
        self.t['allow_temporary_channels']=True;self.w.template=copy.deepcopy(self.t)
        self.assertTrue(self.w.preview()['blockers'])

    def test_database_id_reuse_is_not_overwritten(self):
        p=self.w.preview();original=self.q.mutate
        def mutate(cmd,**fields):
            result=original(cmd,**fields)
            if len(self.q.writes)==1:self.q.clients['101']['client_unique_identifier']='different-human'
            return result
        self.q.mutate=mutate
        with self.assertRaises(SetupFailure):self.w.apply(p,self.root/'backup','RIGHTS test:10022/1',False)
        self.assertFalse(any(f.get('cldbid')=='101' for cmd,f in self.q.writes))
    def test_channel_switch_does_not_force_stale_move(self):
        p=self.w.preview();original=self.q.mutate
        def mutate(cmd,**fields):
            result=original(cmd,**fields)
            if len(self.q.writes)==1:self.q.online[0]['cid']='1'
            return result
        self.q.mutate=mutate
        with self.assertRaises(SetupFailure):self.w.apply(p,self.root/'backup','RIGHTS test:10022/1',False)
        self.assertFalse(any(cmd=='clientmove' for cmd,f in self.q.writes))

    def test_default_group_is_not_enumerated(self):
        original=self.q.run
        def run(cmd,**fields):
            if cmd=='servergroupclientlist' and str(fields['sgid'])=='8':raise QueryError(2564,'access to default group is forbidden')
            return original(cmd,**fields)
        self.q.run=run
        self.assertEqual(self.w.preview()['blockers'],[])
        self.assertNotIn(('servergroupclientlist',{'sgid':'8'}),self.q.calls)
    def test_default_membership_comes_from_native_client_query(self):
        self.assertEqual(self.snapshot()['members']['8'],['104'])
    def test_default_group_threshold_never_written(self):
        self.t['group_grants']={'Private':['Stream']};self.w.template=copy.deepcopy(self.t)
        self.assertFalse(any(o['command']=='servergroupaddperm' and o['fields']['sgid']=='8' for o in self.w.preview()['operations']))
    def test_other_default_access_errors_are_not_swallowed(self):
        original=self.q.run
        def run(cmd,**fields):
            if cmd=='servergroupclientlist' and str(fields['sgid'])=='6':raise QueryError(2564,'access to default group is forbidden')
            return original(cmd,**fields)
        self.q.run=run
        with self.assertRaises(QueryError):self.w.preview()
    def test_membership_crosscheck_detects_concurrent_change(self):
        original=self.q.run
        def run(cmd,**fields):
            result=original(cmd,**fields)
            if cmd=='servergroupsbyclientid' and str(fields['cldbid'])=='101':return [dict(sgid='11',cldbid='101')]
            return result
        self.q.run=run
        with self.assertRaisesRegex(ValueError,'während Lesen geändert'):self.w.preview()
    def test_client_uid_fetched_if_list_omits_it(self):
        original=self.q.run
        def run(cmd,**fields):
            result=original(cmd,**fields)
            if cmd=='clientdblist':
                for r in result:r.pop('client_unique_identifier',None)
            return result
        self.q.run=run
        self.assertEqual(self.snapshot()['clients']['101']['uid'],'uid101')
    def test_client_uid_fallback_rejects_wrong_id(self):
        original=self.q.run
        def run(cmd,**fields):
            result=original(cmd,**fields)
            if cmd=='clientdblist':
                for r in result:r.pop('client_unique_identifier',None)
            if cmd=='clientdbinfo':result[0]['cldbid']='999'
            return result
        self.q.run=run
        with self.assertRaisesRegex(ValueError,'nicht verifiziert'):self.w.preview()
        self.assertFalse(self.q.writes)

    def test_builtin_serverquery_identity_excluded_everywhere(self):
        self.q.clients['105']=dict(cldbid='105',client_unique_identifier='ServerQuery')
        self.q.members['8'].append('105')
        p=self.w.preview()
        self.assertIn('105',p['excluded_system_clients'])
        self.assertFalse(any(o['fields'].get('cldbid')=='105' for o in p['operations']))
        self.assertFalse(any(r['cldbid']=='105' for r in p['access_matrix']))
    def test_owner_positive_join_exception_before_restrictions(self):
        p=self.w.preview()
        owner=[o for o in p['operations'] if o['fields'].get('cldbid')=='100']
        self.assertEqual(len(owner),2)
        self.assertTrue(all(o['fields']['permvalue']==75 and o['phase']==-1 and o['fields']['permsid']==JOIN for o in owner))
        self.assertLess(max(p['operations'].index(o) for o in owner),next(i for i,o in enumerate(p['operations']) if o['command']=='channeladdperm'))
    def test_existing_owner_channel_access_not_overwritten(self):
        self.q.ccp['2','100']={JOIN:dict(value=100,skip=0,negated=0)}
        p=self.w.preview()
        self.assertFalse(any(o['fields'].get('cldbid')=='100' and o['fields'].get('cid')=='2' for o in p['operations']))
    def test_plan_contains_membership_and_policy_evidence(self):
        p=self.w.preview()
        self.assertTrue(any(g['name']=='Private' and '101' in g['client_ids'] for g in p['membership_evidence']))
        self.assertTrue(any(c['channel']=='Private Lobby' and c['allowed_groups']==['Server Admin','Private'] for c in p['policy_access']))
