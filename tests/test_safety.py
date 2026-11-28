import codecs
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from backup_core import *
from services import *
from query import Query, QueryError, escape, unescape, parse_rows

PAYLOAD='hash=abc1234567890123456789012345678901234567890|virtualserver_name=Test\\sServer'
class Fake:
    def __init__(self):
        self.state=dict(uid='server-uid',groups=[dict(sgid='6',name='Server Admin',type='1')],
                        channels=[dict(cid='1',pid='0',channel_name='Default Channel')])
        self.calls=[]; self.fail=False
    def run(self,cmd,**kw):
        self.calls.append((cmd,kw))
        if cmd=='clientlist': return [dict(clid='42',client_type='0',client_nickname='Test') ]
        if cmd=='serverinfo': return [dict(virtualserver_unique_identifier=self.state['uid'])]
        if cmd=='servergrouplist': return copy.deepcopy(self.state['groups'])
        if cmd=='channellist': return copy.deepcopy(self.state['channels'])
        return []
    def snapshot(self): self.calls.append(('snapshot',{})); return PAYLOAD
    def mutate(self,cmd,**kw):
        self.calls.append((cmd,kw))
        if self.fail: raise ConnectionError('lost')
        if cmd=='servergroupadd':
            n=str(len(self.state['groups'])+10)
            self.state['groups'].append(dict(sgid=n,name=kw['name'],type='1')); return [dict(sgid=n)]
        if cmd=='channelcreate':
            n=str(len(self.state['channels'])+10)
            self.state['channels'].append(dict(cid=n,pid=str(kw['cpid']),channel_name=kw['channel_name']))
            return [dict(cid=n)]
        return []
    def deploy(self,s): self.calls.append(('deploy',{}))

class Safety(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.q=Fake()
        self.w=Workflows(self.q,Target('test',10022,1),Audit(self.root/'audit.jsonl'))
        self.path=self.root/'backup.json'
    def writes(self): return [c for c,k in self.q.calls if c in {'servergroupadd','channelcreate','deploy'}]
    def test_wire_text_round_trip(self):
        record=snapshot_record(PAYLOAD,'test',1,uid='server-uid');save_snapshot(record,self.path)
        self.assertEqual(load_snapshot(self.path)['snapshot'],PAYLOAD)
        with self.assertRaises(FileExistsError):save_snapshot(record,self.path)
    def test_modern_snapshot(self): validate_payload('version=3 data='+'a'*100)
    def test_corrupt_snapshot(self):
        r=snapshot_record(PAYLOAD,'test',1);r['snapshot']+='x'
        with self.assertRaises(ValueError):validate_snapshot(r)
    def test_injection_blocked(self):
        for s in [PAYLOAD+'\nserverdelete sid=1',PAYLOAD+'\r',PAYLOAD+'\x00','snapshot=not-a-snapshot']:
            with self.assertRaises(ValueError):validate_payload(s)
    def test_restore_requires_exact_confirmation(self):
        self.w.backup(self.path)
        with self.assertRaises(PermissionError):self.w.restore(self.path,'yes')
        self.assertNotIn('deploy',self.writes())
    def test_restore_rejects_wrong_target(self):
        self.w.backup(self.path); self.q.state['uid']='different'
        with self.assertRaises(ValueError):self.w.restore(self.path,'RESTORE test:10022/1')
        self.assertNotIn('deploy',self.writes())
    def test_restore_has_rescue_backup(self):
        self.w.backup(self.path);self.w.restore(self.path,'RESTORE test:10022/1')
        self.assertEqual(len(list(self.root.glob('rescue_*.json'))),1)
        self.assertEqual(self.writes(),['deploy'])
    def test_query_run_rejects_all_write_commands(self):
        q=object.__new__(Query)
        for cmd in ['serverdelete','servergroupdelclient','channelcreate','serversnapshotdeploy']:
            with self.assertRaises(ValueError):q.run(cmd)
    def test_escape_roundtrip(self):
        text='a \\s|/\n\r\t😀';self.assertEqual(unescape(escape(text)),text)
    def test_audit_contains_no_payload(self):
        self.w.backup(self.path)
        text=(self.root/'audit.jsonl').read_text();self.assertNotIn(PAYLOAD,text)
        for line in text.splitlines():self.assertIn('event',json.loads(line))

    def test_legacy_backup_cannot_restore(self):
        r=snapshot_record(PAYLOAD,'test',1);r['format']='paddyzockt-ts3-snapshot-v1'
        save_snapshot(r,self.path)
        with self.assertRaises(ValueError):self.w.restore(self.path,'RESTORE test:10022/1')
        self.assertFalse(self.writes())
    def test_fs_failure_removes_partial_backup(self):
        with patch('backup_core.os.fsync',side_effect=OSError('disk failure')):
            with self.assertRaises(OSError):self.w.backup(self.path)
        self.assertFalse(self.path.exists())



class Channel:
    closed=False
    def __init__(self,chunks):self.chunks=list(chunks);self.sent=[]
    def recv_ready(self):return bool(self.chunks)
    def recv(self,n):return self.chunks.pop(0)
    def sendall(self,s):self.sent.append(s)

class Transport(unittest.TestCase):
    def make(self,chunks):
        q=object.__new__(Query);q.channel=Channel(chunks);q.pending='';q.decoder=codecs.getincrementaldecoder('utf-8')('strict');q.last=-999;q.broken=False;return q
    def test_chunked_unicode_and_snapshot(self):
        # UTF-8 boundaries may occur in the middle of an emoji.
        payload=PAYLOAD+'😀'
        raw=(payload+'\nerror id=0 msg=ok\n').encode()
        cut=raw.index('😀'.encode())+2
        q=self.make([raw[:cut],raw[cut:]])
        self.assertEqual(q.snapshot(),payload)
    def test_error_is_not_snapshot(self):
        q=self.make([b'error id=2568 msg=insufficient\\spermissions\n'])
        with self.assertRaises(QueryError):q.snapshot()
    def test_echo_removed(self):
        q=self.make([b'serveradmin@9987(1):online> serversnapshotcreate\n'+PAYLOAD.encode()+b'\nerror id=0 msg=ok\n'])
        self.assertEqual(q.snapshot(),PAYLOAD)

    def test_fragmented_ansi_response(self):
        q=self.make([b'\x1b[32mname=Hello\\sWorld|name=Other\x1b[0m\nerr',b'or id=0 msg=ok\n'])
        self.assertEqual(q.run('servergrouplist'),[{'name':'Hello World'},{'name':'Other'}])
    def test_timeout_poison_connection_no_retry(self):
        q=self.make([])
        with patch('query.time.monotonic',side_effect=[100,100,100,161]):
            with self.assertRaises(TimeoutError):q.snapshot()
        self.assertTrue(q.broken)
        with self.assertRaises(RuntimeError):q.snapshot()
        self.assertEqual(len(q.channel.sent),1)

if __name__=='__main__':unittest.main()
