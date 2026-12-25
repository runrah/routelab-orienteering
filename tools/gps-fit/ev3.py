import joint
from ev2 import *
import ev2
def jpr(lam):
    def f_(m,free,fx={},w=None,k=.12):
        P=dict(D0,**fx); rr=np.unique(r[m],return_inverse=True)[1];n=rr.max()+1;t=T[m]
        sc_=np.array([.15*APP[c] if c in PN else {'crT':1.,'crP':1.,'side':.05}.get(c,.1) for c in free]); a0=np.array([APP[c] for c in free])
        def f(v):
            q=dict(P,**dict(zip(free,v))); eq=np.maximum(eqv(q,m),1); p=pace(eq,t,rr,n,5,k); z=t/(eq*p[rr])-1;a=np.abs(z)
            return np.r_[np.where(a<k,z,np.sign(z)*np.sqrt(np.maximum(2*k*np.minimum(a,1)-k*k,0))),lam*(v-a0)/sc_]
        s=least_squares(f,[P[c] for c in free],x_scale=[max(abs(P[c]),.1) for c in free],diff_step=1e-3,max_nfev=12)
        return dict(P,**dict(zip(free,s.x))),2*s.cost
    return f_
def job(a):
    nm,mode,lam,free,fx=a; ev2.jfit=jpr(lam) if lam else joint.jfit
    s=ev2.allcv((nm,free,fx,mode)); P=ev2.jfit(al,free,fx)[0]
    return s+'\n     '+' '.join(f'{k}={v:.2f}' for k,v in P.items())
if __name__=='__main__':
    fr=F+HH+['g1','g2'];J=[]
    for lam in(.3,.7,1.5): J+=[(f'prior {lam}',mo,lam,fr,{}) for mo in('legs','race')]
    J+=[('prior .7 fixed h',mo,.7,F+['g1','g2'],{'h0':1.,'h1':1.,'h2':1.}) for mo in('legs','race')]
    with E(4) as ex:
        for s in ex.map(job,J): print(s,flush=True)
    # contour cost per race with everything else shared
    b=joint.jfit(al,fr)[0]
    for k in range(4):
        m=race==k; P=joint.jfit(m,['crT','crP','h%d'%k],dict(b,side=0.))[0]; print(RN[k],'own contour cost per raster metre: terrain %.2f path %.2f hardness %.2f'%(P['crT'],P['crP'],P['h%d'%k]))
