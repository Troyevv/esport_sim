from tools.review_coaching_matches import fixture
from backend import native_match_state
from copy import deepcopy
import json
from statistics import mean
w=fixture('de_ancient',56800,1)
owner=native_match_state.open_game(w)
while owner.advance(2048)==2048: pass
final=json.loads(owner.snapshot())
rows=[]
for round_no in (6,7,8):
    target=next(c['team'] for c in final['breakDecisions'] if c['round']==round_no)
    events=next(e for e in final['archive'] if e[0]['round']==round_no-1)
    end=next(e['tick'] for e in events if e['kind']=='round_end')
    base=native_match_state.open_game(w)
    base.advance(end+34)
    snapshot=json.loads(base.snapshot())
    assert snapshot['phase']=='result' and snapshot['deadline']==snapshot['tick']+1
    for mode in ('actual','withoutLossTopics','skipBoundary'):
        g=deepcopy(snapshot)
        members=[a for a in g['agents'] if a['teamId']==target]
        topics=[t for a in members for t in a['topics'] if t['round']==round_no-1]
        if mode=='withoutLossTopics':
            for a in members: a['topics']=[t for t in a['topics'] if not(t['round']==round_no-1 and t['kind']=='loss')]
        budgets={k:g[k] for k in ('rivalRemaining','remaining')}
        if mode=='skipBoundary':
            g.update(rivalRemaining=0,remaining=0)
        new=native_match_state.open_game(g)
        new.advance(1)
        newg=json.loads(new.snapshot())
        owner_of_break=newg.get('breakOwner')
        if mode=='skipBoundary':
            newg.update(budgets)
            new=native_match_state.open_game(newg)
        while len(newg['history'])<round_no:
            new.advance(128)
            newg=json.loads(new.snapshot())
        rows.append(dict(round=round_no,mode=mode,target=target,caller=owner_of_break,won=newg['history'][round_no-1]['winnerTeamId']==target,score=newg['history'][round_no-1]['score'],previousLossTopics=sum(t['kind']=='loss' for t in topics),previousMistakeTopics=sum(t['kind']=='mistake' for t in topics),resultStress=round(mean(a['mind']['stress'] for a in newg['agents'] if a['teamId']==target),1)))
print(json.dumps(rows,ensure_ascii=False,indent=2))
