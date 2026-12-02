import time,resource,json,platform,sys
from tools.review_coaching_matches import fixture
from tests.test_round_simulation import fixture as fast
from backend import native_match_state,round_sim
from statistics import median
out={}
for name,seed in [('de_dust2',56703),('de_mirage',56705)]:
    w=fixture(name,seed,0)
    timings=[]
    for _ in range(2):
        owner=native_match_state.open_game(w)
        tic,cpu=time.perf_counter(),time.process_time()
        while owner.advance(2048)==2048:pass
        elapsed,cost=time.perf_counter()-tic,time.process_time()-cpu
        final=json.loads(owner.snapshot())
        timings.append([final['tick'],round(elapsed,4),round(cost,4),resource.getrusage(resource.RUSAGE_SELF).ru_maxrss])
    out[name]=timings
w=fast(1,17)
team=w['series']['teams'][0]
c=time.process_time()
reports=[round_sim.play_map(w,'de_mirage',team,seed) for seed in range(64)]
out['fast']=dict(maps=64,rounds=sum(len(r['rounds']) for r in reports),CPU=time.process_time()-c,maxRSSKiB=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
out['python']=sys.version
out['platform']=platform.platform()
print(json.dumps(out))
