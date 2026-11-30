"""A narrow write allowlist for configuration/ACL operations, not arbitrary Query."""

def validate_write(command,fields,base_allowed=()):
    if command not in {'channeladdperm','channelclientaddperm','clientaddperm','serveredit','clientedit','channeledit','clientmove','servergroupaddperm','channeldelete','servergroupdel','channelmove','servergrouprename','ftinitupload'}:return
    if command in ('channeladdperm','channelclientaddperm','clientaddperm'):
        target={'channeladdperm':{'cid'},'channelclientaddperm':{'cid','cldbid'},'clientaddperm':{'cldbid'}}[command]
        keys=target|{'permsid','permvalue'}|({'permskip'} if command=='clientaddperm' else set())
        if set(fields)!=keys:raise ValueError('Nicht erlaubte Rechteparameter.')
        allowed={'channeladdperm':{'i_channel_join_power':{0},'i_channel_needed_join_power':range(0,2147483648),'i_channel_needed_talk_power':range(0,2147483648)},
                 'channelclientaddperm':{'i_channel_join_power':range(0,2147483648),'i_client_talk_power':{0},'b_client_set_flag_talker':{0}},
                 'clientaddperm':{'b_channel_create_temporary':{0},'i_group_member_add_power':{0,10,20,30,40,50},'i_group_member_remove_power':{0}}}[command]
        if fields['permsid'] not in allowed or type(fields['permvalue']) is not int or fields['permvalue'] not in allowed[fields['permsid']]:
            raise ValueError('Nicht erlaubtes Recht oder Rechtewert.')
        if command=='clientaddperm' and fields['permskip']!=1:raise ValueError('Skip muss explizit gesetzt sein.')
        for key in target:
            if not str(fields[key]).isdigit() or int(fields[key])<1:raise ValueError('Ungültige Rechteziel-ID.')
    elif command=='servergroupaddperm':
        from management import GROUP_PERMISSIONS
        from profiles import profile_allows
        if profile_allows(fields):return
        from basic_rights import is_basic
        if (set(fields)=={'sgid','permsid','permvalue','permnegated','permskip'} and type(fields['permvalue']) is int
                and (fields['permsid'],fields['permvalue']) in base_allowed and is_basic(fields['permsid'])
                and fields['permskip']==0 and fields['permnegated']==0 and str(fields['sgid']).isdigit() and int(fields['sgid'])>0):
            return
        if fields.get('permsid')=='i_icon_id':
            from icons import ICONS,permission_value
            if set(fields)!={'sgid','permsid','permvalue','permnegated','permskip'} or fields['permvalue'] not in {permission_value(n) for n in ICONS} or fields['permnegated']!=0 or fields['permskip']!=0 or not str(fields['sgid']).isdigit() or int(fields['sgid'])<1:
                raise ValueError('Only bundled group icons may be assigned.')
            return
        allowed=GROUP_PERMISSIONS|{'i_group_needed_member_add_power','i_group_needed_member_remove_power','i_group_needed_modify_power'}
        if set(fields)!={'sgid','permsid','permvalue','permnegated','permskip'} or fields['permsid'] not in allowed or type(fields['permvalue']) is not int or not 0<=fields['permvalue']<=2147483647 or fields['permnegated']!=0 or fields['permskip'] not in (0,1) or not str(fields['sgid']).isdigit() or int(fields['sgid'])<1:
            raise ValueError('Unsupported group permission parameters.')
        if fields['permskip'] and not (fields['permsid']=='b_channel_create_temporary' and fields['permvalue']==0):raise ValueError('Skip is only supported for temporary-channel denial.')
        if fields['permsid'].startswith('b_') and fields['permvalue'] not in (0,1):raise ValueError('Boolean permission must be 0 or 1.')
        if fields['permsid'] in ('i_group_needed_member_add_power','i_group_needed_member_remove_power','i_group_needed_modify_power') and fields['permvalue']>100:raise ValueError('Unsupported delegation threshold.')
    elif command=='ftinitupload':
        from icons import ICONS,png,icon_id
        known={'/icon_'+str(icon_id(n)):len(png(n)) for n in ICONS}
        if set(fields)!={'clientftfid','name','cid','cpw','size','overwrite','resume'} or fields['cid']!=0 or fields['cpw']!='' or fields['overwrite']!=1 or fields['resume']!=0 or fields['name'] not in known or fields['size']!=known[fields['name']]:
            raise ValueError('Only bundled group icons may be uploaded.')
    elif command=='servergrouprename':
        name=fields.get('name')
        if set(fields)!={'sgid','name'} or not str(fields['sgid']).isdigit() or int(fields['sgid'])<1 or not isinstance(name,str) or not 1<=len(name)<=30 or any(ord(c)<32 for c in name):
            raise ValueError('Invalid group rename.')
    elif command=='channelmove':
        if set(fields)!={'cid','cpid'} or not str(fields['cid']).isdigit() or int(fields['cid'])<1 or not str(fields['cpid']).isdigit() or int(fields['cpid'])<0:
            raise ValueError('Invalid channel move.')
    elif command in ('channeldelete','servergroupdel'):
        key='cid' if command=='channeldelete' else 'sgid'
        if set(fields)!={key,'force'} or type(fields['force']) is not int or fields['force']!=0 or not str(fields[key]).isdigit() or int(fields[key])<1:
            raise ValueError('Only explicit non-cascading deletion is supported.')
    elif command=='serveredit':
        if set(fields)!={'virtualserver_name'} or not isinstance(fields['virtualserver_name'],str) or not 1<=len(fields['virtualserver_name'])<=128:
            raise ValueError('Nur Servername erlaubt.')
    elif command=='clientedit':
        if set(fields)!={'clid','client_is_talker'} or fields['client_is_talker']!=0 or not str(fields['clid']).isdigit():
            raise ValueError('Nur Rücksetzen des Online-Sprecherstatus erlaubt.')
    elif command=='channeledit':
        allowed={'cid','channel_name','channel_description','channel_needed_talk_power','channel_maxclients','channel_flag_default','channel_flag_maxclients_unlimited','channel_order'}
        if not set(fields)<=allowed or 'cid' not in fields:raise ValueError('Nicht erlaubte Channeleinstellung.')
        if 'channel_order' in fields and (type(fields['channel_order']) is not int or fields['channel_order']<0):raise ValueError('Nicht erlaubte Channelreihenfolge.')
        for key,values in {'channel_needed_talk_power':{0,2147483647},'channel_maxclients':{0,-1},'channel_flag_default':{1},'channel_flag_maxclients_unlimited':{0,1}}.items():
            if key in fields and (type(fields[key]) is not int or fields[key] not in values):raise ValueError('Nicht erlaubter Channelwert.')
