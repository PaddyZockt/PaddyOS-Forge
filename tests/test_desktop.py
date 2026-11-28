import json
import tempfile
import unittest
from pathlib import Path
from desktop_ui import Preferences,translate
from native_policy import analyze_native
from template_model import example,paddy
from error_report import report
from services import SetupFailure

class DesktopDataTests(unittest.TestCase):
    def test_preferences_roundtrip_without_credentials(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'preferences.json';p=Preferences(path)
            p.save(language='en',theme='dark',template=example())
            again=Preferences(path)
            self.assertEqual(again.data['template'],example())
            self.assertEqual(again.data['language'],'en')
            self.assertNotIn('password',path.read_text())
    def test_invalid_preferences_fall_back(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'preferences.json';path.write_text('[]')
            self.assertEqual(Preferences(path).data,{})
    def test_translation_preserves_user_values(self):
        self.assertEqual(translate('Passwort','en'),'Password')
        self.assertEqual(translate('PaddyGameTV','en'),'PaddyGameTV')
    def test_paddy_crossing_access_requires_review(self):
        result=analyze_native(paddy())
        self.assertFalse(result['compatible_join_ladder'])
        self.assertFalse(result['live_ready'])
        self.assertTrue(any('🔒 Private Access' in x['only_left']+x['only_right'] for x in result['conflicts']))
    def test_nested_sets_produce_ordered_levels(self):
        t=example();t['groups']=['Member','Moderator']
        t['channels'][0].update(access='restricted',allowed_groups=['Member','Moderator'])
        t['channels'][1].update(access='restricted',allowed_groups=['Moderator'])
        result=analyze_native(t)
        self.assertTrue(result['compatible_join_ladder'])
        self.assertEqual([x['needed_join_power'] for x in result['levels']],[10,20])
        self.assertFalse(result['live_ready'])
    def test_wrapped_error_retains_cause_without_remote_text(self):
        from query import QueryError
        try:
            try:raise QueryError(256,'secret remote text')
            except QueryError as cause:raise SetupFailure('/tmp/backup.json') from cause
        except SetupFailure as error:data=report(error,None,'test')
        self.assertEqual(data['causes'][1]['error_code'],256)
        self.assertNotIn('secret',json.dumps(data))
