"""Einrichten ohne Fenster: Vorschau zeigen und erst nach SETUP+SYNC anwenden.

Beispiel:
    py -3 tools/einrichten.py --host 192.0.2.10 --owner-gruppe 6

Das Passwort wird verdeckt abgefragt und nirgends gespeichert.
"""
import argparse
import getpass
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

PROJEKT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJEKT))

from desktop_ui import Preferences
from error_report import report
from full_setup import TemplateSetupWorkflow
from host_trust import HostTrust
from query import Query
from services import Audit, Target, SetupFailure
from template_model import loads

# Derselbe Datenordner wie im Programm (Backups, Protokoll, bekannte SSH-Schluessel).
DATEN = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'PaddyZocktNetworkManager'


def argumente(argv=None):
    parser = argparse.ArgumentParser(description='TeamSpeak-Server aus einer Vorlage einrichten.')
    parser.add_argument('--host', required=True, help='Adresse des TeamSpeak-Servers')
    parser.add_argument('--port', type=int, default=10022, help='SSH-ServerQuery-Port')
    parser.add_argument('--sid', type=int, default=1, help='ID des virtuellen Servers')
    parser.add_argument('--benutzer', default='serveradmin')
    parser.add_argument('--owner-gruppe', required=True, help='Gruppen-ID deiner Owner-Gruppe')
    parser.add_argument('--vorlage', type=Path, default=PROJEKT / 'examples' / 'paddyzockt.json')
    return parser.parse_args(argv)


def zusammenfassung(plan):
    """Lesbare Kurzfassung des Plans."""
    umbenannt = sum('channel_name' in e['fields'] for e in plan['channel_edits'])
    verschoben = sum('cpid' in e['fields'] for e in plan['channel_edits'])
    rename = plan['owner_rename']
    zeilen = [f'  Neu anlegen:      {len(plan["structure"])}']
    zeilen += [f'      {item["kind"]}: {item["name"]}' for item in plan['structure']]
    zeilen += [
        f'  Owner-Gruppe:     {rename["old"] + " -> " + rename["new"] if rename else "bleibt"}',
        f'  Gruppen umbenennen: {len(plan["group_renames"])}',
        f'  Gruppenicons:     {len(plan["icon_operations"])}',
        f'  Umbenennen:       {umbenannt}',
        f'  Verschieben:      {verschoben}',
        f'  Neu sortieren:    {len(plan["order_operations"])}',
        f'  Gruppenrechte:    {len(plan["future_user_guards"])}',
        f'  Zugangsrechte:    {len(plan["projected_rights"]["operations"])}',
        f'  Blocker:          {len(plan["blockers"])}',
    ]
    zeilen += ['      ' + blocker for blocker in plan['blockers']]
    return '\n'.join(zeilen)


def frage_schluessel(host, port, key_type, fingerprint):
    print(f'\nNeuer SSH-Schluessel von {host}:{port} ({key_type})\n{fingerprint}')
    return input('Diesem Server vertrauen? (j/n): ').strip().lower() == 'j'


def fortschritt(text):
    print(f'  {datetime.now():%H:%M:%S}  {text[:90]:<90}', end='\r', flush=True)


def main(argv=None):
    a = argumente(argv)
    DATEN.mkdir(parents=True, exist_ok=True)
    template = loads(a.vorlage.read_text(encoding='utf-8-sig'))
    ziel = Target(a.host, a.port, a.sid)
    print(f'Vorlage: {template["name"]}   Ziel: {a.host}:{a.port}, Server {a.sid}')
    print('Zuerst wird nur gelesen. Beim Tippen des Passworts bleibt die Zeile leer.\n')
    password = getpass.getpass(f'Passwort fuer {a.benutzer}: ')
    trust = HostTrust(DATEN / 'trusted_hosts.json')

    def verbinden():
        q = Query(a.host, a.port, a.benutzer, password,
                  trust_handler=lambda h, p, k, f: trust.verify(h, p, k, f, frage_schluessel))
        q.run('use', sid=a.sid)
        print(f'Pause zwischen zwei Abfragen: {q.tune_throttle():.2f} Sekunden')
        return q

    def ablauf(q):
        return TemplateSetupWorkflow(q, ziel, Audit(DATEN / 'audit.jsonl'), template, [a.owner_gruppe], fortschritt)

    q = None
    schreibt = False
    try:
        start = time.monotonic()
        q = verbinden()
        plan = ablauf(q).preview()
        (DATEN / 'template_setup_plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
        q.close()
        q = None
        print(f'\n\nVORSCHAU (nach {int(time.monotonic() - start)} Sekunden)\n{zusammenfassung(plan)}')
        if plan['blockers']:
            print('Mit Blockern wird nichts geaendert.')
            return 1
        if input('\nZum Anwenden SETUP+SYNC eingeben (alles andere beendet ohne Aenderung): ').strip() != 'SETUP+SYNC':
            print('Beendet. Am Server wurde nichts geaendert.')
            return 0
        start = time.monotonic()
        # Neu verbinden: der Server trennt Verbindungen, die laenger nichts tun.
        q = verbinden()
        sicherung = DATEN / 'backups' / f'pre_full_setup_{datetime.now():%Y%m%d_%H%M%S}.json'
        sicherung.parent.mkdir(exist_ok=True)
        schreibt = True
        result = ablauf(q).apply(plan, sicherung, f'SETUP {a.host}:{a.port}/{a.sid}', dry_run=False, managed_ack=True)
        (DATEN / 'tsforge_apply_result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        Preferences(DATEN / 'preferences.json').save(template=template)
        print(f'\n\nERFOLG: {result["applied"]} Aenderungen, eingestellte Werte geprueft. '
              f'Dauer {int(time.monotonic() - start)} Sekunden.')
        return 0
    except Exception as exc:
        (DATEN / 'tsforge_error_details.json').write_text(
            json.dumps(report(exc, q, 'tools/einrichten'), ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'\n\nFEHLER: {type(exc).__name__}: {exc}')
        if isinstance(exc, SetupFailure):
            print(exc.describe())
            print('Teilaenderungen sind moeglich. Nichts wiederholen, erst pruefen.')
        elif not schreibt:
            print('Am Server wurde nichts geaendert.')
        else:
            print('Bitte erst pruefen, ob etwas geaendert wurde (Protokoll audit.jsonl).')
        return 1
    finally:
        if q:
            q.close()


if __name__ == '__main__':
    sys.exit(main())
