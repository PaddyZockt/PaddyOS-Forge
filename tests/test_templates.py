import copy
import tempfile
import unittest
from pathlib import Path
from template_model import example,paddy,loads,dumps,validate,pending_settings,AI_PROMPT
from services import Workflows,Target,Audit
from ui_base import export_report
from test_safety import Fake

class Templates(unittest.TestCase):
    def test_builtins_roundtrip(self):
        for t in (example(),paddy()):self.assertEqual(t,loads(dumps(t)))
    def test_unknown_commands_rejected(self):
        t=example();t['commands']=['serverdelete sid=1']
        with self.assertRaises(ValueError):validate(t)
    def test_credentials_rejected(self):
        t=example();t['password']='secret'
        with self.assertRaises(ValueError):validate(t)
    def test_unknown_channel_field(self):
        t=example();t['channels'][0]['script']='x'
        with self.assertRaises(ValueError):validate(t)
    def test_duplicate_json_key(self):
        with self.assertRaises(ValueError):loads('{"schema":"x","schema":"y"}')
    def test_size_limit(self):
        with self.assertRaises(ValueError):loads(' '*262145)
    def test_parent_forward_cycle_rejected(self):
        t=example();t['channels'][0]['parent']='lounge'
        with self.assertRaises(ValueError):validate(t)
    def test_duplicate_names(self):
        t=example();t['channels'][1]['name']=t['channels'][0]['name']
        with self.assertRaises(ValueError):validate(t)
    def test_unknown_access_group(self):
        t=example();t['channels'][0].update(access='restricted',allowed_groups=['Ghost'])
        with self.assertRaises(ValueError):validate(t)
    def test_empty_restricted(self):
        t=example();t['channels'][0]['access']='restricted'
        with self.assertRaises(ValueError):validate(t)
    def test_bool_str_rejected(self):
        t=example();t['channels'][0]['muted']='false'
        with self.assertRaises(ValueError):validate(t)
    def test_template_has_no_alias_to_input(self):
        t=example();v=validate(t);v['groups'].append('x');self.assertNotIn('x',t['groups'])
    def test_control_character_rejected(self):
        t=example();t['channels'][0]['name']='hello\nserverdelete'
        with self.assertRaises(ValueError):validate(t)
    def test_default_restricted_rejected(self):
        t=example();t['channels'][0].update(default=True,access='restricted',allowed_groups=['Moderator'])
        with self.assertRaises(ValueError):validate(t)
    def test_generic_diagnosis_has_no_paddy_targets(self):
        q=Fake();r=dict(groups=dict(ok=True,data=q.state['groups']),channels=dict(ok=True,data=q.state['channels']))
        out=export_report(r,example())
        self.assertEqual(out['template']['name'],'Community Starter')
        self.assertFalse(any('Paddy' in f['message'] for f in out['findings']))
    def test_prompt_contains_contract_and_example(self):
        self.assertIn('teamspeak-forge-template/v1',AI_PROMPT)
        self.assertIn(dumps(example()),AI_PROMPT)

    def test_owner_grant_target_rejected(self):
        t=example();t['group_grants']={'Moderator':['Server Admin']}
        with self.assertRaises(ValueError):validate(t)
    def test_group_grants_not_silently_ignored_by_setup(self):
        t=example();t['group_grants']={'Moderator':['Community Member']}
        self.assertTrue(any(p['setting']=='group_grants' for p in pending_settings(t)))
