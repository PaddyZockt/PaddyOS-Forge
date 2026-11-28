"""Local SSH protocol acceptance: real Paramiko client and server, no TeamSpeak writes."""
import codecs
import socket
import threading
import unittest
from query import Query, QueryError
try:
    import paramiko
except ImportError:
    paramiko=None

@unittest.skipIf(paramiko is None,'Paramiko is not installed in this test environment')
class SSHProtocolIntegration(unittest.TestCase):
    def test_snapshot_roundtrip_over_nonterminal_ssh(self):
        class Server(paramiko.ServerInterface):
            pty_requested=False
            ready=threading.Event()
            def check_auth_password(self,username,password):return paramiko.AUTH_SUCCESSFUL
            def get_allowed_auths(self,username):return 'password'
            def check_channel_request(self,kind,chanid):return paramiko.OPEN_SUCCEEDED if kind=='session' else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
            def check_channel_pty_request(self,*args):self.pty_requested=True;return False
            def check_channel_shell_request(self,channel):self.ready.set();return True
        payload='hash=test|virtualserver_name=Local\\sTest|channels='+('x'*65536)
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(1);listener.settimeout(10)
        port=listener.getsockname()[1];server=Server();finished=threading.Event();errors=[];received=[];resources=[]
        def serve():
            try:
                conn,_=listener.accept();transport=paramiko.Transport(conn);resources.append(transport)
                transport.add_server_key(paramiko.RSAKey.generate(2048));transport.start_server(server=server)
                channel=transport.accept(10)
                if channel is None or not server.ready.wait(10):raise RuntimeError('SSH session not opened')
                channel.sendall(b'TS3\nWelcome to the TeamSpeak test protocol\n')
                pending=b''
                while True:
                    chunk=channel.recv(65536)
                    if not chunk:break
                    pending+=chunk
                    while b'\n' in pending:
                        line,pending=pending.split(b'\n',1);command=line.decode();received.append(command)
                        if command=='serversnapshotcreate':channel.sendall((payload+'\nerror id=0 msg=ok\n').encode())
                        elif command.startswith('serversnapshotdeploy '):channel.sendall(b'error id=0 msg=ok\n');finished.set()
                        else:channel.sendall(b'error id=256 msg=unsupported\n')
            except Exception as exc:
                if not finished.is_set():errors.append(exc)
            finally:
                for item in resources:item.close()
                listener.close()
        worker=threading.Thread(target=serve,daemon=True);worker.start();q=None
        try:
            q=Query('127.0.0.1',port,'test','not-a-production-password',trust_handler=lambda *a:None)
            self.assertEqual(q.snapshot(),payload)
            q.last=-999
            q.deploy(payload)
            self.assertTrue(finished.wait(5));self.assertFalse(server.pty_requested)
            self.assertEqual(received,['serversnapshotcreate','serversnapshotdeploy '+payload])
            self.assertEqual(q.write_trace[-1]['command'],'serversnapshotdeploy')
            self.assertNotIn(payload,str(q.write_trace))
            q.last=-999
            with self.assertRaises(QueryError):
                q.mutate('channeladdperm',cid='3',permsid='i_channel_needed_join_power',permvalue=1)
            self.assertEqual(q.write_trace[-1]['error_code'],256)
            self.assertEqual(q.write_trace[-1]['command'],'channeladdperm')
            self.assertNotIn('unsupported',str(q.write_trace))
        finally:
            if q:q.close()
            for item in resources:item.close()
            listener.close();worker.join(timeout=5)
        self.assertFalse(errors)
