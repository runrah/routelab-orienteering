import joint,ev2
from ev2 import *
import ev3
STEEP=g('dens')/g('dist')  # raster slope proxy averaged on the leg
VAR=None
def eqv4(P,m):
    ex=np.where(GA[m]==1,P['g1'],np.where(GA[m]==2,P['g2'],1.)); h=np.array([P['h0'],P['h1'],P['h2'],P['h3']])[race[m]]
    e=BIG[m]+X9[m][:,0]/P['small']+X9[m][:,1]/P['midp']
    for i,c in enumerate(PN[2:],2): e=e+h*X9[m][:,i]*(1/P[c])**ex
    c=np.where(race[m]==3,P['crT'],P.get('cr25',P['crT']))+P.get('cs',0)*STEEP[m]
    return e+c*cr[m]+P['crP']*cp[m]+P['side']*dn[m]
def setup():
    for M in (joint,ev2,ev3): M.eqv=eqv4
    joint.D0.update(cr25=None) if 0 else None
def job(a):
    nm,mode,free,fx=a; setup(); APP.update(cr25=1.5,cs=0.); 
    import builtins
    f=ev3.jpr(.7); ev2.jfit=f; s=ev2.allcv((nm,free,fx,mode)); P=f(al,free,fx)[0]
    return s+'\n     '+' '.join(f'{k}={v:.2f}' for k,v in P.items())
if __name__=='__main__':
    H1={'h0':1.,'h1':1.,'h2':1.,'h3':1.}
    b=PN+['crT','crP','side','g1','g2']; J=[('base',mo,b,H1) for mo in('legs','race')]
    J+=[('crT by interval',mo,b+['cr25'],dict(H1,cr25=1.)) for mo in('legs',)]
    J+=[('steepness term',mo,b+['cs'],dict(H1,cs=.0)) for mo in('legs','race')]
    J+=[('by interval, no side',mo,[c for c in b if c!='side']+['cr25'],dict(H1,cr25=1.,side=0.)) for mo in('legs',)]
    print('steep pct',[np.percentile(STEEP[race==k],[10,50,90]).round(2) for k in range(4)])
    with E(4) as ex:
        for s in ex.map(job,J): print(s,flush=True)
