import json, math
from backend import cs2_maps,match,native_match_state
from tests.test_group_tasks import put
from pathlib import Path
from tools.trace_match_orders import xyz
def trial(name, start, seed=17, age=0, clock=750, c4=True):
    s=cs2_maps.get(name)
    w=match.initial(seed,map_id=name)
    match.advance(w,45)
    w.update(tick=200,deadline=200+clock,messages=[],kills=[])
    w['plans']['T']['review']=0
    squad=w['agents']
    survivor,speaker,enemy=squad[0],squad[1],squad[5]
    for a in squad:
        if a not in (survivor,speaker,enemy):
            a['hp']=0
            w['kills'].append(dict(target=a['id'],assists=[],trade=None,weapon='USP',opening=False,head=False,tick=100,player='T1' if a['team']=='CT' else 'CT1',enemy=True))
    put(survivor,s.centers[start],start)
    b=min(s.plants['B'],key=lambda i:math.dist(s.centers[i],s.site_points['B']))
    p=s.centers[b]
    put(speaker,p,b)
    put(enemy,[p[0]+0.6,p[1],p[2]],b)
    speaker.update(hp=1,heading=0)
    enemy.update(heading=math.pi,weapon='Nova',rng=52,ammo=5)
    w['bomb']['carrier']=(survivor if c4 else speaker)['id']
    owner=native_match_state.open_game(w)
    owner.observe()
    before=json.loads(owner.snapshot())
    packets=[m for m in before['messages'] if m.get('sender')==speaker['id'] and m.get('sight',{}).get('id')==enemy['id']]
    assert packets, (name,b)
    owner.resolve_actions(json.dumps([dict(actor=enemy['id'],kind='shoot',target={k:speaker[k] for k in ('id','x','y','z')})]))
    now=json.loads(owner.snapshot())
    assert now['agents'][1]['hp']==0
    due=packets[0]['due']
    # Deliver the real packet. Vary only the starting age in the stale-control branch.
    if age:
        now['tick']+=age
        owner=native_match_state.open_game(now)
    owner.advance(max(0,due-now['tick']))
    heard=json.loads(owner.snapshot())
    if age:
        owner.deliver_radio()
        heard=json.loads(owner.snapshot())
    a=heard['agents'][0]
    observed=a['knowledge'].get(enemy['id'])
    outcome=dict(map=name,seed=seed,area=start,priorPlan=w['plans']['T']['site'],initialSite=heard['plans']['T']['site'],age=age,c4=c4,ticksAvailable=clock,observed=packets[0]['sight']['tick'],kill=now['kills'][-1]['tick'],due=due,heard=observed,reachable=any(s.nav.route(start,i) is not None for i in s.plants['A']),startPos=xyz(survivor))
    trace=[]
    old=xyz(a)
    walked=0
    positions=[]
    while heard['phase']=='live':
        owner.advance(3)
        heard=json.loads(owner.snapshot())
        a=heard['agents'][0]
        pos=xyz(a)
        walked+=math.dist(pos,old)
        old=pos
        positions.append(a['navArea'])
        trace.append([heard['tick'],heard['phase'],heard['plans']['T']['site'],a['navArea'],list(pos),a['status']])
    outcome.update(phase=heard['phase'],elapsed=heard['tick']-200,site=heard['bomb']['site'],pathLength=round(walked,2),uniqueAreas=len(set(positions)),trace=trace,events=[(e['tick'],e['kind'],e.get('text','')) for e in heard['events'] if e['kind'] in ('plant','rotate','round_end','kill','captain')])
    return outcome
if __name__=='__main__':
    for name in cs2_maps.NAMES:
        s=cs2_maps.get(name)
        starts=sorted(s.places['Apartments' if name=='de_inferno' else s.profile['A'][0][0]])
        cases=[(start,0,750,True) for start in (starts if name=='de_inferno' else starts[:1])]
        if name=='de_inferno': cases.extend([(starts[1],85,750,True),(starts[1],0,90,True),(starts[1],0,750,False)])
        for area,age,clock,c4,seed in [(*c,17) for c in cases] + ([(*c,2) for c in cases[:3]] if name=='de_inferno' else []):
            try:
                x=trial(name,area,seed=seed,age=age,clock=clock,c4=c4)
            except Exception as e:
                print(name,area,repr(e),flush=True)
                continue
            Path(f'/tmp/r58-measure/clutch-{seed}-{name}-{area}-{age}-{clock}-{int(c4)}.json').write_text(json.dumps(x,ensure_ascii=False))
            print({k:x[k] for k in ('map','area','priorPlan','initialSite','age','c4','phase','elapsed','site','pathLength','uniqueAreas')},'heard=',bool(x['heard']),flush=True)
