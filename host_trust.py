"""Explicit first-use consent; changed host keys always fail closed."""
import json
import os
import re
import tempfile
from pathlib import Path

class HostKeyChanged(RuntimeError): pass

class HostTrust:
    def __init__(self,path): self.path=Path(path)
    @staticmethod
    def endpoint(host,port): return json.dumps([host.strip().lower(),int(port)],separators=(',',':'))
    def records(self):
        if not self.path.exists(): return {}
        try:
            data=json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(data,dict) or data.get('format')!='paddyzockt-host-trust-v1' or not isinstance(data.get('hosts'),dict):
                raise ValueError('Ungültiges Format.')
            for row in data['hosts'].values():
                if not isinstance(row,dict) or not isinstance(row.get('key_type'),str) or not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}',row.get('fingerprint','')):
                    raise ValueError('Ungültiger gespeicherter Schlüssel.')
            return data['hosts']
        except Exception as exc:
            raise ValueError('Gespeicherte SSH-Vertrauensdaten sind nicht lesbar. Verbindung aus Sicherheitsgründen gesperrt.') from exc
    def expected(self,host,port):
        return self.records().get(self.endpoint(host,port),{}).get('fingerprint')
    def verify(self,host,port,key_type,fingerprint,confirm):
        if not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}',fingerprint): raise ValueError('Ungültiger Fingerprint.')
        records=self.records(); endpoint=self.endpoint(host,port)
        old=records.get(endpoint)
        new={'key_type':key_type,'fingerprint':fingerprint}
        if old:
            if old!=new:
                raise HostKeyChanged('SSH-Schlüssel geändert für '+host+':'+str(port)+'.\nGespeichert: '+old['fingerprint']+'\nEmpfangen: '+fingerprint+'\nVerbindung blockiert. Schlüsselwechsel unabhängig prüfen.')
            return
        if not confirm(host,port,key_type,fingerprint):
            raise PermissionError('SSH-Verbindung vom Benutzer abgebrochen. Schlüssel wurde nicht gespeichert.')
        # Re-read after modal user interaction; never overwrite a changed pin.
        current=self.records()
        if endpoint in current and current[endpoint]!=new: raise HostKeyChanged('Vertrauensdaten während Bestätigung geändert.')
        current[endpoint]=new
        self.path.parent.mkdir(parents=True,exist_ok=True)
        fd,name=tempfile.mkstemp(prefix='.host-trust-',dir=self.path.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:
                json.dump({'format':'paddyzockt-host-trust-v1','hosts':current},f,ensure_ascii=False,indent=2)
                f.flush();os.fsync(f.fileno())
            os.replace(name,self.path)
        finally:
            Path(name).unlink(missing_ok=True)
