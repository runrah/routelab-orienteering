import numpy as np
from load import *
A,R=load(); g=lambda c:A[:,IX[c]]
FE=['small','midp','white','lgreen','mgreen','fight','rough','yellow','marsh','crT','crP','side','const']
X=np.c_[g('pw0')+g('pw1'),g('pw2')+g('pw3'),g('white')+g('out')+g('olive'),g('lgreen')+g('u407'),g('mgreen')+g('u409'),g('fight')+g('water'),g('rough'),g('yellow'),g('marsh'),g('crT'),g('crP'),g('dens'),np.ones(len(A))*10]
BIG=g('pw4')+g('paved'); T=g('T'); r=g('r').astype(int); race=g('race').astype(int); leg=g('leg')
_,r=np.unique(r,return_inverse=True)
def rmed(res,w,r,n): 
    return np.bincount(r,w*res,n)/np.maximum(np.bincount(r,w,n),1e-9)
def pace(eq,T,r,n,it=12,k=.12):
    """robust pace per runner given equivalent metres"""
    p=np.bincount(r,T,n)/np.maximum(np.bincount(r,eq,n),1)
    for _ in range(it):
        z=T/(eq*p[r])-1; w=np.where(np.abs(z)<k,1,k/np.abs(z).clip(1e-9))*np.where(z>1,.0,1)
        p=np.bincount(r,w*T/(eq)*1.0,n)/np.maximum(np.bincount(r,w,n),1e-9)
    return p
def fit(m,use=FE,b0=None,fix={},it=60,k=.12,ridge=1e-3,hard=False):
    """T=p_r*(BIG+X b); IRLS on relative residuals"""
    J=[FE.index(c) for c in use if c not in fix]; b=np.zeros(len(FE)); 
    b[FE.index('white')]=1.3
    for c in('small','midp','lgreen','mgreen','fight','rough','yellow','marsh'): b[FE.index(c)]=1.3
    for c,v in fix.items(): b[FE.index(c)]=v
    x,t,rr,B=X[m],T[m],r[m],BIG[m]; n=r.max()+1; h=np.ones(4)
    for _ in range(it):
        eq=B+x@b; p=pace(eq,t,rr,n,4,k); z=t/(eq*p[rr])-1
        w=np.where(np.abs(z)<k,1,k/np.abs(z).clip(1e-9))*(z<1); s=np.sqrt(w)/eq
        # solve jointly for b with pace profiled out (linearised): t/p - B = x b ; demean by runner scale
        y=(t/p[rr]-B-x[:,[i for i in range(len(FE)) if i not in J]]@b[[i for i in range(len(FE)) if i not in J]])*s
        G=x[:,J]*s[:,None]; e=(eq)*s  # d/dlog p
        sw=np.bincount(rr,e*e,n).clip(1e-9)
        yc=y-e*(np.bincount(rr,e*y,n)/sw)[rr]; Gc=np.stack([q-e*(np.bincount(rr,e*q,n)/sw)[rr] for q in G.T],1)
        # include log-pace profile: residual y - Gb where BIG part also moves
        bn=np.linalg.solve(Gc.T@Gc+ridge*np.diag((G**2).sum(0))*1e-3,Gc.T@(yc+0*yc))
        if np.abs(bn-b[J]).max()<1e-5: b[J]=bn;break
        b[J]=.5*b[J]+.5*bn
    return b
def score(b,m,k=.12):
    eq=BIG[m]+X[m]@b; n=r.max()+1; p=pace(eq,T[m],r[m],n); z=np.log(T[m]/(eq*p[r[m]])); 
    return z
def rob(z): return np.mean(np.minimum(np.abs(z),.5)),np.median(np.abs(z))
CUR={'small':1/.90,'midp':1/.95,'white':1/.77,'lgreen':1/.56,'mgreen':1/.48,'fight':4,'rough':1/.85,'yellow':1/.90,'marsh':1/.55}
def show(b): return ' '.join(f'{c}={1/v:.2f}' if c not in('crT','crP','side','const') else f'{c}={v:.2f}' for c,v in zip(FE,b) )
