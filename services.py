"""Application workflows. No automatic rollback and no scheduled backups."""
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
from backup_core import capture, load_snapshot

@dataclass(frozen=True)
class Target:
    host: str
    port: int
    sid: int
    def __post_init__(self):
        if not self.host.strip() or not 1<=self.port<=65535 or self.sid<1: raise ValueError('Ungültiges Ziel.')

class Audit:
    def __init__(self,path): self.path=Path(path)
    def emit(self,event,**data):
        # Only caller-supplied safe metadata; never commands, responses or credentials.
        with self.path.open('a',encoding='utf-8') as f:
            f.write(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(),event=event,**data),ensure_ascii=False)+'\n')
            f.flush()


def inventory(q):
    groups=q.run('servergrouplist'); channels=q.run('channellist'); info=q.run('serverinfo')
    if not groups or any(not all(k in r for k in ('sgid','name','type')) for r in groups):
        raise ValueError('Unvollständige Gruppenliste.')
    if not channels or any(not all(k in r for k in ('cid','pid','channel_name')) for r in channels):
        raise ValueError('Unvollständige Channelliste.')
    if len(info)!=1 or not info[0].get('virtualserver_unique_identifier'):
        raise ValueError('Serveridentität fehlt.')
    return dict(groups=groups,channels=channels,uid=info[0]['virtualserver_unique_identifier'])


def digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def causes(exc):
    """Die Fehlerkette von aussen nach innen (der letzte Eintrag ist die Ursache)."""
    chain=[]
    while exc is not None and exc not in chain and len(chain)<8:
        chain.append(exc);exc=exc.__cause__
    return chain


def error_codes(exc):
    """Numerische ServerQuery-Fehlercodes aus der Kette, sicher fuers Protokoll."""
    result={}
    for item in causes(exc):
        if isinstance(getattr(item,'code',None),int):
            result['error_code']=item.code
            if getattr(item,'failed_permid',None) is not None:result['failed_permid']=item.failed_permid
    return result


class SetupFailure(RuntimeError):
    def __init__(self,path):
        self.backup=path
        super().__init__('Setup abgebrochen. Teiländerungen möglich. Backup: '+str(path))

    def describe(self):
        """Kurztext fuer den Bildschirm: welcher Schritt, welcher Befehl, welche Antwort."""
        facts={}
        for item in causes(self):
            # Innere Eintraege sind genauer und ueberschreiben die aeusseren.
            for key in ('stage','step','failed_command','target'):
                if getattr(item,key,None):facts[key]=getattr(item,key)
        lines=[]
        if 'step' in facts:lines.append('Betroffener Schritt: '+facts['step'])
        elif 'stage' in facts:lines.append('Abgebrochene Phase: '+facts['stage'])
        if 'failed_command' in facts:
            target=', '.join(f'{k}={v}' for k,v in facts.get('target',{}).items())
            lines.append('Letzter Befehl: '+facts['failed_command']+(f' ({target})' if target else ''))
        cause=causes(self)[-1]
        if cause is not self:lines.append(f'Fehlerursache: {cause}')
        if getattr(cause,'failed_permid',None) is not None:lines.append(f'Fehlendes Recht (ID): {cause.failed_permid}')
        return '\n'.join(lines)

class Workflows:
    def __init__(self,q,target,audit,template=None):
        from template_model import validate
        self.q=q; self.target=target; self.audit=audit
        self.template=validate(template) if template is not None else None
    def backup(self,path):
        r=capture(self.q,self.target.host,self.target.port,self.target.sid,path)
        self.audit.emit('backup_verified',sha256=r['sha256'],sid=self.target.sid)
        return r

    def restore(self,path,confirmation):
        record=load_snapshot(path)
        t=self.target
        if record.get('format')!='paddyzockt-ts3-snapshot-v2' or (record['host'],record['port'],record['virtual_server_id'])!=(t.host,t.port,t.sid):
            raise ValueError('Backup gehört nicht zu diesem Ziel oder ist ein nicht gebundenes Altformat.')
        if inventory(self.q)['uid']!=record['server_uid']: raise ValueError('Serveridentität stimmt nicht überein.')
        phrase=f'RESTORE {t.host}:{t.port}/{t.sid}'
        if confirmation!=phrase: raise PermissionError('Restore-Bestätigung fehlt.')
        # Mandatory rescue snapshot of current state before destructive deployment.
        rescue=Path(path).with_name('rescue_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
        self.backup(rescue)
        self.audit.emit('restore_start',sha256=record['sha256'])
        stage='snapshot_deploy'
        try:
            self.q.deploy(record['snapshot'])
            stage='reselect_restored_server'
            self.q.run('use',sid=t.sid)
            stage='post_restore_inventory'
            state=inventory(self.q)
            if state['uid']!=record['server_uid']: raise ValueError('Restore-Identität abweichend.')
            self.audit.emit('restore_finished_identity_checked')
            return state
        except Exception as exc:
            self.audit.emit('restore_unverified',error_type=type(exc).__name__,stage=stage,**error_codes(exc))
            error=RuntimeError('Restore-Ergebnis unklar. Neu verbinden und Diagnose ausführen. Keine automatische Wiederholung.'
                               f'\nAbgebrochene Phase: {stage}\nFehlerursache: {exc}')
            error.stage=stage
            raise error from exc

