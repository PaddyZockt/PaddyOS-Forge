"""Feste Rechteprofile fuer Team-Gruppen, bewusst unterhalb der Owner-Werte (75).

Nicht enthalten: Rechte vergeben, Gruppen bearbeiten, Servereinstellungen. Solche Rechte
wuerden eine Gruppe zur geschuetzten Owner-Gruppe machen.
"""


def _moderation(level):
    return {
        'i_client_move_power':level,'i_client_needed_move_power':level,
        'i_client_kick_from_channel_power':level,'i_client_needed_kick_from_channel_power':level,
        'i_client_needed_kick_from_server_power':level,'i_client_needed_ban_power':level,
        'i_client_poke_power':level,'b_client_info_view':1,
    }


PROFILES = {
    'moderator': _moderation(30),
    'admin': dict(_moderation(50), **{
        'i_client_kick_from_server_power':50,'i_client_ban_power':50,'i_client_ban_max_bantime':604800,
        'b_client_ban_create':1,'b_client_ban_list':1,'b_client_ban_delete_own':1,
        'b_channel_create_child':1,'b_channel_create_permanent':1,'b_channel_create_semi_permanent':1,
        'b_channel_modify_name':1,'b_channel_modify_topic':1,'b_channel_modify_description':1,
        'i_channel_modify_power':50,'b_channel_delete_permanent':1,'b_channel_delete_semi_permanent':1,
        'i_channel_delete_power':50,
    }),
}


def profile_allows(fields):
    """True nur fuer exakt die in einem Profil hinterlegten Rechte und Werte."""
    if set(fields)!={'sgid','permsid','permvalue','permnegated','permskip'}:return False
    if fields['permnegated']!=0 or fields['permskip']!=0 or type(fields['permvalue']) is not int:return False
    if not str(fields['sgid']).isdigit() or int(fields['sgid'])<1:return False
    return any(profile.get(fields['permsid'])==fields['permvalue'] for profile in PROFILES.values())
