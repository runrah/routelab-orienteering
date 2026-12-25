from fit import *
def app(h=1.,dF=-.3):
    k=2.44*(1+dF)/2; b=[1/.90,1/.95,h/.77,h/.56,h/.48,h*4,h/.85,h/.90,h/.55,k+2.24*h,.82*k+.13*2.24,.106*h,0]
    return np.array(b)
FI={c:i for i,c in enumerate(FE)}
def routes(b,m,mind=0.0):
    """route choice test inside legs"""
    idx=np.flatnonzero(m); eq=BIG[m]+X[m]@b; n=r.max()+1;p=pace(eq,T[m],r[m],n); pred=np.log(eq); act=np.log(T[m]/p[r[m]]); 
    d=T_dist[m]; ps=(BIG[m]+X[m][:,0]+X[m][:,1])/d; ld=np.log(d)
    o=np.argsort(leg[m]); L=leg[m][o]; cut=np.flatnonzero(np.diff(L))+1; w2=[];hit=[];cnt=0;se=[];sn=[]
    for q in np.split(o,cut):
        if len(q)<4: continue
        a=act[q];e=pred[q]; ok=np.abs(a-e)<.4
        if ok.sum()<4: continue
        q=q[ok];a=a[ok];e=e[ok]
        se.append(((a-e)-np.median(a-e)));sn.append(a-np.median(a))
        I,J=np.triu_indices(len(q),1); s=(np.abs(ps[q][I]-ps[q][J])>.25)&(np.abs(ld[q][I]-ld[q][J])<.25)
        if s.any():
            pd=e[I][s]-e[J][s]; ad=a[I][s]-a[J][s]; big=np.abs(pd)>.05; hit.append(np.c_[np.sign(pd[big])==np.sign(ad[big]),np.full(big.sum(),1/max(1,big.sum())**.5)]);
    se=np.concatenate(se);H=np.concatenate(hit) if hit else np.zeros((0,2))
    return round(np.mean(np.abs(se)),4),round(np.mean(np.abs(np.concatenate(sn))),4),round((H[:,0]*H[:,1]).sum()/H[:,1].sum(),3),len(H)
T_dist=g('dist')
