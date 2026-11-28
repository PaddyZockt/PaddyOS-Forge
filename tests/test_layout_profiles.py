"""Spacer-Aufbau, Umbenennen, Reihenfolge, Teamprofile und Laufzeit."""
import copy
import tempfile
import unittest
from pathlib import Path
from full_setup import TemplateSetupWorkflow, order_operations
from profiles import PROFILES
from rights import JOIN
from rights_transport import validate_write
from services import Target, Audit
from template_model import paddy, validate, example
from templates import RENAMES, SPACERS
from test_full_setup import FullFake


class OldLayoutServer(FullFake):
    """Stand nach dem ersten Lauf: Eltern-Channels mit Unterchannels, Gateway oben."""
    def __init__(self):
        super().__init__(blank=True)
        old = [('1', '0', '» Gateway «'), ('2', '0', '[cspacer]📡 PADDYZOCKT.FUN NETWORK'),
               ('3', '0', '🛰️ UPLINK'), ('5', '3', '» AFK Node «'), ('6', '0', '🎮 GAMING SECTOR'),
               ('7', '6', '▸ Public Server'), ('8', '6', '▸ Private Lobby'), ('9', '0', 'Eigener Channel')]
        self.channels = [dict(cid=c, pid=p, channel_name=n, total_clients='0') for c, p, n in old]
        self.info = {c: dict(cid=c, pid=p, channel_name=n, channel_unique_identifier='old-' + c, channel_description='',
                             channel_flag_default='1' if c == '1' else '0', seconds_empty='0', channel_needed_talk_power='0',
                             channel_maxclients='0' if c in ('2', '3', '6') else '-1',
                             channel_flag_maxclients_unlimited='0' if c in ('2', '3', '6') else '1')
                     for c, p, n in old}
        self.cp = {c: {} for c, _, _ in old}
        self.online[0]['cid'] = '1'
        self.online[1]['cid'] = '1'

    def mutate(self, cmd, **fields):
        result = super().mutate(cmd, **fields)
        if cmd == 'channeledit' and 'channel_name' in fields:
            self.info[str(fields['cid'])]['channel_name'] = fields['channel_name']
        return result


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.q = OldLayoutServer()
        self.template = paddy()

    def workflow(self):
        return TemplateSetupWorkflow(self.q, Target('test', 10022, 1), Audit(self.root / 'audit'), self.template, ['6'])

    def apply(self, name='backup.json'):
        workflow = self.workflow()
        plan = workflow.preview()
        self.assertFalse(plan['blockers'])
        return workflow.apply(plan, self.root / name, 'SETUP test:10022/1', False, True)

    def top_level(self):
        return [c['channel_name'] for c in self.q.channels if c['pid'] == '0']

    def test_old_layout_is_converted_without_deleting_channels(self):
        self.assertTrue(self.apply()['configured_values_verified'])
        names = [c['name'] for c in self.template['channels']]
        self.assertEqual(self.top_level()[:len(names)], names)
        self.assertEqual(self.top_level()[len(names):], ['Eigener Channel'])
        by_name = {c['channel_name']: c['cid'] for c in self.q.channels}
        # Dieselben Channels, nur umbenannt: IDs und damit Rechte bleiben erhalten.
        self.assertEqual(by_name['[cspacer1]🎮 GAMING SECTOR'], '6')
        self.assertEqual(by_name['[*spacer1]_'], '3')
        self.assertEqual(by_name['▸ Private Lobby'], '8')
        self.assertFalse(set(RENAMES.values()) & set(by_name))
        self.assertFalse(any(cmd == 'channeldelete' for cmd, _ in self.q.writes))

    def test_spacers_are_closed_but_get_no_per_user_permissions(self):
        self.apply()
        for channel in self.q.channels:
            if channel['channel_name'] in SPACERS:
                self.assertEqual(self.q.info[channel['cid']]['channel_maxclients'], '0')
        new = next(c['cid'] for c in self.q.channels if c['channel_name'] == '[*spacer2]_')
        self.assertFalse(any(str(f.get('cid')) == new and 'cldbid' in f for _, f in self.q.writes))

    def test_second_run_changes_nothing(self):
        self.apply()
        self.assertEqual(self.apply('second.json')['applied'], 0)

    def test_preview_lists_renames_and_order_without_writing(self):
        plan = self.workflow().preview()
        self.assertTrue(plan['order_operations'])
        self.assertTrue(any('channel_name' in e['fields'] for e in plan['channel_edits']))
        self.assertFalse(self.q.writes)

    def test_team_profiles_are_applied_below_owner_only(self):
        self.apply()
        groups = {g['name']: g['sgid'] for g in self.q.groups}
        for name, profile in self.template['group_profiles'].items():
            for permission, value in PROFILES[profile].items():
                self.assertEqual(self.q.gp[groups[name]][permission]['value'], value, (name, permission))
        for gid in ('6', '8'):
            self.assertNotIn('i_client_ban_power', self.q.gp[gid])
        for profile in PROFILES.values():
            self.assertFalse({'i_permission_modify_power', 'i_group_modify_power'} & set(profile))
            self.assertTrue(all(v < 75 for k, v in profile.items() if k.endswith('_power') and k != 'i_client_ban_max_bantime'))

    def test_renamed_owner_group_keeps_access(self):
        self.q.groups[0]['name'] = '👑 Owner'
        self.apply()
        lobby = next(c['cid'] for c in self.q.channels if c['channel_name'] == '▸ Private Lobby')
        self.assertNotEqual(self.q.ccp.get((lobby, '100'), {}).get(JOIN, {}).get('value', 1), 0)

    def test_rights_phase_is_not_read_twice(self):
        self.apply()
        # Je ein Rechtekatalog: Vorschau, Vorschau in apply, nach dem Backup, Rechtepruefung,
        # Schutzrechte und Abschlusspruefung. Vorher kamen zwei weitere komplette Durchlaeufe dazu.
        self.assertEqual(sum(cmd == 'permissionlist' for cmd, _ in self.q.calls), 6)

    def test_owner_group_is_renamed_without_touching_its_rights(self):
        before = copy.deepcopy(self.q.gp['6'])
        plan = self.workflow().preview()
        self.assertEqual(plan['owner_rename'], dict(sgid='6', old='Server Admin', new='👑 Owner'))
        self.apply()
        self.assertEqual(self.q.groups[0]['name'], '👑 Owner')
        for permission, value in before.items():
            self.assertEqual(self.q.gp['6'][permission], value)
        self.assertEqual(self.q.members['6'], ['100'])
        self.assertIsNone(self.workflow().preview()['owner_rename'])

    def test_owner_rename_blocks_when_name_is_taken(self):
        self.q.groups.append(dict(sgid='30', name='👑 Owner', type='1'))
        self.q.gp['30'] = {}
        self.q.members['30'] = []
        self.assertTrue(self.workflow().preview()['blockers'])

    def test_template_rules(self):
        for broken in (dict(spacer=True, name='ohne Praefix'), dict(spacer=True, name='[cspacer]x', default=True),
                       dict(rename_from='Lounge')):
            t = example()
            t['channels'][0].update(broken)
            with self.assertRaises(ValueError):
                validate(t)
        t = example()
        t['group_profiles'] = {'Moderator': 'root'}
        with self.assertRaises(ValueError):
            validate(t)

    def test_profile_transport_is_narrow(self):
        good = dict(sgid='9', permsid='i_client_ban_power', permvalue=50, permnegated=0, permskip=0)
        validate_write('servergroupaddperm', good)
        for change in (dict(permvalue=75), dict(permskip=1), dict(permsid='b_virtualserver_modify_name', permvalue=1)):
            with self.assertRaises(ValueError):
                validate_write('servergroupaddperm', dict(good, **change))
        with self.assertRaises(ValueError):
            validate_write('channeledit', dict(cid='1', channel_order=-1))

    def test_order_only_moves_what_is_wrong(self):
        template = dict(ordered=True, channels=[dict(id=i, parent=None) for i in 'abc'])
        rows = [dict(cid='1', pid='0', channel_order='0'), dict(cid='3', pid='0', channel_order='1'),
                dict(cid='2', pid='0', channel_order='3')]
        self.assertEqual(order_operations(rows, template, dict(a='1', b='2', c='3')), [dict(channel='b', after='a')])
        self.assertEqual(order_operations(rows, dict(template, ordered=False), dict(a='1', b='2', c='3')), [])


if __name__ == '__main__':
    unittest.main()
