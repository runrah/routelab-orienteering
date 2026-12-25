from ev4 import *; import ev4
setup()
new=dict(small=.88,midp=.96,white=.75,lgreen=.53,mgreen=.44,fight=.25,rough=.68,yellow=.90,marsh=.44,side=.44*.1376,h0=1.,h1=1.,h2=1.,h3=1.,g1=1.2,g2=1.4)
cl=2.44*.35; c5=9.4; new.update(crT=(cl+c5/5)*.842,cr25=(cl+c5*.25/2.5)*.842,crP=(cl*.82+.13*c5*.25/2.5)*.842,cs=0.)
old=dict(APP,cr25=APP['crT'],cs=0.)
n=r.max()+1
def totp(P):  # total time / total equivalents, legs with a big loss trimmed as before
    eq=eqv4(P,al); return pace(eq,T,r,n)
po,pn=totp(old),totp(new); q=pn/po; ru=np.unique(g('r')).astype(int); rc=np.array([R[i]['race'] for i in ru]); gg=G0[ru]
for k in range(4): print(RN[k],'pace ratio new/old',[ (a,(gg==a).sum() and np.median(q[(rc==k)&(gg==a)]).round(3)) for a in(-1,0,1,2)])
# fit quality of the rounded, shipped numbers
import ev2
for nm,P in(('app now',old),('shipped',new)):
    for mode in('legs',): print(ev2.allcv((nm,[],P,mode)))
nl=np.bincount(r)
rows={}
for i in range(n): 
    if nl[i]>=6: rows.setdefault((rc[i],R[ru[i]]['name']),[]).append(pn[i]*1000)
for k,v in sorted(rows.items()):
    v=sorted(v)
    if len(v)>=5: print(RN[k[0]],k[1],len(v),'top3',round(np.mean(v[:3])),'median',round(np.median(v)))
