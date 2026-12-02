import csv, json, time, sys
from itertools import combinations
from math import dist
from collections import Counter
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from tools.review_coaching_matches import fixture
from backend import native_match_state

def run(row):
    name, seed, leg = row['map'], int(row['seed']), int(row['leg'])
    tick0 = time.process_time()
    w = fixture(name, seed, leg)
    owner = native_match_state.open_game(w)
    last = {}
    count = Counter()
    closest = []
    example = {}
    while True:
        frames = json.loads(owner.review_ticks(384))
        if not frames:
            break
        for f in frames:
            if 'actors' not in f:
                continue
            live = f['actors']
            for a in live:
                key = (f['round'], a[0])
                v = last.get(key, [])
                goal = a[15]
                if len(v)==2 and goal and v[0][0] and v[1][0]:
                    count['triples'] += 1
                    if dist(goal,v[0][0])<1 and dist(goal,v[1][0])>10:
                        count['goalABA'] += 1
                        if 'aba' not in example:
                            example['aba']=[f['round'],f['tick'],a[0],v[0][0],v[1][0],goal,a[5]]
                action,requested=f.get('actions',{}).get(a[0],[None,None])
                if v and action=='move' and requested and dist(a[2:5],requested)>6:
                    count['sampledMoveFar']+=1
                    if dist(v[-1][1],a[2:5])<0.25:
                        count['moveLowProgress']+=1
                last[key]=(v+[(goal,a[2:5])])[-2:]
            ts=[a for a in live if a[1]=='T']
            if f['phase']=='planted' and len(ts)>=2:
                ds=[dist(a[2:5],b[2:5]) for a,b in combinations(ts,2)]
                count['postFrames']+=1
                closest.append(min(ds))
                if max(ds)<10:
                    count['postAllNear']+=1
                    if 'post' not in example:
                        example['post']=[f['round'],f['tick'],[[a[0],a[2:5],a[5]] for a in ts]]
    x=json.loads(owner.snapshot())
    assert x['phase']=='finished'
    calls=[dict(round=d['round'],team=d['team'], actions=[i.get('order',i['action']) for i in d['chosen']], secondsLeft=d['secondsLeft'],afterLoss=x['history'][d['round']-2]['winnerTeamId']!=d['team'],nextWon=x['history'][d['round']-1]['winnerTeamId']==d['team']) for d in x['breakDecisions']]
    out=dict(map=name,seed=seed,leg=leg,rosters=w['rosterIds'],first=w['firstAttackTeamId'],rules=w['rules'],policy=w['agentPolicy'],rounds=len(x['history']),ticks=x['tick'],score=x['score'],calls=calls,budget=[x['remaining'],x['rivalRemaining']],counts=count,examples=example,cpu=round(time.process_time()-tick0,3))
    Path(f'/tmp/r58-measure/{name}-{seed}-{leg}.json').write_text(json.dumps(out,ensure_ascii=False))
    return (name,seed,leg,out['cpu'])

if __name__=='__main__':
    rows=list(csv.DictReader(open('docs/r56-review/matches.csv')))
    with ProcessPoolExecutor(max_workers=3) as pool:
        for record in pool.map(run,rows):
            print(record,flush=True)
