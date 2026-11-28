"""Check whether a policy fits a single native server-group join-power ladder.
This is a compatibility check, never permission to change the live server.
"""
from template_model import validate

def analyze_native(template):
    t=validate(template)
    private=[c for c in t['channels'] if c['access']=='restricted' and not c.get('category')]
    conflicts=[]
    for i,left in enumerate(private):
        a=set(left['allowed_groups'])
        for right in private[i+1:]:
            b=set(right['allowed_groups'])
            if not (a<=b or b<=a):
                conflicts.append(dict(channels=[left['name'],right['name']],
                    only_left=sorted(a-b),only_right=sorted(b-a)))
    levels=[]
    if not conflicts:
        sets=sorted({frozenset(c['allowed_groups']) for c in private},key=lambda a:(-len(a),sorted(a)))
        for index,allowed in enumerate(sets,1):
            levels.append(dict(needed_join_power=index*10,allowed_groups=sorted(allowed),
                channels=[c['name'] for c in private if set(c['allowed_groups'])==allowed]))
    return dict(mode='native-compatibility-review',compatible_join_ladder=not conflicts,
        conflicts=conflicts,levels=levels,live_ready=False,
        requires_review=['Existing client and channel overrides', 'Owner protection',
                         'Channel groups and bypass permissions', 'AFK and group delegation'],
        notice='This checks the declared access sets only. It does not prove effective permissions or generate live writes.')
