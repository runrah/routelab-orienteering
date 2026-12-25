from ev2 import *
fr=F+HH+['g1','g2']
def b(i):
    rng=np.random.default_rng(i); n=r.max()+1; w=np.bincount(rng.integers(0,n,n),minlength=n)[r].astype(float)
    u,inv=np.unique(leg,return_inverse=True); w*=rng.exponential(1,len(u))[inv]
    P=jfit(w>0,fr,{},w[w>0])[0]; return [P[c] for c in fr]
if __name__=='__main__':
    P=jfit(al,fr)[0]
    with E(4) as ex: B=np.array(list(ex.map(b,range(60))))
    for i,c in enumerate(fr): print(c,round(P[c],3),np.percentile(B[:,i],[5,95]).round(3))
