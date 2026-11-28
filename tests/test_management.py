import copy
import tempfile
import unittest
from pathlib import Path
from management import ManagementWorkflow
from services import Target,Audit,SetupFailure
from rights_transport import validate_write
from test_rights import RightsFake,JOIN,NEEDED

class ManagementFake(RightsFake):
    def __init__(self):
        super().__init__()
        for channel in self.channels:channel['total_clients']='0'
        self.members['11']=[]
    def mutate(self,cmd,**kw):
        validate_write(cmd,kw)
        if cmd not in ('servergroupadd','servergroupdel','channelcreate','channeldelete','channeledit'):
            return super().mutate(cmd,**kw)
        self.writes.append((cmd,copy.deepcopy(kw)));self.calls.append((cmd,copy.deepcopy(kw)))
        if self.fail_write:raise ConnectionError('lost')
        if cmd=='servergroupadd':
            gid=str(max(map(int,[g['sgid'] for g in self.groups]))+1)
            self.groups.append(dict(sgid=gid,name=kw['name'],type='1'));self.gp[gid]={};self.members[gid]=[]
            return [dict(sgid=gid)]
        if cmd=='servergroupdel':self.groups[:]=[g for g in self.groups if g['sgid']!=kw['sgid']]
        if cmd=='channeldelete':self.channels[:]=[c for c in self.channels if c['cid']!=kw['cid']]
        if cmd=='channelcreate':
            cid=str(max(map(int,[c['cid'] for c in self.channels]))+1)
            self.channels.append(dict(cid=cid,pid=kw['cpid'],channel_name=kw['channel_name'],total_clients='0'))
            self.info[cid]=dict(cid=cid,pid=kw['cpid'],channel_name=kw['channel_name'],channel_description=kw['channel_description'],channel_unique_identifier='new-'+cid,channel_flag_default='0',seconds_empty='0')
            return [dict(cid=cid)]
        if cmd=='channeledit':
            self.info[kw['cid']].update({k:v for k,v in kw.items() if k!='cid'})
            next(c for c in self.channels if c['cid']==kw['cid'])['channel_name']=kw['channel_name']
        return []

class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.q=ManagementFake();self.w=ManagementWorkflow(self.q,Target('test',10022,1),Audit(self.root/'audit'))
    def tearDown(self):self.tmp.cleanup()
    def apply(self,op,fields):
        plan=self.w.preview(op,fields)
        confirm=('DELETE' if op.endswith('_delete') else 'APPLY')+' test:10022/1'
        return self.w.apply(plan,self.root/'backup.json',confirm,False)
    def test_dry_run_never_writes_or_creates_backup(self):
        plan=self.w.preview('channel_delete',dict(id='3'))
        out=self.w.apply(plan,self.root/'backup.json')
        self.assertEqual(out['applied'],0);self.assertFalse(self.q.writes);self.assertFalse((self.root/'backup.json').exists())
    def test_group_creation_backed_up_and_verified(self):
        self.assertEqual(self.apply('group_create',dict(name='New group'))['applied'],1)
        self.assertTrue((self.root/'backup.json').exists())
        self.assertLess([c[0] for c in self.q.calls].index('snapshot'),[c[0] for c in self.q.calls].index('servergroupadd'))
    def test_channel_create_and_verify_parent(self):
        self.assertTrue(self.apply('channel_create',dict(name='New channel',parent='1',description='Test'))['configured_value_verified'])
    def test_edit_channel_verified(self):
        self.assertTrue(self.apply('channel_edit',dict(id='3',name='Edited',description='Updated'))['configured_value_verified'])
    def test_empty_group_delete(self):
        self.apply('group_delete',dict(id='11'))
        self.assertFalse(any(g['sgid']=='11' for g in self.q.groups))
    def test_empty_channel_delete(self):
        self.apply('channel_delete',dict(id='3'))
        self.assertFalse(any(c['cid']=='3' for c in self.q.channels))
    def test_owner_default_and_nonempty_groups_protected(self):
        for gid in ('6','8','10'):
            with self.assertRaises(PermissionError):self.w.preview('group_delete',dict(id=gid))
        self.assertFalse(self.q.writes)
    def test_privileged_group_protected_even_with_custom_name(self):
        self.q.gp['11']['i_group_modify_power']=dict(value=1,skip=0,negated=0)
        with self.assertRaises(PermissionError):self.w.preview('group_delete',dict(id='11'))
    def test_default_occupied_and_parent_channels_protected(self):
        for cid in ('1','2'):
            with self.assertRaises(PermissionError):self.w.preview('channel_delete',dict(id=cid))
        self.q.channels[4]['pid']='3'
        with self.assertRaises(PermissionError):self.w.preview('channel_delete',dict(id='3'))
    def test_object_replaced_after_preview_is_blocked(self):
        plan=self.w.preview('channel_delete',dict(id='3'))
        self.q.info['3']['channel_unique_identifier']='replacement'
        with self.assertRaises(ValueError):self.w.apply(plan,self.root/'backup.json','DELETE test:10022/1',False)
        self.assertFalse(self.q.writes)
    def test_stale_state_during_backup_is_blocked(self):
        plan=self.w.preview('channel_delete',dict(id='3'));snapshot=self.q.snapshot
        def changed():
            self.q.info['3']['channel_unique_identifier']='changed';return snapshot()
        self.q.snapshot=changed
        with self.assertRaises(ValueError):self.w.apply(plan,self.root/'backup.json','DELETE test:10022/1',False)
        self.assertFalse(self.q.writes)
    def test_wrong_confirmation_blocks_before_backup(self):
        plan=self.w.preview('group_delete',dict(id='11'))
        with self.assertRaises(PermissionError):self.w.apply(plan,self.root/'backup.json','APPLY test:10022/1',False)
        self.assertFalse((self.root/'backup.json').exists());self.assertFalse(self.q.writes)
    def test_backend_failure_keeps_backup_and_no_retry(self):
        self.q.fail_write=True
        with self.assertRaises(SetupFailure):self.apply('group_delete',dict(id='11'))
        self.assertTrue((self.root/'backup.json').exists());self.assertEqual(len(self.q.writes),1)
    def test_invalid_backup_blocks_write(self):
        self.q.snapshot=lambda:'invalid'
        with self.assertRaises(ValueError):self.apply('channel_delete',dict(id='3'))
        self.assertFalse(self.q.writes)
    def test_supported_group_permission_written_and_verified(self):
        self.apply('group_permission',dict(id='11',permission=JOIN,value=20))
        self.assertEqual(self.q.gp['11'][JOIN]['value'],20)
    def test_supported_channel_permission_written_and_verified(self):
        self.apply('channel_permission',dict(id='3',permission=NEEDED,value=20))
        self.assertEqual(self.q.cp['3'][NEEDED]['value'],20)
    def test_arbitrary_admin_permissions_blocked(self):
        with self.assertRaises(PermissionError):self.w.preview('group_permission',dict(id='11',permission='i_permission_modify_power',value=100))
        self.assertFalse(self.q.writes)
    def test_no_cascading_deletes_at_transport(self):
        for cmd,key in [('channeldelete','cid'),('servergroupdel','sgid')]:
            with self.assertRaises(ValueError):validate_write(cmd,{key:'11','force':1})
    def test_unknown_fields_rejected(self):
        with self.assertRaises(ValueError):self.w.preview('group_delete',dict(id='11',force=1))

    def test_server_ignoring_delete_is_not_reported_successful(self):
        self.q.mutate=lambda *a,**k:[]
        with self.assertRaises(SetupFailure):self.apply('channel_delete',dict(id='03'))
    def test_server_ignoring_permission_is_not_reported_successful(self):
        self.q.mutate=lambda *a,**k:[]
        with self.assertRaises(SetupFailure):self.apply('channel_permission',dict(id='3',permission=NEEDED,value=20))
