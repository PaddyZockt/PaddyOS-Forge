"""Rechen- und Textlogik des Einrichtungs-Assistenten (ohne Tk, damit testbar)."""


def plan_rows(plan):
    """Die Vorschau als Liste (Beschriftung, Anzahl) in der Reihenfolge der Ausführung."""
    edits = plan['channel_edits']
    renamed_groups = len(plan['group_renames']) + bool(plan['owner_rename'])
    return [
        ('Gruppen und Channels neu anlegen', len(plan['structure'])),
        ('Gruppen umbenennen', renamed_groups),
        ('Channels umbenennen oder ändern', sum('cpid' not in e['fields'] for e in edits)),
        ('Channels verschieben', sum('cpid' in e['fields'] for e in edits)),
        ('Channels sortieren', len(plan['order_operations'])),
        ('Gruppenrechte setzen', len(plan['future_user_guards'])),
        ('Zugangsrechte setzen', len(plan['projected_rights']['operations'])),
        ('Gruppenicons setzen', len(plan['icon_operations'])),
    ]


def total_changes(plan):
    return sum(count for _, count in plan_rows(plan))


DESCRIPTIONS = {
    'servergroupadd': 'Gruppe angelegt', 'servergrouprename': 'Gruppe umbenannt',
    'channelcreate': 'Channel angelegt', 'channeledit': 'Channel geändert', 'channelmove': 'Channel verschoben',
    'channeladdperm': 'Channelrecht gesetzt', 'channelclientaddperm': 'Benutzerzugang gesetzt',
    'clientaddperm': 'Benutzerrecht gesetzt', 'servergroupaddperm': 'Gruppenrecht gesetzt',
    'serveredit': 'Servername gesetzt', 'clientmove': 'Benutzer verschoben', 'clientedit': 'Sprecherstatus gesetzt',
    'ftinitupload': 'Icon hochgeladen',
}


def describe_write(command, fields):
    """Eine Zeile fürs Protokoll. Nur Namen aus der Vorlage und Rechtenamen, keine Benutzerdaten."""
    text = DESCRIPTIONS.get(command, command)
    detail = fields.get('channel_name') or fields.get('name') or fields.get('virtualserver_name') or fields.get('permsid')
    return f'{text}: {detail}' if detail else text


def format_duration(seconds):
    seconds = max(0, int(round(seconds)))
    if seconds < 90:
        return f'{seconds} Sekunden'
    return f'{round(seconds / 60)} Minuten'


def remaining_seconds(done, total, writing_elapsed, verify_seconds):
    """Restzeit: bisheriges Tempo für die offenen Änderungen plus die Abschlussprüfung."""
    if done < 1 or total < 1:
        return None
    return writing_elapsed / done * max(0, total - done) + verify_seconds


class ProgressQuery:
    """Meldet jede Änderung, die tatsächlich an den Server geht. Lesen bleibt unverändert."""

    def __init__(self, q, report):
        mutate, upload = q.mutate, getattr(q, 'upload_icon', None)

        def counted(command, **fields):
            result = mutate(command, **fields)
            report(command, fields, True)
            return result
        q.mutate = counted
        if upload:
            def uploading(data):
                upload(data)
                report('ftinitupload', {}, False)   # zählt nicht als eigene Änderung
            q.upload_icon = uploading
