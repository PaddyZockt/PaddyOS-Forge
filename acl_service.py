"""Opt-in standalone ACL service. Never launched or installed by the desktop app."""
import argparse
import json
import os
import re
import signal
import threading
from datetime import datetime,timezone
from pathlib import Path
from query import Query
from rights import RightsWorkflow
from services import Target,Audit,digest
from template_model import validate


def validate_config(c):
    if not isinstance(c,dict) or set(c)!={'format','host','port','sid','username','fingerprint','server_uid','protected_group_ids','template','interval_seconds','live_enabled'}:
        raise ValueError('Dienstkonfiguration enthält fehlende oder unbekannte Felder.')
    if c['format']!='teamspeak-forge-acl-service/v1':raise ValueError('Falsche Dienstversion.')
    if type(c['port']) is not int or type(c['sid']) is not int:raise ValueError('Port und Server-ID müssen Ganzzahlen sein.')
    Target(c['host'],c['port'],c['sid'])
    if not isinstance(c['username'],str) or not c['username'].strip():raise ValueError('Benutzer fehlt.')
    if not isinstance(c['server_uid'],str) or not c['server_uid'].strip():raise ValueError('Server-UID fehlt.')
    if not isinstance(c['fingerprint'],str) or not re.fullmatch(r'SHA256:[A-Za-z0-9+/]{43}',c['fingerprint']):raise ValueError('Geprüfter SSH-Fingerprint erforderlich.')
    if not isinstance(c['protected_group_ids'],list) or not c['protected_group_ids'] or any(not isinstance(i,str) or not i.isdigit() or int(i)<1 for i in c['protected_group_ids']):
        raise ValueError('Geschützte Gruppen-IDs fehlen.')
    if type(c['interval_seconds']) is not int or not 15<=c['interval_seconds']<=3600:raise ValueError('Intervall 15 bis 3600 Sekunden.')
    if type(c['live_enabled']) is not bool:raise ValueError('live_enabled muss bool sein.')
    validate(c['template'])
    return c


def policy_digest(c):
    c=validate_config(c)
    return digest(c)


def write_status(path,data):
    path=Path(path);tmp=path.with_suffix('.pending')
    tmp.write_text(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(),**data),ensure_ascii=False,indent=2),encoding='utf-8')
    os.replace(tmp,path)


def sync_once(q,c,audit,backup_dir,dry_run=True):
    c=validate_config(c)
    w=RightsWorkflow(q,Target(c['host'],c['port'],c['sid']),audit,c['template'],c['protected_group_ids'])
    plan=w.preview()
    if plan['server_uid']!=c['server_uid']:raise ValueError('Dienstziel hat eine andere Server-UID.')
    if not dry_run and not c['live_enabled']:raise PermissionError('Livebetrieb ist in der Konfiguration ausgeschaltet.')
    if dry_run:return dict(plan=plan,applied=0,dry_run=True)
    backup_dir=Path(backup_dir);backup_dir.mkdir(parents=True,exist_ok=True)
    # No scheduled snapshots: backup is created only if a confirmed policy requires changes.
    backup=backup_dir/('pre_acl_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
    phrase=f"RIGHTS {c['host']}:{c['port']}/{c['sid']}"
    return w.apply(plan,backup,phrase,dry_run=False)


def main(argv=None):
    parser=argparse.ArgumentParser(description='TeamSpeak Forge ACL service. Standard: einmaliger Dry-Run.')
    parser.add_argument('--config',required=True)
    parser.add_argument('--state-dir',required=True)
    parser.add_argument('--watch',action='store_true',help='Nach jedem abgeschlossenen Zyklus erneut prüfen.')
    parser.add_argument('--print-policy',action='store_true',help='Konfigurationshash ausgeben, ohne Verbindung oder Passwort.')
    parser.add_argument('--apply',action='store_true',help='Bestätigte Policy tatsächlich anwenden.')
    parser.add_argument('--approved-policy',default='',help='SHA256 der vollständigen, geprüften Konfiguration.')
    args=parser.parse_args(argv)
    config_path=Path(args.config).resolve()
    c=validate_config(json.loads(config_path.read_text(encoding='utf-8')))
    approved=policy_digest(c)
    if args.print_policy:
        print(approved);return 0
    if args.apply and (not c['live_enabled'] or args.approved_policy!=approved):
        parser.error('Livebetrieb erfordert live_enabled=true und --approved-policy mit passendem Konfigurationshash.')
    password=os.environ.get('TSFORGE_QUERY_PASSWORD')
    if not password:parser.error('TSFORGE_QUERY_PASSWORD fehlt; kein Passwort in JSON oder Kommandozeile speichern.')
    state=Path(args.state_dir).resolve();state.mkdir(parents=True,exist_ok=True)
    lock=state/'acl-service.lock'
    try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    except FileExistsError:parser.error('Dienstsperre vorhanden. Erst laufenden Dienst prüfen; keine zweite Instanz starten.')
    os.close(fd)
    stop=threading.Event()
    for sig in (signal.SIGINT,signal.SIGTERM):signal.signal(sig,lambda *_:stop.set())
    audit=Audit(state/'acl-audit.jsonl')
    try:
        while not stop.is_set():
            # Editing a running service policy never silently authorizes a new policy.
            if policy_digest(validate_config(json.loads(config_path.read_text(encoding='utf-8'))))!=approved:
                raise ValueError('Dienstkonfiguration geändert. Stoppen und neu prüfen.')
            write_status(state/'status.json',dict(status='checking',dry_run=not args.apply,policy_sha256=approved))
            q=None
            try:
                q=Query(c['host'],c['port'],c['username'],password,fingerprint=c['fingerprint'])
                q.run('use',sid=c['sid'])
                q.tune_throttle()
                result=sync_once(q,c,audit,state/'backups',dry_run=not args.apply)
                write_status(state/'status.json',dict(status='dry_run' if not args.apply else 'configured_values_checked',
                    dry_run=not args.apply,policy_sha256=approved,result=result))
            finally:
                if q:q.close()
            if not args.watch:break
            stop.wait(c['interval_seconds'])
    except Exception as exc:
        # Never log credentials or arbitrary remote responses. Stop after uncertain writes.
        audit.emit('acl_service_stopped',error_type=type(exc).__name__)
        write_status(state/'status.json',dict(status='stopped_error',error_type=type(exc).__name__,
                     message='Dienst gestoppt. Gespeicherte Rechte bleiben bestehen. Diagnose erforderlich.'))
        return 1
    finally:lock.unlink(missing_ok=True)
    return 0

if __name__=='__main__':raise SystemExit(main())
