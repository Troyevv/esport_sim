import json
from collections import Counter
from statistics import median
from backend import career, _match_native
from tests.test_round_simulation import fixture
from pathlib import Path
out={}
need=_match_native.timeout_need
for best in (1,3,5):
    totals=Counter()
    left=Counter()
    gaps=[]
    episodes={}
    for seed in range(32):
        game=fixture(best,seed)
        result=career.simulate(game)
        _match_native.timeout_need=lambda *args: -100
        try:
            without=career.simulate(fixture(best,seed))
        finally:
            _match_native.timeout_need=need
        totals['sameSeriesWinnerNoCalls']+=result['winnerTeamId']==without['winnerTeamId']
        m=result['maps']
        totals['maps']+=len(m)
        for k,r in enumerate(m):
            prev={}
            rr=r['rounds']
            totals['rounds']+=len(rr)
            for i,v in enumerate(rr):
                if i:
                    loser=next(t for t in r['teams'] if t!=rr[i-1]['winnerTeamId'])
                    totals['lossBoundaries']+=1
                if t:=v.get('timeoutTeam'):
                    totals['calls']+=1
                    if t!=rr[i-1]['winnerTeamId']:
                        totals['afterLoss']+=1
                    if t==v['winnerTeamId']:
                        totals['wonNext']+=1
                    if t in prev:
                        gaps.append(i-prev[t])
                        if i-prev[t]==1:
                            totals['consecutive']+=1
                            episodes.setdefault('consecutive',[seed,k+1,t,i,i+1,rr[i-1]['score']])
                    prev[t]=i
        for v in m[-1]['remainingTimeouts'].values():
            left[v]+=1
    out[best]=dict(totals=totals,remaining=left,medianWithinMapGap=median(gaps) if gaps else None,examples=episodes)
print(json.dumps(out,ensure_ascii=False,indent=2))
