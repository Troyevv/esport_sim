import csv,json,math,itertools
from collections import defaultdict, Counter
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from tools.review_coaching_matches import fixture
from backend import native_match_state,cs2_maps
def run(row):
    name,seed,leg=row['map'],int(row['seed']),int(row['leg'])
    s=cs2_maps.get(name)
    owner=native_match_state.open_game(fixture(name,seed,leg))
    frames=defaultdict(list)
    while True:
        batch=json.loads(owner.review_ticks(512))
        if not batch: break
        for f in batch:
            if f['phase']=='planted' and 'actors' in f:
                frames[f['round']].append((f['tick'],[(r[0],r[1],r[2:5],r[5],r[10]) for r in f['actors']]))
    w=json.loads(owner.snapshot())
    totals=Counter()
    examples=[]
    for events in [*w['archive'],w['events']]:
        plant=next((e for e in events if e['kind']=='plant'),None)
        if not plant: continue
        rnd=plant['round']
        fs=frames.get(rnd,[])
        if not fs: continue
        planter=next((r for r in fs[0][1] if r[0]==plant['player']),None)
        if planter is None: continue
        center=planter[2]
        site=s.site_at(center)
        if site is None: continue
        totals['plantsMeasured']+=1
        gates=[p[-1] for l in (0,1) if (p:=[p for p in s.ingress(site,l) if math.dist(p,center)>12])]
        distinct=[]
        for g in gates:
            if all(math.dist(g,k)>5 for k in distinct): distinct.append(g)
        paths=defaultdict(list)
        arrivals={}
        sweep=set()
        for tick,agents in fs:
            ts=[r for r in agents if r[1]=='T']
            if len(ts)>=2 and tick%25==0 and tick>=plant['tick']+15 and len(distinct)==2:
                totals['guardSample']+=1
                watchers=[]
                for goal in distinct:
                    ids=set()
                    for pid,side,pos,status,heading in ts:
                        bearing=math.atan2(goal[1]-pos[1],goal[0]-pos[0])
                        if math.cos(bearing-heading)>=0.5 and s.hit(pos,goal,1,64,64) is None:
                            ids.add(pid)
                    watchers.append(ids)
                totals['twoGatesTwoWatchers']+=int(any(a!=b for a in watchers[0] for b in watchers[1]))
                totals['sharedGateOpportunity']+=int(any(len(ids)>=2 for ids in watchers))
            for pid,side,pos,status,h in agents:
                if side!='CT' or pid in arrivals: continue
                ds=math.dist(center,pos)
                if ds>28: sweep.add(pid)
                if pid in sweep:
                    area=s._locate(pos)
                    if area is not None and (not paths[pid] or paths[pid][-1]!=area):
                        paths[pid].append(area)
                    if ds<=23:
                        arrivals[pid]={'pos':pos,'tick':tick,'nav':paths[pid][-8:],'status':status}
        if len(arrivals)>=2:
            totals['multiArrival']+=1
            pairs=list(itertools.combinations(arrivals.values(),2))
            separated=any(math.dist(a['pos'],b['pos'])>=20 and not(set(a['nav'][-3:]) & set(b['nav'][-3:])) for a,b in pairs)
            totals['observedSeparated']+=int(separated)
            if not any(x['separated']==separated for x in examples):
                examples.append(dict(round=rnd,site=site,plantTick=plant['tick'],separated=separated,arrivals=arrivals))
    base=json.loads(Path(f"/tmp/r58-measure/{name}-{seed}-{leg}.json").read_text())
    assert w['score']==base['score'] and w['tick']==base['ticks'] and [d['round'] for d in w['breakDecisions']]==[c['round'] for c in base['calls']]
    Path(f'/tmp/r58-measure/sectors-{name}-{seed}-{leg}.json').write_text(json.dumps(dict(map=name,seed=seed,leg=leg,counts=totals,examples=examples),ensure_ascii=False))
if __name__=='__main__':
    with ProcessPoolExecutor(max_workers=3) as pool:
        list(pool.map(run,list(csv.DictReader(open('docs/r56-review/matches.csv')))))
