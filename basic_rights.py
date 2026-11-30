"""Grundrechte fuer Vorlagenrollen.

TeamSpeak nimmt jemanden aus der Gast-Gruppe (Standard-Servergruppe) heraus, sobald er
eine andere Servergruppe bekommt. Eine leere Rolle darf dann weniger als ein Gast.
Darum erhaelt jede Vorlagenrolle als Basis das, was Gaeste auf diesem Server duerfen.
"""

# Verwaltung, Eigenschaften der Gruppe selbst und alles, was Forge gezielt anders regelt.
_FORBIDDEN_START = (
    'i_group_', 'b_group_', 'i_permission_', 'b_permission_', 'b_serverinstance_', 'b_serverquery_',
    'b_virtualserver_modify', 'b_virtualserver_delete', 'b_virtualserver_create', 'b_virtualserver_start',
    'b_virtualserver_stop', 'b_virtualserver_snapshot', 'b_virtualserver_permission', 'b_virtualserver_token_',
    'b_virtualserver_client_dblist', 'b_client_ban', 'i_client_ban', 'i_client_kick', 'b_client_kick',
    'i_client_move_power', 'b_client_delete', 'b_client_modify_dbproperties', 'b_client_create',
    'b_channel_delete', 'b_channel_modify', 'i_channel_modify', 'i_channel_delete',
)
_FORBIDDEN = {'i_icon_id', 'b_channel_create_temporary', 'i_channel_permission_modify_power'}
_ALLOWED = {'b_virtualserver_token_use'}


def is_basic(name):
    if name in _ALLOWED:
        return True
    return name.startswith(('b_', 'i_')) and name not in _FORBIDDEN and not name.startswith(_FORBIDDEN_START)


def basic_rights(guest_permissions):
    """{Recht: Wert} der Gast-Gruppe, die eine Rolle uebernehmen darf (ohne skip und negated)."""
    return {name: p['value'] for name, p in guest_permissions.items()
            if is_basic(name) and p['value'] != 0 and not p['skip'] and not p['negated']}
