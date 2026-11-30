import copy
import tempfile
import unittest
from pathlib import Path
from services import Target,Audit,SetupFailure
from full_setup import TemplateSetupWorkflow
from test_rights import RightsFake,policy
from rights_transport import validate_write

class FullFake(RightsFake):
    def __init__(self,blank=False):
        super().__init__();self.next_group=60;self.next_channel=50
        if blank:
            self.groups=[g for g in self.groups if g['sgid'] in ('6','8')]
            self.members={'6':['100'],'8':['101','102','103','104']}
            self.gp={g['sgid']:self.gp[g['sgid']] for g in self.groups}
            self.channels=self.channels[:1];self.info={'1':self.info['1']};self.cp={'1':{}}
            self.online[0]['cid']='1'
        for c in self.channels:c['total_clients']='0'
    def run(self,command,**fields):
        result=super().run(command,**fields)
        if command=='channellist':
            last={}
            for row in result:
                row['channel_order']=last.get(row['pid'],'0');last[row['pid']]=row['cid']
        return result
    def place(self,cid,after):
        row=next(c for c in self.channels if c['cid']==cid);self.channels.remove(row)
        siblings=[i for i,c in enumerate(self.channels) if c['pid']==row['pid']]
        if after=='0':index=siblings[0] if siblings else len(self.channels)
        else:index=next(i for i,c in enumerate(self.channels) if c['cid']==after)+1
        self.channels.insert(index,row)
    def mutate(self,cmd,**fields):
        validate_write(cmd,fields,getattr(self,'base_allowed',()))
        if cmd=='channeledit' and 'channel_order' in fields:
            self.calls.append((cmd,copy.deepcopy(fields)));self.writes.append((cmd,copy.deepcopy(fields)))
            self.place(str(fields['cid']),str(fields['channel_order']));return []
        if cmd=='channeledit' and 'channel_name' in fields:
            next(c for c in self.channels if c['cid']==str(fields['cid']))['channel_name']=fields['channel_name']
        if cmd not in ('servergroupadd','channelcreate','channelmove'):return super().mutate(cmd,**fields)
        self.calls.append((cmd,copy.deepcopy(fields)));self.writes.append((cmd,copy.deepcopy(fields)))
        if self.fail_write:raise ConnectionError('lost')
        if cmd=='servergroupadd':
            gid=str(self.next_group);self.next_group+=1
            self.groups.append(dict(sgid=gid,name=fields['name'],type='1',n_member_addp='100'))
            self.gp[gid]={};self.members[gid]=[];return [dict(sgid=gid)]
        if cmd=='channelcreate':
            cid=str(self.next_channel);self.next_channel+=1;pid=str(fields['cpid'])
            self.channels.append(dict(cid=cid,pid=pid,channel_name=fields['channel_name'],total_clients='0'))
            self.info[cid]=dict(cid=cid,pid=pid,channel_name=fields['channel_name'],channel_description=fields['channel_description'],
                channel_unique_identifier='created-'+cid,channel_flag_default='0',seconds_empty='0',channel_needed_talk_power='0',channel_maxclients=str(fields.get('channel_maxclients',-1)),channel_flag_maxclients_unlimited=str(fields.get('channel_flag_maxclients_unlimited',1)))
            self.cp[cid]={};return [dict(cid=cid)]
        if cmd=='channelmove':
            self.info[str(fields['cid'])]['pid']=str(fields['cpid'])
            next(c for c in self.channels if c['cid']==str(fields['cid']))['pid']=str(fields['cpid'])
        return []

class FullSetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.q=FullFake();self.template=policy();self.target=Target('test',10022,1)
        self.audit=Audit(self.root/'audit');self.path=self.root/'backup.json'
    def tearDown(self):self.tmp.cleanup()
    def workflow(self):return TemplateSetupWorkflow(self.q,self.target,self.audit,self.template,['6'])
    def apply(self):
        w=self.workflow();plan=w.preview()
        self.assertFalse(plan['blockers'])
        return w.apply(plan,self.path,'SETUP test:10022/1',False,True)
    def test_existing_structure_full_configuration(self):
        result=self.apply()
        self.assertTrue(result['configured_values_verified']);self.assertFalse(result['effective_permissions_verified'])
        self.assertFalse(result['plan']['projected_rights']['operations'])
        self.assertTrue(self.path.exists())
    def test_blank_template_creates_structure_and_applies_rights(self):
        self.q=FullFake(blank=True)
        result=self.apply()
        self.assertTrue(result['configured_values_verified'])
        self.assertEqual({c['channel_name'] for c in self.q.channels},{c['name'] for c in self.template['channels']})
        self.assertTrue(any(cmd=='channelcreate' and fields.get('channel_maxclients')==0 for cmd,fields in self.q.writes))
        private=next(c['cid'] for c in self.q.channels if c['channel_name']=='Private Lobby')
        self.assertEqual(self.q.info[private]['channel_maxclients'],'-1')
    def test_group_delegation_on_new_groups(self):
        self.q=FullFake(blank=True);self.template['groups'].append('Moderator');self.template['group_grants']={'Moderator':['Private']}
        self.assertTrue(self.apply()['configured_values_verified'])
    def test_parent_structure_and_descriptions(self):
        self.q=FullFake(blank=True)
        self.template['channels'][1]['parent']='category'
        # Schema requires parents to precede children.
        c=self.template['channels'].pop();self.template['channels'].insert(1,c)
        self.template['channels'][2]['description']='Private description'
        result=self.apply();self.assertTrue(result['configured_values_verified'])
        parent=next(c['cid'] for c in self.q.channels if c['channel_name']=='Category')
        child=next(c for c in self.q.channels if c['channel_name']=='Private Lobby')
        self.assertEqual(child['pid'],parent);self.assertEqual(self.q.info[child['cid']]['channel_description'],'Private description')
    def test_existing_parent_and_description_are_updated(self):
        self.template['channels'][1]['description']='New description'
        self.q.channels[1]['pid']='5';self.q.info['2']['pid']='5'
        self.assertTrue(self.apply()['configured_values_verified'])
        self.assertEqual(self.q.info['2']['pid'],'0');self.assertEqual(self.q.info['2']['channel_description'],'New description')
    def test_dry_run_with_missing_objects_never_writes(self):
        self.q=FullFake(blank=True);w=self.workflow();plan=w.preview()
        self.assertTrue(plan['structure']);result=w.apply(plan,self.path)
        self.assertEqual(result['applied'],0);self.assertFalse(self.q.writes);self.assertFalse(self.path.exists())
    def test_no_live_changes_without_managed_ack(self):
        w=self.workflow();plan=w.preview()
        with self.assertRaises(PermissionError):w.apply(plan,self.path,'SETUP test:10022/1',False)
        self.assertFalse(self.q.writes);self.assertFalse(self.path.exists())
    def test_backup_failure_prevents_structure_writes(self):
        self.q=FullFake(blank=True);self.q.snapshot=lambda:'invalid'
        with self.assertRaises(ValueError):self.apply()
        self.assertFalse(self.q.writes)
    def test_creation_failure_preserves_backup_and_stops(self):
        self.q=FullFake(blank=True);self.q.fail_write=True
        with self.assertRaises(SetupFailure):self.apply()
        self.assertTrue(self.path.exists());self.assertEqual(len(self.q.writes),1)
    def test_confirmation_and_stale_plan_fail_before_writes(self):
        w=self.workflow();plan=w.preview()
        with self.assertRaises(PermissionError):w.apply(plan,self.path,'wrong',False,True)
        self.q.server_name='Changed'
        with self.assertRaises(ValueError):w.apply(plan,self.path,'SETUP test:10022/1',False,True)
        self.assertFalse(self.q.writes)

    def test_complete_paddy_template_from_minimal_server(self):
        from template_model import paddy
        self.q=FullFake(blank=True);self.template=paddy()
        result=self.apply()
        self.assertTrue(result['configured_values_verified'])
        self.assertTrue(result['requires_continuous_sync'])
        self.assertFalse(result['plan']['structure'])
        self.assertFalse(result['plan']['projected_rights']['operations'])
        self.assertEqual(self.q.server_name,self.template['server_name'])
        gateway=next(c['cid'] for c in self.q.channels if c['channel_name']=='» Gateway «')
        self.assertEqual(self.q.info[gateway]['channel_flag_default'],'1')
    def test_wrong_created_id_stops_before_acl_writes(self):
        self.q=FullFake(blank=True);original=self.q.mutate
        def wrong(cmd,**fields):
            result=original(cmd,**fields)
            if cmd=='servergroupadd':return [dict(sgid='6')]
            return result
        self.q.mutate=wrong
        with self.assertRaises(SetupFailure):self.apply()
        self.assertFalse(any(cmd.endswith('addperm') for cmd,_ in self.q.writes))
    def test_new_privileged_defaults_stop_before_acl_writes(self):
        from rights import JOIN
        self.q=FullFake(blank=True);original=self.q.mutate
        def changed(cmd,**fields):
            result=original(cmd,**fields)
            if cmd=='servergroupadd':self.q.gp[result[0]['sgid']][JOIN]=dict(value=75,skip=1,negated=0)
            return result
        self.q.mutate=changed
        with self.assertRaises(SetupFailure):self.apply()
        self.assertFalse(any(cmd.endswith('addperm') for cmd,_ in self.q.writes))
    def test_setup_is_idempotent_with_new_preview(self):
        self.apply();self.path=self.root/'second.json'
        result=self.apply()
        self.assertEqual(result['applied'],0)
    def test_managed_membership_grant_and_revocation_after_setup(self):
        from rights import RightsWorkflow,JOIN
        self.q=FullFake(blank=True);self.apply()
        gid=next(g['sgid'] for g in self.q.groups if g['name']=='Private')
        cid=next(c['cid'] for c in self.q.channels if c['channel_name']=='Private Lobby')
        self.q.members[gid].append('101');self.q.members['8'].remove('101')
        rw=RightsWorkflow(self.q,self.target,self.audit,self.template,['6'])
        plan=rw.preview();rw.apply(plan,self.root/'grant.json','RIGHTS test:10022/1',False)
        self.assertEqual(self.q.ccp[(cid,'101')][JOIN]['value'],1)
        self.q.members[gid].remove('101');self.q.members['8'].append('101')
        plan=rw.preview();rw.apply(plan,self.root/'revoke.json','RIGHTS test:10022/1',False)
        self.assertEqual(self.q.ccp[(cid,'101')][JOIN]['value'],0)
    def test_default_group_guards_new_users_before_first_sync(self):
        self.apply()
        self.assertEqual(self.q.gp['8']['b_channel_create_temporary'],dict(value=0,skip=1,negated=0))
        self.assertNotIn('b_channel_create_temporary',self.q.gp['6'])
    def test_resume_after_partial_structure_failure(self):
        self.q=FullFake(blank=True);original=self.q.mutate;count=[0]
        def failing(cmd,**fields):
            if cmd=='channelcreate':
                count[0]+=1
                if count[0]==2:raise ConnectionError('interrupted')
            return original(cmd,**fields)
        self.q.mutate=failing
        with self.assertRaises(SetupFailure):self.apply()
        self.q.mutate=original;self.path=self.root/'resume.json'
        result=self.apply()
        self.assertTrue(result['configured_values_verified'])
        self.assertEqual(len(self.q.channels),len({c['channel_name'] for c in self.q.channels}))
        private=next(c['cid'] for c in self.q.channels if c['channel_name']=='Private Lobby')
        self.assertEqual(self.q.info[private]['channel_maxclients'],'-1')
        self.assertEqual(self.q.info[private]['channel_flag_maxclients_unlimited'],'1')
    def test_zero_owner_removal_strength_blocks_before_writes(self):
        from template_model import paddy
        self.q=FullFake(blank=True);self.template=paddy()
        self.q.gp['6']['i_group_member_remove_power']['value']=0
        w=self.workflow();plan=w.preview()
        self.assertTrue(plan['blockers'])
        with self.assertRaises(PermissionError):w.apply(plan,self.path,'SETUP test:10022/1',False,True)
        self.assertFalse(self.q.writes)
    def test_server_ignoring_staging_limit_stops_before_acl(self):
        self.q=FullFake(blank=True);original=self.q.mutate
        def ignored(cmd,**fields):
            result=original(cmd,**fields)
            if cmd=='channelcreate' and fields.get('channel_maxclients')==0:
                self.q.info[result[0]['cid']]['channel_flag_maxclients_unlimited']='1'
            return result
        self.q.mutate=ignored
        with self.assertRaises(SetupFailure):self.apply()
        self.assertFalse(any(cmd.endswith('addperm') for cmd,_ in self.q.writes))
    def test_owner_can_manage_and_remove_declared_roles_after_setup(self):
        from template_model import paddy
        self.q=FullFake(blank=True);self.template=paddy();self.apply()
        for name in self.template['groups']:
            gid=next(g['sgid'] for g in self.q.groups if g['name']==name)
            self.assertEqual(self.q.gp[gid]['i_group_needed_modify_power']['value'],75)
            self.assertEqual(self.q.gp[gid]['i_group_needed_member_remove_power']['value'],75)
        self.assertEqual(self.q.gp['6']['i_group_modify_power']['value'],75)
