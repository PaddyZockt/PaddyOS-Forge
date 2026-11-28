import base64
import hashlib
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from host_trust import HostTrust, HostKeyChanged
from query import Query

PIN='SHA256:'+'a'*43
OTHER='SHA256:'+'b'*43
class TrustTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'trusted_hosts.json';self.store=HostTrust(self.path)
    def test_first_accept_persists(self):
        yes=Mock(return_value=True)
        self.store.verify('server',10022,'ssh-ed25519',PIN,yes)
        yes.assert_called_once_with('server',10022,'ssh-ed25519',PIN)
        self.assertEqual(HostTrust(self.path).expected('server',10022),PIN)
    def test_decline_never_saves(self):
        with self.assertRaises(PermissionError):self.store.verify('server',10022,'ssh-ed25519',PIN,lambda *a:False)
        self.assertFalse(self.path.exists())
    def test_remembered_key_never_prompts(self):
        self.store.verify('server',10022,'ssh-ed25519',PIN,lambda *a:True)
        confirm=Mock(side_effect=AssertionError('Must not prompt'))
        HostTrust(self.path).verify('server',10022,'ssh-ed25519',PIN,confirm)
    def test_changed_key_blocked_never_overwritten(self):
        self.store.verify('server',10022,'ssh-ed25519',PIN,lambda *a:True)
        original=self.path.read_bytes();confirm=Mock(return_value=True)
        with self.assertRaises(HostKeyChanged):self.store.verify('server',10022,'ssh-ed25519',OTHER,confirm)
        confirm.assert_not_called();self.assertEqual(self.path.read_bytes(),original)
    def test_changed_key_type_blocked(self):
        self.store.verify('server',10022,'ssh-ed25519',PIN,lambda *a:True)
        with self.assertRaises(HostKeyChanged):self.store.verify('server',10022,'ssh-rsa',PIN,lambda *a:True)
    def test_host_and_port_scoped(self):
        self.store.verify('server',10022,'ssh-ed25519',PIN,lambda *a:True)
        with self.assertRaises(PermissionError):self.store.verify('server',10023,'ssh-ed25519',PIN,lambda *a:False)
        with self.assertRaises(PermissionError):self.store.verify('other',10022,'ssh-ed25519',PIN,lambda *a:False)
    def test_corrupt_store_fails_closed(self):
        self.path.write_text('{broken')
        with self.assertRaises(ValueError):self.store.verify('server',10022,'ssh-ed25519',PIN,lambda *a:True)
    def test_failed_persistence_aborts(self):
        with patch('host_trust.os.replace',side_effect=OSError('disk error')):
            with self.assertRaises(OSError):self.store.verify('server',10022,'ssh-ed25519',PIN,lambda *a:True)
        self.assertFalse(self.path.exists());self.assertFalse(list(self.path.parent.glob('.host-trust-*')))
    def test_concurrent_pin_change_is_not_overwritten(self):
        def yes(*args):
            self.path.write_text(json.dumps({'format':'paddyzockt-host-trust-v1','hosts':{
                self.store.endpoint('server',10022):{'key_type':'ssh-ed25519','fingerprint':OTHER}}}))
            return True
        with self.assertRaises(HostKeyChanged):self.store.verify('server',10022,'ssh-ed25519',PIN,yes)
        self.assertEqual(self.store.expected('server',10022),OTHER)

class Key:
    def asbytes(self):return b'a fake test key, not a production credential'
    def get_name(self):return 'ssh-ed25519'
class FakeClient:
    def __init__(self):self.authenticated=False;self.closed=False;self.channel_open=False
    def set_missing_host_key_policy(self,policy):self.policy=policy
    def load_system_host_keys(self):pass
    def connect(self,host,**kwargs):
        self.policy.missing_host_key(self,host,Key())
        self.authenticated=True
    def get_transport(self):return self
    def open_session(self,timeout=None):
        self.channel_open=True
        return types.SimpleNamespace(invoke_shell=lambda:None,settimeout=lambda timeout:None)
    def invoke_shell(self,**kwargs):raise AssertionError('PTY must never be requested')
    def close(self):self.closed=True
class HandshakeTests(unittest.TestCase):
    def setUp(self):
        self.client=FakeClient()
        module=types.SimpleNamespace(SSHClient=lambda:self.client,MissingHostKeyPolicy=object,
                                     SSHException=RuntimeError,RejectPolicy=object)
        self.patch=patch.dict('sys.modules',paramiko=module);self.patch.start();self.addCleanup(self.patch.stop)
        self.greeting=patch.object(Query,'_greeting');self.greeting.start();self.addCleanup(self.greeting.stop)
    def test_consent_before_authentication(self):
        def handler(host,port,kind,pin):
            self.assertFalse(self.client.authenticated)
            self.assertEqual((host,port,kind),('server',10022,'ssh-ed25519'))
            self.assertEqual(pin,'SHA256:'+base64.b64encode(hashlib.sha256(Key().asbytes()).digest()).decode().rstrip('='))
        q=Query('server',10022,'user','not-a-real-password',trust_handler=handler)
        self.assertTrue(self.client.authenticated);q.close()
    def test_decline_aborts_before_authentication_and_closes(self):
        def no(*args):raise PermissionError('cancel')
        with self.assertRaises(PermissionError):Query('server',10022,'user','not-a-real-password',trust_handler=no)
        self.assertFalse(self.client.authenticated);self.assertTrue(self.client.closed)
        self.assertFalse(self.client.channel_open)
    def test_manual_pin_mismatch_cannot_be_overridden_by_dialog(self):
        confirm=Mock()
        with self.assertRaises(RuntimeError):Query('server',10022,'user','not-a-real-password',fingerprint=PIN,trust_handler=confirm)
        confirm.assert_not_called();self.assertFalse(self.client.authenticated);self.assertTrue(self.client.closed)

    def test_machine_query_session_never_requests_pty(self):
        q=Query('server',10022,'user','test',trust_handler=lambda *a:None)
        self.assertTrue(self.client.channel_open)
        q.close()
