from joint import *
from concurrent.futures import ProcessPoolExecutor as E
al=np.ones(len(A),bool); F=PN+['crT','crP','side']; HH=['h0','h1','h2']
APP=dict(small=.9,midp=.95,white=.77,lgreen=.56,mgreen=.48,fight=.25,rough=.85,yellow=.9,marsh=.55,crT=(2.44*.35+2.24)*.842,crP=(2.44*.35*.82+.13*2.24)*.842,side=.63*.1376,h0=1.,h1=1.,h2=1.1,h3=1.,g1=1.2,g2=1.4)
# note 2.44*(1-0.3)/2 = 2.44*.35
def heldout(P,tr,te):
    eq=eqv(P,al); n=r.max()+1; p=pace(eq[tr],T[tr],r[tr],n); ok=te&(np.bincount(r[tr],minlength=n)[r]>=4)
    z=np.log(T/(eq*np.where(p>0,p,1)[r])); return z,ok
def pairs(z_pred_eq,p,m,mb=.05):
    """route pairs on the same leg: big route difference (path share>25% pts or >50 m contour?), returns hits weighted per leg"""
    lp=np.log(z_pred_eq);la=np.log(T/p[r]); d=g('dist'); ps=(BIG+X9[:,0]+X9[:,1])/d; o=np.flatnonzero(m); o=o[np.argsort(leg[o])]
    H=[];sl=[]
    for q in np.split(o,np.flatnonzero(np.diff(leg[o]))+1):
        if len(q)<4: continue
        q=q[np.abs(la[q]-lp[q])<.4]
        if len(q)<4: continue
        I,J=np.triu_indices(len(q),1); s=(np.abs(ps[q[I]]-ps[q[J]])>.25)
        a=la[q[I]]-la[q[J]]; b=lp[q[I]]-lp[q[J]]; s&=np.abs(a)>.03
        if s.sum()<1: continue
        w=1/np.sqrt(s.sum()); H.append((w*(np.sign(a[s])==np.sign(b[s])).sum(),w*s.sum(),w*np.abs(a[s]-b[s]).sum(),w*np.abs(a[s]).sum()))
    H=np.array(H);t=H.sum(0); return t[0]/t[1],t[2]/t[1],t[3]/t[1],len(H)
def allcv(fr_fx):
    nm,free,fx,mode=fr_fx; rng=np.random.default_rng(3); u,inv=np.unique(leg,return_inverse=True); fold=rng.integers(0,5,len(u))[inv]
    Z=np.zeros(len(A));OK=np.zeros(len(A),bool);EQ=np.zeros(len(A));out=[]
    if mode=='legs':
        for f in range(5):
            tr=fold!=f; P=jfit(tr,free,fx)[0] if free else fx; z,ok=heldout(P,tr,fold==f); Z[ok]=z[ok];OK|=ok;EQ[fold==f]=eqv(P,al)[fold==f]
    else:
        for k in range(4):
            m=race==k; 
            if free:
                fr=[c for c in free if c!=f'h{k}']; P=jfit(~m,fr,fx)[0]; hs=[P[f'h{i}'] for i in range(4) if i!=k]; P[f'h{k}']=float(np.mean(hs))
            else: P=dict(fx); P[f'h{k}']=1.
            for f in range(5):
                z,ok=heldout(P,m&(fold!=f),m&(fold==f)); Z[ok]=z[ok];OK|=ok
            EQ[m]=eqv(P,al)[m]
    full=pace(EQ,T,r,r.max()+1); s=f'{mode:5s}{nm:22s}'
    for k in [None,0,1,2,3]:
        m=OK if k is None else OK&(race==k); q=pairs(EQ,full,m); s+=f' | {np.mean(np.minimum(abs(Z[m]),.5)):.4f} {np.median(abs(Z[m])):.4f} hit {q[0]:.3f} err {q[1]:.4f} ({q[3]})'
    return s
if __name__=='__main__':
    d0=dict(D0,**{c:1. for c in PN},crT=0,crP=0,side=0)
    J=[]
    for mode in('legs','race'):
        J+=[('distance only',[],d0,mode),('app now',[],APP,mode),('app now+fit hardness',HH+['h3'],APP,mode),('new hard+age',F+HH+['g1','g2'],{},mode),('new, no side',[c for c in F if c!='side']+HH+['g1','g2'],{'side':0},mode),('new, app climb',PN+HH+['g1','g2'],{c:APP[c] for c in('crT','crP','side')},mode)]
    with E(4) as ex:
        for s in ex.map(allcv,J): print(s,flush=True)
