from backend import cs2_maps
from math import dist
import json
s=cs2_maps.get('de_inferno')
res=[]
for origin in sorted(s.places['Apartments']):
    start=s.centers[origin]
    routes=[]
    for end in s.plants['A']:
        g=s.centers[end]
        route=s._path(origin,start,end,g,set())
        if route is None:continue
        points=[start,*[r[:3] for r in route]]
        routes.append((sum(dist(a,b) for a,b in zip(points,points[1:])),end))
    r=min(routes)
    res.append(dict(start=origin,validPlantCenters=len(routes),navLength=r[0],to=r[1]))
print(json.dumps(res))
