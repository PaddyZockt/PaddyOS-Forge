"""Opaque snapshots, immutable exclusive writes and read-back verification."""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
SCHEMA='paddyzockt-ts3-snapshot-v2'
MAX_BYTES=32*1024*1024

def validate_payload(data):
    if not isinstance(data,str) or not 40<=len(data.encode('utf-8'))<=MAX_BYTES:
        raise ValueError('Snapshot leer, zu klein oder zu groß.')
    if any(c in data for c in '\r\n\x00'):
        raise ValueError('Snapshot muss aus genau einer Query-Zeile bestehen.')
    if not (data.startswith('hash=') and '|virtualserver_' in data or data.startswith('version=') and ' data=' in data):
        raise ValueError('Unbekannte Snapshot-Antwort; Sicherung abgebrochen.')

def snapshot_record(snapshot, host, sid, port=10022, uid=''):
    validate_payload(snapshot)
    return dict(format=SCHEMA,created_at=datetime.now(timezone.utc).isoformat(),host=host,
                port=int(port),virtual_server_id=int(sid),server_uid=uid,
                sha256=hashlib.sha256(snapshot.encode()).hexdigest(),snapshot=snapshot)

def validate_snapshot(record):
    if not isinstance(record,dict) or record.get('format') not in {SCHEMA,'paddyzockt-ts3-snapshot-v1'}:
        raise ValueError('Unbekanntes Backup-Format.')
    validate_payload(record.get('snapshot'))
    if hashlib.sha256(record['snapshot'].encode()).hexdigest()!=record.get('sha256'):
        raise ValueError('Backup-Prüfsumme stimmt nicht.')
    if not isinstance(record.get('host'),str) or not record['host'] or int(record.get('virtual_server_id',0))<1:
        raise ValueError('Backup-Ziel fehlt.')
    return True

def save_snapshot(record,path):
    validate_snapshot(record)
    dest=Path(path)
    # O_EXCL prevents clobbering existing files, including concurrent writers.
    fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(record,f,ensure_ascii=False,indent=2); f.flush(); os.fsync(f.fileno())
        if load_snapshot(dest)!=record: raise ValueError('Backup-Rückleseprüfung fehlgeschlagen.')
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return dest

def load_snapshot(path):
    if Path(path).stat().st_size>MAX_BYTES*6: raise ValueError('Backup-Datei zu groß.')
    r=json.loads(Path(path).read_text(encoding='utf-8')); validate_snapshot(r); return r

def capture(q,host,port,sid,path):
    info=q.run('serverinfo')
    if len(info)!=1 or not info[0].get('virtualserver_unique_identifier'):
        raise ValueError('Eindeutige Serveridentität konnte nicht gelesen werden.')
    payload=q.snapshot()
    after=q.run('serverinfo')
    if len(after)!=1 or after[0].get('virtualserver_unique_identifier')!=info[0]['virtualserver_unique_identifier']:
        raise ValueError('Server identity changed during snapshot capture; backup not accepted.')
    record=snapshot_record(payload,host,sid,port,info[0]['virtualserver_unique_identifier'])
    save_snapshot(record,path)
    return record

def create_live_snapshot(host,port,sid,username,password):
    from query import Query
    q=Query(host,port,username,password)
    try:
        q.run('use',sid=sid)
        info=q.run('serverinfo')[0]
        return snapshot_record(q.snapshot(),host,sid,port,info['virtualserver_unique_identifier'])
    finally: q.close()
