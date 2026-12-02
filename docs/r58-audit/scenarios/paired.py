from backend import native_match_state, match
from copy import deepcopy
from math import dist
import json
from pathlib import Path
out=[]
for side in ('T','CT'):
    for seed in range(1,9):
        base=match.initial(seed,map_id='de_dust2')
        who=base['coachTeamId']
        if side=='CT': base=match.initial(seed,map_id='de_dust2',first_attack=next(t for t in base['domain']['teams'] if t!=who))
        ids={a['id'] for a in base['agents'] if a['teamId']==who}
        match.command(base,'timeout')
        for call in ('Капитану','Ускориться'):
            w=deepcopy(base)
            match.command(w,'call',call)
            match.command(w,'resume')
            owner=native_match_state.open_game(w)
            owner.advance(45)
            opened=json.loads(owner.snapshot())
            trajectory=[]
            while True:
                batch=json.loads(owner.review_ticks(160))
                trajectory.extend(f for f in batch if f['round']==1 and 'actors' in f)
                if not batch or any(f['round']!=1 or f['phase']=='result' for f in batch): break
            end=json.loads(owner.snapshot())
            ev=next((e for log in [*end['archive'],end['events']] for e in log if e['round']==1 and e['kind']=='contact' and e.get('player') in ids),None)
            separation=None
            if ev:
                frame=min(trajectory,key=lambda f:abs(f['tick']-ev['tick']))
                squad={a[0]:a[2:5] for a in frame['actors'] if a[0] in ids}
                if ev['player'] in squad and len(squad)>1: separation=min(dist(squad[ev['player']],p) for k,p in squad.items() if k!=ev['player'])
            early=[f for f in trajectory if f['tick']<=100]
            pos=next(({a[0]:a[2:5] for a in f['actors'] if a[0] in ids} for f in reversed(early)),{})
            out.append(dict(side=side,seed=seed,call=call,opening=opened['plans'][side]['style'],site=opened['plans'][side]['site'],consumed=opened['call'],tick100=pos,contact=ev and ev['tick'],mateDistance=separation))
Path('/tmp/r58-measure/paired.json').write_text(json.dumps(out,ensure_ascii=False))
