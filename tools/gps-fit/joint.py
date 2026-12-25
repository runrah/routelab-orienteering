import re,sys,pickle
from ev import *
from scipy.optimize import least_squares
def grp(n):
    n=n.split(' - ')[-1]; n=re.sub(r'(?<=\d)[EBAK]+','',n); 
    a=[int(z) for z in re.findall(r'(?:[HDMW]|D/H)(\d\d)',n)]
    if not a or 'pen' in n or 'ben' in n: return -1
    if min(a)>=70: return 2
    if min(a)>=60: return 1
    if max(a)<60: return 0
    return -1
G0=np.array([grp(q['name']) for q in R]); GA=G0[g('r').astype(int)]
PN=['small','midp','white','lgreen','mgreen','fight','rough','yellow','marsh']
X9=X[:,:9]; cr=X[:,9];cp=X[:,10];dn=X[:,11]
class Par:
    def __init__(s,**fx): s.fx=fx
def names(free): return free
D0=dict(small=.8,midp=.95,white=.7,lgreen=.52,mgreen=.42,fight=.3,rough=.65,yellow=.75,marsh=.42,crT=1.,crP=.3,side=.05,h0=1.,h1=1.,h2=1.,h3=1.,g1=1.,g2=1.)
def eqv(P,m):
    ex=np.where(GA[m]==1,P['g1'],np.where(GA[m]==2,P['g2'],1.)); h=np.array([P['h0'],P['h1'],P['h2'],P['h3']])[race[m]]
    e=BIG[m]+X9[m][:,0]/P['small']+X9[m][:,1]/P['midp']
    for i,c in enumerate(PN[2:],2): e=e+h*X9[m][:,i]*(1/P[c])**ex
    return e+h*P['crT']*cr[m]+P['crP']*cp[m]+h*P['side']*dn[m]
def jfit(m,free,fx={},w=None,k=.12):
    P=dict(D0,**fx); rr=np.unique(r[m],return_inverse=True)[1];n=rr.max()+1;t=T[m]; sw=1 if w is None else np.sqrt(w)
    def f(v):
        q=dict(P,**dict(zip(free,v))); eq=np.maximum(eqv(q,m),1); p=pace(eq,t,rr,n,5,k); z=t/(eq*p[rr])-1
        a=np.abs(z); return sw*np.where(a<k,z,np.sign(z)*np.sqrt(np.maximum(2*k*np.minimum(a,1)-k*k,0)))
    s=least_squares(f,[P[c] for c in free],x_scale=[max(abs(P[c]),.1) for c in free],diff_step=1e-3,max_nfev=12,bounds=([.05 if c in PN else (-1 if c in('crT','crP','side') else .3) for c in free],[2.5 if c in PN else 8 for c in free]))
    return dict(P,**dict(zip(free,s.x))),2*s.cost
def sc(P,m):
    eq=eqv(P,m);p=pace(eq,T[m],r[m],r.max()+1); return np.log(T[m]/(eq*p[r[m]]))
def routesP(P,m):
    """same tests, any equivalents"""
    import ev; 
    global _e
    return None
