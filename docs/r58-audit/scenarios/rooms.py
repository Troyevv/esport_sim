import json
from copy import deepcopy
from collections import Counter
from backend import match, native_match_state,series,veto,tactics,cs2_maps
def error(fn):
    try: fn()
    except ValueError as ex: return str(ex)
    return 'accepted'
def addr(w,action,target='team',**kw):
    match.command(w,'address',dict(action=action,target=target,subject=0,**kw))
sides={}
for side in ('T','CT'):
    base=match.initial(17)
    coach=base['coachTeamId']
    first=coach if side=='T' else next(t for t in base['domain']['teams'] if t!=coach)
    w=match.initial(17,map_id='de_dust2',first_attack=first)
    members=[a['id'] for a in w['agents'] if a['teamId']==w['coachTeamId']]
    assert next(a['team'] for a in w['agents'] if a['id']==members[0])==side
    rows={}
    for mode in ('base','double'):
        g=deepcopy(w)
        match.command(g,'timeout')
        if mode=='double':
            addr(g,'order',members[1],order='position',site='A')
            addr(g,'order',members[2],order='position',site='A')
        bad=error(lambda:addr(g,'order',members[1],order='position',site='Mid'))
        rows[mode]={'roomSeconds':g['talkSeconds'],'rejectMid':bad,'orders':{a['id']:a.get('coachOrder') for a in g['agents'] if a['id'] in members},'AIlogs':len(g.get('breakDecisions',[]))}
        match.command(g,'resume')
        match.advance(g,45)
        rows[mode]['opening']=g['plans'][side].get('opening',{} )
        rows[mode]['jobs']=g['plans'][side]['orders']
        owner=native_match_state.open_game(g)
        owner.finish_round('T','Устранение')
        g=json.loads(owner.snapshot())
        owner.advance(g['deadline']-g['tick'])
        g=json.loads(owner.snapshot())
        rows[mode]['r2orders']=[a['id'] for a in g['agents'] if a.get('coachOrder')]
    sides[side]=dict(sameTeamJobs=rows['base']['jobs']==rows['double']['jobs'],sameOpening=rows['base']['opening']==rows['double']['opening'],**{k:{kk:vv for kk,vv in v.items() if kk not in ('jobs','opening')} for k,v in rows.items()})
interval={}
for best in (1,3,5):
    w=series.initial(140,best)
    veto.advance(w,'staff')
    w=series.next_map(w)
    match.play_map(w)
    series.finish_map(w)
    errs={}
    for action in ('opinion','motivate','order'):
        errs[action]=error(lambda:addr(w,action))
    r=dict(stage=w['series']['stage'],room=bool(match.project(w)['match']['room']),calls=errs,remaining=w['remaining'],rivalRemaining=w['rivalRemaining'],map=w['mapId'])
    if best>1:
        new=series.next_map(deepcopy(w))
        old={a['playerId']:a['mind'] for a in w['agents']}
        changed=[a['playerId'] for a in new['agents'] if a['mind']!=old[a['playerId']]]
        r.update(nextMap=new['mapId'],remainingNext=new['remaining'],rivalNext=new['rivalRemaining'],changedMinds=len(changed),oldHistory=len(w['talkHistory']),newHistory=len(new['talkHistory']),newTalkSeconds=new['talkSeconds'],beforeMap1Talk=error(lambda:addr(new,'opinion')))
    interval[best]=r
print(json.dumps(dict(interval=interval,sides=sides,standards=Counter(p['map'] for p in tactics.standards()),maps=cs2_maps.installed()),ensure_ascii=False,indent=2))
