from backend import match,native_match_state,round_sim
from copy import deepcopy
from math import dist
import json
out=[]
for side in ('T','CT'):
    w=match.initial(17,map_id='de_dust2')
    team=w['coachTeamId']
    if side=='CT':w=match.initial(17,map_id='de_dust2',first_attack=next(t for t in w['domain']['teams'] if t!=team))
    rid=next(r for r in w['rosterIds'] if w['domain']['rosters'][r]['team']==team)
    rows=[a for a in w['agents'] if a['teamId']==team]
    for a in rows:
        p=w['domain']['players'][a['playerId']]
        for k in ('skills','roleMastery'):
            p[k]=dict.fromkeys(p[k] if k=='skills' else ('rifler','entry','lurker','support','igl','awper'),65)
    for swap in (False,True):
        g=deepcopy(w)
        if swap:
            members=g['domain']['rosters'][rid]['members']
            members[1]['role'],members[2]['role']=members[2]['role'],members[1]['role']
            match.bind_rosters(g,g['domain'],g['rosterIds'],team)
        owner=native_match_state.open_game(g)
        owner.advance(100)
        e=json.loads(owner.snapshot())
        fast,_=round_sim.lineup(g['domain'],rid,g['mapId'],0)
        out.append(dict(side=side,swap=swap,positions=[[a['id'],a['playingRole'],a['x'],a['y'],a['z'],a['status']] for a in e['agents'] if a['teamId']==team],firstContactWeights=[(p['player'],p['openingWeight']) for p in fast],site=e['plans'][side]['site']))
print(json.dumps(out,ensure_ascii=False))
