import json,math
from copy import deepcopy
from backend import match, native_match_state,cs2_maps,tactics
s=cs2_maps.get('de_dust2')
base=match.initial(17,map_id=s.name)
match.advance(base,45)
out=[]
for kind in ('move','exit'):
 for weapon in ('Glock','AWP','Negev'):
    w=deepcopy(base)
    a=w['agents'][0]
    a.update(weapon=weapon,stepIndex=0,stepReady=0)
    orig=[a[k] for k in ('x','y','z')]
    target=s.site_points['A']
    w['plans']['T'].update(board=dict(id='speed-probe',revision=1,map=s.name,slots=[[tactics.step(kind,target)],[],[],[],[]]))
    owner=native_match_state.open_game(w)
    intent=json.loads(owner.board_step(a['id'],json.dumps(w['bomb']),[]))
    b=json.loads(owner.snapshot())['agents'][0]
    out.append(dict(kind=kind,weapon=weapon,intent=intent[0],distance=math.dist(orig,[b[k] for k in ('x','y','z')])))
print(json.dumps(out))
