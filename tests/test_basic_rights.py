"""Wer eine Rolle bekommt, verlaesst bei TeamSpeak die Gast-Gruppe und darf nicht weniger koennen."""
import unittest
import test_layout_profiles as layout
from basic_rights import is_basic
from profiles import PROFILES
from rights_transport import validate_write

GUEST = {
    'b_channel_join_permanent': 1,
    'b_channel_join_semi_permanent': 1,
    'b_client_channel_textmessage_send': 1,
    'i_client_max_channel_subscriptions': -1,
    'i_client_poke_power': 5,
}
NEVER = {'i_icon_id': 100, 'b_channel_create_temporary': 1, 'i_group_member_add_power': 5,
         'b_virtualserver_modify_name': 1, 'b_client_ban_create': 1}


def right(value, skip=0):
    return dict(value=value, skip=skip, negated=0)


class BasicRightsTests(unittest.TestCase):
    workflow = layout.LayoutTests.workflow
    apply = layout.LayoutTests.apply

    def setUp(self):
        layout.LayoutTests.setUp(self)
        names = {r['permname'] for r in self.q.catalog}
        extra = sorted((set(GUEST) | set(NEVER) | {'b_client_skip_channelgroup_permissions'}) - names)
        start = len(self.q.catalog) + 1
        self.q.catalog += [dict(permid=str(start + i), permname=n) for i, n in enumerate(extra)]
        self.q.gp['8'].update({name: right(value) for name, value in {**GUEST, **NEVER}.items()})
        self.q.gp['8']['b_client_skip_channelgroup_permissions'] = right(1, skip=1)

    def group(self, name):
        return self.q.gp[next(g['sgid'] for g in self.q.groups if g['name'] == name)]

    def test_every_template_role_can_do_what_a_guest_can(self):
        self.apply()
        for name in self.template['groups']:
            permissions = self.group(name)
            for permission in ('b_channel_join_permanent', 'b_channel_join_semi_permanent',
                               'b_client_channel_textmessage_send', 'i_client_max_channel_subscriptions'):
                self.assertEqual(permissions[permission]['value'], GUEST[permission], (name, permission))

    def test_management_rights_icons_and_skip_flags_are_not_copied(self):
        self.apply()
        permissions = self.group('Community Member')
        for name in ('b_virtualserver_modify_name', 'b_client_ban_create', 'i_group_member_add_power',
                     'b_client_skip_channelgroup_permissions'):
            self.assertNotIn(name, permissions)
        self.assertEqual(permissions['b_channel_create_temporary']['value'], 0)
        self.assertNotEqual(permissions['i_icon_id']['value'], 100)

    def test_profile_wins_and_own_settings_stay(self):
        self.q.groups.append(dict(sgid='30', name='Community Member', type='1', n_member_addp='100'))
        self.q.gp['30'] = {'b_client_channel_textmessage_send': right(0)}
        self.q.members['30'] = []
        self.apply()
        self.assertEqual(self.q.gp['30']['b_client_channel_textmessage_send']['value'], 0)
        self.assertEqual(self.group('Moderator')['i_client_poke_power']['value'], PROFILES['moderator']['i_client_poke_power'])

    def test_owner_and_guest_stay_untouched_and_second_run_is_empty(self):
        before = {gid: dict(self.q.gp[gid]) for gid in ('6', '8')}
        self.apply()
        for gid, permissions in before.items():
            for name, value in permissions.items():
                if name != 'b_channel_create_temporary' and name != 'i_icon_id':
                    self.assertEqual(self.q.gp[gid][name], value, (gid, name))
        self.assertEqual(self.apply('second.json')['applied'], 0)

    def test_groups_are_verified_once_each_not_after_every_right(self):
        self.apply()
        writes = [f for c, f in self.q.writes if c == 'servergroupaddperm']
        reads = sum(c == 'servergrouppermlist' for c, _ in self.q.calls)
        self.assertGreater(len(writes), 30)
        # Fuenf Lesedurchlaeufe ueber alle Gruppen plus eine Pruefung je geaenderter Gruppe.
        self.assertLessEqual(reads, 5 * len(self.q.groups) + len({f['sgid'] for f in writes}))

    def test_transport_accepts_only_the_rights_read_from_the_guest_group(self):
        fields = dict(sgid='9', permsid='b_channel_join_permanent', permvalue=1, permnegated=0, permskip=0)
        with self.assertRaises(ValueError):
            validate_write('servergroupaddperm', fields)
        allowed = {('b_channel_join_permanent', 1)}
        validate_write('servergroupaddperm', fields, allowed)
        for change in (dict(permvalue=2), dict(permskip=1), dict(permnegated=1)):
            with self.assertRaises(ValueError):
                validate_write('servergroupaddperm', dict(fields, **change), allowed)
        # Selbst mit Freigabeliste nie Verwaltungsrechte.
        bad = dict(fields, permsid='b_virtualserver_modify_name')
        with self.assertRaises(ValueError):
            validate_write('servergroupaddperm', bad, {('b_virtualserver_modify_name', 1)})

    def test_filter(self):
        self.assertTrue(is_basic('b_channel_join_permanent'))
        self.assertTrue(is_basic('b_virtualserver_info_view'))
        for name in ('i_group_modify_power', 'i_permission_modify_power', 'b_virtualserver_modify_name',
                     'b_serverinstance_modify_settings', 'i_icon_id', 'b_channel_create_temporary',
                     'b_channel_delete_permanent', 'b_client_ban_create', 'i_client_kick_from_server_power'):
            self.assertFalse(is_basic(name), name)


if __name__ == '__main__':
    unittest.main()
