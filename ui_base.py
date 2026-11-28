# -*- coding: utf-8 -*-
"""Shared desktop state, diagnostic report display and backup inspection."""
import json
import queue
import re
import threading
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from version import VERSION

APP = 'PaddyOS Forge'
GROUPS = ['🛡️ Administrator', '🔨 Moderator', '🎧 Community Member', '🌱 Newcomer', '🤖 Bot', '🎥 Stream Guest', '🔒 Private Access']
CHANNELS = [
    '[cspacer]📡 PADDYZOCKT.FUN NETWORK', '🛰️ UPLINK', '» Gateway «', '» AFK Node «',
    '🎮 GAMING SECTOR', '▸ Public Server', '▸ Private Lobby', '▸ Ranked Zone',
    '▸ Casual Mode', '🎥 BROADCAST TOWER', '▸ LIVE ON AIR 🔴', '▸ Recording',
    '▸ Co-Stream Booth', '▸ Cutting Room', '💬 SOCIAL HUB', '▸ Lounge',
    '▸ Late Night', '▸ Musikbox 🎵', '🔧 SYSTEM CORE', '▸ Admin Terminal',
    '▸ Staff Only', '📁 ARCHIV', '▸ /dev/null'
]
RESTRICTED = {'▸ Private Lobby', '▸ Recording', '▸ Co-Stream Booth', '▸ Admin Terminal', '▸ Staff Only'}
ANSI = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')


def cleaned(v):
    return ANSI.sub('', str(v)).strip()


def valid_rows(block, key):
    if not isinstance(block, dict) or not block.get('ok'):
        return []
    return [r for r in block.get('data', []) if isinstance(r, dict) and key in r and cleaned(r[key])]


def analyze(report, template=None):
    if template is not None:
        from template_diagnostics import analyze_template
        return analyze_template(report, template)
    findings = []
    def add(level, subject, message):
        findings.append((level, subject, message))
    servers = valid_rows(report.get('serverinfo'), 'virtualserver_name')
    groups = valid_rows(report.get('groups'), 'sgid')
    channels = valid_rows(report.get('channels'), 'cid')
    if not servers:
        add('UNGEPRÜFT', 'Server', 'Serverinformationen konnten nicht vollständig gelesen werden.')
    else:
        name = cleaned(servers[0]['virtualserver_name'])
        add('OK' if name == '📡 PaddyZockt.fun Network' else 'ABWEICHUNG', 'Servername', name)
    groups = [r for r in groups if cleaned(r.get('type', '1')) == '1']
    names = {cleaned(r.get('name', '')): r for r in groups}
    for name in ['Server Admin'] + GROUPS:
        if name not in names:
            add('FEHLER', 'Gruppe', f'{name} fehlt.')
        else:
            add('OK', 'Gruppe', f'{name} vorhanden (SGID {cleaned(names[name]["sgid"])}).')
    for name in GROUPS:
        if name in names:
            row = names[name]
            needed = cleaned(row.get('n_member_addp', '?'))
            add('UNGEPRÜFT', 'Gruppenvergabe', f'{name}: angezeigte Vergabestärke {needed}; effektive Vergaberechte nicht bewiesen.')
    c_by_name = {cleaned(r.get('channel_name', '')): r for r in channels}
    for name in CHANNELS:
        if name not in c_by_name:
            add('FEHLER', 'Channel', f'{name} fehlt.')
    if 'Default Channel' in c_by_name:
        add('ABWEICHUNG', 'Alter Channel', 'Default Channel existiert noch (nicht automatisch löschen).')
    if '» Gateway «' in c_by_name:
        cid = cleaned(c_by_name['» Gateway «']['cid'])
        detail = report.get('channel_details', {}).get(cid, {})
        info = valid_rows(detail.get('info'), 'channel_flag_default')
        if info and info[0]['channel_flag_default'] in ('0', '1'):
            default = info[0]['channel_flag_default'] == '1'
            add('OK' if default else 'ABWEICHUNG', 'Gateway',
                'Gateway ist Standardchannel.' if default else 'Gateway ist nicht als Standardchannel eingestellt.')
        else:
            add('UNGEPRÜFT', 'Gateway', 'Standardchannel-Status konnte nicht gelesen werden.')
    for name in sorted(RESTRICTED):
        if name in c_by_name:
            add('UNGEPRÜFT', 'Zugriffsschutz', f'{name}: tatsächliche effektive Join-Rechte nicht verifiziert.')
    if '» AFK Node «' in c_by_name:
        add('UNGEPRÜFT', 'AFK', 'Sprachsperre muss anhand der wirksamen Channel-Rechte geprüft werden.')
    if not groups or not channels:
        add('UNGEPRÜFT', 'Datenqualität', 'Gruppen- oder Channelliste fehlt bzw. ist unvollständig.')
    # Numeric permission IDs must come from this server, never from a hardcoded table.
    mapping = {cleaned(r['permid']): cleaned(r['permname'])
               for r in valid_rows(report.get('permission_catalog'), 'permid') if r.get('permname')}
    for cid, detail in sorted(report.get('channel_details', {}).items()):
        block = detail.get('permissions')
        if not isinstance(block, dict) or not block.get('ok'):
            add('UNGEPRÜFT', 'Channelrechte', f'{detail.get("name", cid)}: Rechte konnten nicht gelesen werden.')
            continue
        for row in block.get('data', []):
            symbol = mapping.get(cleaned(row.get('permid', '')), '')
            if symbol in ('i_channel_needed_join_power', 'i_channel_needed_talk_power'):
                add('INFO', 'Konfigurierte Rechte',
                    f'{detail.get("name", cid)}: {symbol}={row.get("permvalue", "?")}; '
                    'Einzelwert, kein Nachweis effektiver Nutzerrechte.')
    return findings


def export_report(report, template=None):
    from copy import deepcopy
    result = deepcopy(report)
    findings = analyze(report, template)
    if template is not None:
        result["template"] = deepcopy(template)
    result['diagnostic_schema_version'] = 1
    result['analyzer_version'] = VERSION
    result['findings'] = [dict(status=a, area=b, message=c) for a,b,c in findings]
    result['summary'] = {
        'total': len(findings),
        'errors_and_deviations': sum(a in ('FEHLER', 'ABWEICHUNG') for a,_,_ in findings),
        'unchecked': sum(a == 'UNGEPRÜFT' for a,_,_ in findings),
        'effective_permissions_verified': False,
    }
    return result


class Manager(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP + ' · ' + VERSION)
        self.geometry('1080x760')
        self.minsize(780, 520)
        self.report = None
        self.events = queue.Queue()
        self.running = False
        self.host = tk.StringVar(value='')
        self.port = tk.StringVar(value='10022')
        self.sid = tk.StringVar(value='1')
        self.user = tk.StringVar(value='serveradmin')
        self.password = tk.StringVar()
        self.status = tk.StringVar(value='Bereit · Diagnose und Snapshot-Backup verfügbar')
        self.snapshot_info = tk.StringVar(value='Noch kein Backup geladen oder erstellt')
        self.dashboard = tk.StringVar(value='Dashboard: Noch keine Live-Daten')
        self._ui()
        self.after(150, self.poll)


    def display(self, report):
        self.report = export_report(report, getattr(self, "active_template", None))
        self.tree.delete(*self.tree.get_children())
        findings = [(r["status"], r["area"], r["message"]) for r in self.report["findings"]]
        for level, subject, detail in findings:
            self.tree.insert('', 'end', values=(level, subject, detail), tags=(level,))
        self.save_btn.configure(state='normal')
        count = sum(level in ('FEHLER', 'ABWEICHUNG') for level, _, _ in findings)
        self.status.set(f'Diagnose abgeschlossen: {len(findings)} Prüfpunkte, {count} Fehler/Abweichungen. Nicht geprüfte Rechte separat beachten.')
        servers = valid_rows(report.get('serverinfo'), 'virtualserver_name')
        if servers:
            info = servers[0]
            self.dashboard.set('Dashboard: '+cleaned(info.get('virtualserver_name','?'))+' | Nutzer '+cleaned(info.get('virtualserver_clientsonline','?'))+'/'+cleaned(info.get('virtualserver_maxclients','?'))+' | Channels '+str(len(valid_rows(report.get('channels'),'cid')))+' | Uptime '+cleaned(info.get('virtualserver_uptime','?'))+' s')

    def open_report(self):
        filename = filedialog.askopenfilename(title='Diagnosebericht öffnen', filetypes=[('JSON', '*.json')])
        if not filename:
            return
        try:
            report = json.loads(Path(filename).read_text(encoding='utf-8'))
            if not isinstance(report, dict) or 'channels' not in report or 'groups' not in report:
                raise ValueError('Keine gültige TeamSpeak-Diagnose-Datei')
            self.display(report)
        except Exception as exc:
            self.dialogs.showerror('Bericht konnte nicht geöffnet werden', str(exc))

    def save_report(self):
        if self.report is None:
            return
        default = 'paddyzockt_ts3_diagnose_' + datetime.now().strftime('%Y%m%d_%H%M%S') + '.json'
        filename = filedialog.asksaveasfilename(defaultextension='.json', initialfile=default, filetypes=[('JSON', '*.json')])
        if filename:
            try:
                Path(filename).write_text(json.dumps(self.report, ensure_ascii=False, indent=2), encoding='utf-8')
                self.status.set('Bericht gespeichert: ' + filename)
            except Exception as exc:
                self.dialogs.showerror('Speichern fehlgeschlagen', str(exc))

    def credentials(self):
        port, sid = int(self.port.get()), int(self.sid.get())
        if not (1 <= port <= 65535 and sid >= 1):
            raise ValueError('Port oder Server-ID ungültig.')
        if not self.host.get().strip() or not self.user.get().strip() or not self.password.get():
            raise ValueError('Host, Benutzer und Passwort müssen ausgefüllt sein.')
        return (self.host.get().strip(), port, sid, self.user.get().strip(), self.password.get())

    def check_backup(self):
        path = filedialog.askopenfilename(title='TeamSpeak-Backup auswählen', filetypes=[('TeamSpeak Snapshot', '*.json')])
        if not path:
            return
        try:
            from backup_core import load_snapshot
            record = load_snapshot(path)
            self.snapshot_info.set('Geprüft: '+Path(path).name+' · Server-ID '+str(record['virtual_server_id'])+' · '+record['created_at'])
            self.dialogs.showinfo('Backup geprüft', 'Format und SHA-256-Prüfsumme sind gültig.\n\nDas beweist die Dateiintegrität, NICHT die erfolgreiche Wiederherstellbarkeit.\n\nRestore ersetzt den virtuellen Serverzustand und erfordert eine separate Bestätigung.')
        except Exception as exc:
            self.dialogs.showerror('Backup ungültig', str(exc))

