"""Serialized SSH ServerQuery. Unknown keys fail closed; no mutation retries."""
import codecs
import base64
import hashlib
import re
import socket
import time
import zlib
from pathlib import Path
import os

READS = {'serverinfo','servergrouplist','channellist','clientlist','clientdblist',
         'servergrouppermlist','servergroupclientlist','channelinfo','channelpermlist',
         'whoami','serversnapshotcreate','version','permissionlist','clientpermlist','channelclientpermlist',
         'channelgrouplist','channelgrouppermlist','clientinfo','clientdbinfo','servergroupsbyclientid','instanceinfo','ftgetfileinfo'}
WRITES = {'channelmove','channeldelete','servergroupdel','clientmove','servergroupadd','channelcreate','channeledit','servergroupaddclient',
          'servergroupdelclient','serversnapshotdeploy','channeladdperm','channelclientaddperm','clientaddperm','serveredit','clientedit','servergroupaddperm','servergrouprename','ftinitupload'}
ANSI = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')

def escape(value):
    table = {'\\':'\\\\',' ':'\\s','|':'\\p','/':'\\/','\n':'\\n','\r':'\\r','\t':'\\t'}
    return ''.join(table.get(c,c) for c in str(value))

def unescape(value):
    table = {'s':' ','p':'|','/':'/','n':'\n','r':'\r','t':'\t','\\':'\\'}
    return re.sub(r'\\([sp/nrt\\])',lambda m:table[m[1]],value)

def parse_rows(line):
    return [dict((k,unescape(v)) for k,v in (f.split('=',1) for f in row.split() if '=' in f))
            for response_line in line.splitlines() for row in response_line.split('|') if '=' in row]

def response_rows(raw,command,fields):
    parsed=parse_rows(raw)
    # A context-only row (e.g. sgid=6) can leak from SSH line editing.
    # Match the entire request context; never discard arbitrary malformed data.
    context_commands={'servergroupclientlist','servergrouppermlist','channelpermlist','channelgrouppermlist',
                      'channelclientpermlist','clientpermlist','servergroupsbyclientid','clientdblist','clientdbinfo','channelinfo'}
    context={k:str(v) for k,v in fields.items()}
    if command in context_commands and context:
        parsed=[row for row in parsed if row!=context]
    return parsed


class QueryError(RuntimeError):
    def __init__(self, code, message, failed_permid=None):
        self.code = code
        # TeamSpeak nennt bei fehlenden Rechten zusaetzlich die ID des Rechts.
        self.failed_permid = failed_permid
        super().__init__(f'ServerQuery Fehler {code}: {message}')

class Query:
    # Sichere Pause zwischen zwei Befehlen, solange die Grenze des Servers unbekannt ist.
    SAFE_INTERVAL = 2.0
    FASTEST_INTERVAL = 0.35
    FLOOD_ERROR = 524
    interval = SAFE_INTERVAL
    # Vom Einrichtungsablauf freigegebene (Recht, Wert)-Paare der Gast-Gruppe.
    base_allowed = frozenset()

    def __init__(self, host, port, username, password, fingerprint=None, trust_handler=None):
        import paramiko
        if fingerprint and not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}', fingerprint):
            raise ValueError('SSH-Fingerprint muss SHA256:… sein (ohne =).')
        self.host = host
        self.client = paramiko.SSHClient()
        # In interactive app mode every received key passes the app's trust gate,
        # before SSHClient begins password authentication. No AutoAddPolicy.
        if trust_handler is not None or fingerprint:
            class Verify(paramiko.MissingHostKeyPolicy):
                def missing_host_key(policy, client, hostname, key):
                    actual='SHA256:'+base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip('=')
                    if fingerprint and actual!=fingerprint:
                        raise paramiko.SSHException('SSH-Schlüssel stimmt nicht mit dem erwarteten Fingerprint überein. Verbindung blockiert.')
                    if trust_handler is not None:
                        trust_handler(host,int(port),key.get_name(),actual)
            self.client.set_missing_host_key_policy(Verify())
        else:
            self.client.load_system_host_keys()
            self.client.set_missing_host_key_policy(paramiko.RejectPolicy())
        try:
            self.client.connect(host,port=int(port),username=username,password=password,
                                look_for_keys=False,allow_agent=False,timeout=10,auth_timeout=10,banner_timeout=10)
            # SSHClient.invoke_shell() requests a PTY. Machine Query sessions must
            # use the channel API directly, without terminal echo/line editing.
            transport=self.client.get_transport()
            if transport is None:raise ConnectionError('SSH transport unavailable.')
            self.channel=transport.open_session(timeout=10)
            self.channel.invoke_shell()
            self.channel.settimeout(30)
            self.pending=''
            self.decoder=codecs.getincrementaldecoder('utf-8')('strict')
            self.last=0
            self.broken=False
            self._greeting()
        except Exception:
            self.client.close()
            raise

    def _greeting(self):
        end=time.monotonic()+1
        while time.monotonic()<end:
            if self.channel.recv_ready():
                self.channel.recv(65536)
            else:
                time.sleep(.03)

    def _exchange(self, cmd):
        if self.broken:
            raise RuntimeError('Verbindung nach unklarer Antwort gesperrt. Neu verbinden.')
        wait=self.interval-(time.monotonic()-self.last)
        if wait>0: time.sleep(wait)
        self.last=time.monotonic()
        lines=[]
        try:
            self.channel.sendall((cmd+'\n').encode('utf-8'))
            end=time.monotonic()+60
            while time.monotonic()<end:
                if self.channel.recv_ready():
                    chunk=self.channel.recv(65536)
                    if not chunk: raise ConnectionError('SSH-Verbindung geschlossen.')
                    self.pending+=self.decoder.decode(chunk).replace('\r','')
                    if len(self.pending)+sum(map(len,lines))>32*1024*1024:
                        raise ValueError('Antwort überschreitet 32 MiB.')
                    while '\n' in self.pending:
                        line,self.pending=self.pending.split('\n',1)
                        line=ANSI.sub('',line).strip()
                        # Ignore SSH prompt echo, never interpret it as snapshot payload.
                        if line==cmd or line.endswith('> '+cmd): continue
                        # Remove only an exact command/prompt echo at line start.
                        match=re.match(r'^(?:[^\s=]*[>#]\s*)?'+re.escape(cmd)+r'(?=$|\s)',line)
                        if match:
                            line=line[match.end():].strip()
                            if not line:continue
                        if line.startswith('error id='):
                            err=parse_rows(line)[0]
                            if err.get('id')!='0':
                                permid=err.get('failed_permid','')
                                raise QueryError(int(err['id']),err.get('msg',''),int(permid) if permid.isdigit() else None)
                            return '\n'.join(lines)
                        if '=' in line and not line.startswith(('notify','TS3','Welcome')):
                            lines.append(line)
                elif self.channel.closed:
                    raise ConnectionError('SSH-Verbindung geschlossen.')
                else: time.sleep(.02)
            raise TimeoutError('Unvollständige Query-Antwort; keine automatische Wiederholung.')
        except QueryError:
            raise
        except Exception:
            self.broken=True
            raise

    def tune_throttle(self):
        """Liest die Flutgrenze des Servers und waehlt die Pause mit 20 % Reserve."""
        try:
            info=self.run('instanceinfo')[0]
            commands=int(info['serverinstance_serverquery_flood_commands'])
            seconds=int(info['serverinstance_serverquery_flood_time'])
            if commands<1 or seconds<1:raise ValueError('Unplausible Flutgrenze.')
        except (QueryError,KeyError,IndexError,ValueError):
            self.interval=self.SAFE_INTERVAL
        else:
            self.interval=min(self.SAFE_INTERVAL,max(self.FASTEST_INTERVAL,seconds/commands*1.2))
            self.flood_seconds=seconds
        return self.interval

    def run(self, command, *, flags=(), **kwargs):
        if command not in READS | {'use'}:
            raise ValueError('Schreibzugriff nur über den geprüften Workflow.')
        if command=='use' and (set(kwargs)!={'sid'} or int(kwargs['sid'])<1):
            raise ValueError('Virtueller Server muss explizit ausgewählt werden.')
        allowed={'clientlist':{'voice','groups','uid'},'channellist':{'flags','voice','limits'}}
        if not isinstance(flags,(list,tuple)) or any(f not in allowed.get(command,set()) for f in flags):
            raise ValueError('Nicht erlaubte Query-Option.')
        wire=self._command(command,kwargs)+''.join(' -'+f for f in flags)
        try:
            try:
                raw=self._exchange(wire)
            except QueryError as exc:
                if exc.code!=self.FLOOD_ERROR or self.interval>=self.SAFE_INTERVAL:raise
                # Nur Lesebefehle: abwarten, ab jetzt langsam und einmal erneut lesen.
                self.interval=self.SAFE_INTERVAL
                time.sleep(getattr(self,'flood_seconds',3))
                raw=self._exchange(wire)
        except Exception as exc:
            self._trace_read(command,kwargs,None,error_type=type(exc).__name__,error_code=getattr(exc,'code',None))
            raise
        result=response_rows(raw,command,kwargs)
        self._trace_read(command,kwargs,parse_rows(raw),normalized=result)
        return result

    def _trace_read(self,command,parameters,parsed,normalized=None,error_type=None,error_code=None):
        # Structural metadata only: never values, passwords, UIDs or nicknames.
        trace=getattr(self,'diagnostic_trace',[])
        def fields(rows):
            return [sorted(str(k)[:64] for k in row)[:24] for row in (rows or [])[:5]]
        trace.append(dict(command=command,parameter_names=sorted(parameters),
                          row_count=None if parsed is None else len(parsed),
                          response_field_sets=fields(parsed),normalized_field_sets=fields(normalized),
                          error_type=error_type,error_code=error_code))
        self.diagnostic_trace=trace[-100:]


    @staticmethod
    def _command(command, fields):
        if any(not re.fullmatch('[a-z_]+',k) for k in fields): raise ValueError('Ungültiger Parameter.')
        return command+''.join(' '+k+'='+escape(v) for k,v in fields.items())

    def mutate(self, command, **kwargs):
        if command not in WRITES-{'serversnapshotdeploy','ftinitupload'}: raise ValueError('Nicht erlaubte Änderung.')
        from rights_transport import validate_write
        validate_write(command,kwargs,self.base_allowed)
        return parse_rows(self._write_exchange(command,self._command(command,kwargs),kwargs))

    def upload_icon(self, data):
        """Laedt ein Icon in den virtuellen Server hoch und prueft, dass es vollstaendig ankam."""
        name='/icon_'+str(zlib.crc32(data))
        fields=dict(clientftfid=1+zlib.crc32(data)%60000,name=name,cid=0,cpw='',size=len(data),overwrite=1,resume=0)
        from rights_transport import validate_write
        validate_write('ftinitupload',fields)
        rows=parse_rows(self._write_exchange('ftinitupload',self._command('ftinitupload',fields),fields))
        if len(rows)!=1 or not rows[0].get('ftkey') or not str(rows[0].get('port','')).isdigit():
            raise ValueError('Icon-Upload wurde vom Server nicht angenommen.')
        # Die Datei selbst geht ueber einen zweiten Anschluss (Standard 30033) an denselben Server.
        with socket.create_connection((self.host,int(rows[0]['port'])),timeout=10) as connection:
            connection.sendall(rows[0]['ftkey'].encode('ascii')+data)
            connection.shutdown(socket.SHUT_WR)
        for attempt in range(5):
            try:
                info=self.run('ftgetfileinfo',cid=0,cpw='',name=name)
            except QueryError:
                info=[]
            if info and str(info[0].get('size'))==str(len(data)):return
            time.sleep(1)
        raise ValueError('Hochgeladenes Icon konnte nicht bestaetigt werden. Ist der Dateiuebertragungs-Port erreichbar?')

    def snapshot(self):
        # Snapshot is opaque Query wire text, not a `snapshot=` property.
        return self._exchange('serversnapshotcreate')

    def deploy(self, snapshot):
        from backup_core import validate_payload
        validate_payload(snapshot)
        return self._write_exchange('serversnapshotdeploy','serversnapshotdeploy '+snapshot,{})

    def _write_exchange(self,command,wire,fields):
        entry=dict(command=command,parameter_names=sorted(fields),error_type=None,error_code=None)
        try:
            return self._exchange(wire)
        except Exception as exc:
            entry.update(error_type=type(exc).__name__,error_code=getattr(exc,'code',None))
            raise
        finally:
            trace=getattr(self,'write_trace',[])
            trace.append(entry);self.write_trace=trace[-100:]

    def close(self): self.client.close()
