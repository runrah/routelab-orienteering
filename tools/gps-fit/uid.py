from ev4 import *
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): import pace as pc
uid=[R[i]['uid'] for i in ru] if (ru:=pc.ru) is not None else 0
from collections import defaultdict
for nm,p in(('old',pc.po),('new',pc.pn)):
    D=defaultdict(dict)
    for i in range(len(ru)):
        if pc.nl[i]>=6: D[uid[i]].setdefault(pc.rc[i],p[i])
    print(nm,'same runner, pace in race b / race a')
    for a in range(4):
        for b in range(a+1,4):
            q=np.array([v[b]/v[a] for v in D.values() if a in v and b in v]); q=q[abs(np.log(q))<.4]
            if len(q)>4: print('  ',RN[a],'->',RN[b],len(q),'median',np.median(q).round(3),'+-',(1.25*np.std(q)/len(q)**.5).round(3))
