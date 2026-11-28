from datetime import datetime
from ui_base import valid_rows, cleaned, GROUPS

def fetch_live(host, port, sid, username, password, progress, connection=None):
    # Existing query implementation is reused; its ANSI-contaminated pseudo-rows
    # are filtered by the analyzer. All commands below are read-only.
    from query import Query
    q = None
    def query(command, **kwargs):
        try:
            return {'ok': True, 'data': q.run(command, **kwargs)}
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}
    try:
        progress('Verbinde ...')
        q = connection or Query(host, port, username, password)
        q.run('use', sid=sid)
        report = {'generated_at': datetime.now().astimezone().isoformat(),
                  'virtual_server_id': sid, 'read_only': True}
        progress('Serverinformationen ...')
        report['serverinfo'] = query('serverinfo')
        progress('Gruppen ...')
        report['groups'] = query('servergrouplist')
        progress('Channels ...')
        report['channels'] = query('channellist')
        report['permission_catalog'] = query('permissionlist')
        report['group_permissions'] = {}
        groups = valid_rows(report['groups'], 'sgid')
        targets = [r for r in groups if cleaned(r.get('name', '')) in GROUPS + ['Server Admin']]
        for i, r in enumerate(targets, 1):
            progress(f'Gruppenrechte {i}/{len(targets)} ...')
            name = cleaned(r.get('name'))
            # Keep both name and SGID to avoid duplicate-name ambiguity.
            report['group_permissions'][cleaned(r['sgid'])] = {
                'name': name, 'permissions': query('servergrouppermlist', sgid=cleaned(r['sgid']))}
        report['channel_details'] = {}
        channels = valid_rows(report['channels'], 'cid')
        for i, r in enumerate(channels, 1):
            cid = cleaned(r['cid'])
            progress(f'Channeldetails {i}/{len(channels)} ...')
            report['channel_details'][cid] = {
                'name': cleaned(r.get('channel_name', '')),
                'info': query('channelinfo', cid=cid),
                'permissions': query('channelpermlist', cid=cid)}
        return report
    finally:
        if q is not None and connection is None:
            q.close()


