import tempfile
import unittest
from pathlib import Path
from services import Workflows,Target,Audit
from query import QueryError
from test_safety import Fake,PAYLOAD

class RestoreContextTests(unittest.TestCase):
    def test_restore_reselects_original_server_before_verification(self):
        class Server(Fake):
            selected=True
            def run(self,command,**fields):
                if command=='use':
                    if fields['sid']!=1:raise AssertionError('Wrong server selected')
                    self.selected=True
                if command=='serverinfo' and not self.selected:raise QueryError(1794,'not selected')
                return super().run(command,**fields)
            def deploy(self,snapshot):
                super().deploy(snapshot);self.selected=False
        with tempfile.TemporaryDirectory() as d:
            q=Server();w=Workflows(q,Target('test',10022,1),Audit(Path(d)/'audit'));path=Path(d)/'backup.json'
            w.backup(path);result=w.restore(path,'RESTORE test:10022/1')
            self.assertEqual(result['uid'],'server-uid')
            commands=[c for c,_ in q.calls];position=commands.index('deploy')
            self.assertEqual(commands[position+1],'use')
            self.assertEqual(commands.count('deploy'),1)
    def test_identity_change_during_capture_is_not_saved_as_valid_backup(self):
        with tempfile.TemporaryDirectory() as d:
            q=Fake();w=Workflows(q,Target('test',10022,1),Audit(Path(d)/'audit'));path=Path(d)/'backup.json'
            def changed():q.state['uid']='different-server';return PAYLOAD
            q.snapshot=changed
            with self.assertRaises(ValueError):w.backup(path)
            self.assertFalse(path.exists())
