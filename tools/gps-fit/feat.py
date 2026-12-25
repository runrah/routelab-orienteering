import sys,json,glob,re,pickle,numpy as np,tifffile
from scipy import ndimage as nd
from scipy.ndimage import gaussian_filter1d as g1, map_coordinates as mc
ev=sys.argv[1]; mapof=json.load(open('/tmp/gps/mapof.json'))
courses=[c for c in mapof if mapof[c]==ev]
R=dict(np.load(f'/tmp/gps/r_{ev}.npz')); mpp0=float(R['mpp'])
D=json.load(open(f'/tmp/gps/raw/c{ev}.json')); m=[x for x in D['maps'] if x['type']=='PNG'][0]; C=m['corners'];W,H=m['width'],m['height']
lat0=(C['north_west_latitude']+C['south_east_latitude'])/2; lon0=(C['north_west_longitude']+C['south_east_longitude'])/2
kx=111320*np.cos(np.radians(lat0))*1.0017; ky=111320*1.0003
def xy(lon,lat): return (np.asarray(lon)-lon0)*kx,(np.asarray(lat)-lat0)*ky
nw,ne,sw,se=[np.array(xy(C[a+'_longitude'],C[a+'_latitude'])) for a in('north_west','north_east','south_west','south_east')]
ex=(ne-nw+se-sw)/2/W; ey=(sw-nw+se-ne)/2/H; Minv=np.linalg.inv(np.stack([ex,ey],1)); mpp=np.hypot(*ex)
o=(nw+ne+sw+se)/4-ex*W/2-ey*H/2
def px(x,y): q=Minv@np.stack([x-o[0],y-o[1]]); return q[0]-.5,q[1]-.5
print(ev,'mpp',mpp,np.hypot(*ey),'rot',np.degrees(np.arctan2(ex[1],ex[0])))
lt=int(np.floor(lat0)); T=tifffile.imread(f'/tmp/gps/N{lt}.tif').astype(np.float32)
if ev=='107314':
    T2=tifffile.imread('/tmp/gps/N55.tif').astype(np.float32); T=np.concatenate([T,T2],0)
T=nd.gaussian_filter(T,0.7)
def dem(x,y):
    lon=x/kx+lon0;lat=y/ky+lat0; return mc(T,[(lt+1-lat)*3600,(lon-12)*2400],order=1)
br=R['br'].astype(bool); near=R['near'].astype(np.float32);th=R['th'].astype(np.float32);coh=R['coh'].astype(np.float32);wid=R['wid'].astype(np.float32);lab=R['lab'];bl=R['blueline']
# local contour density -> steepness
dens=nd.uniform_filter(br.astype(np.float32),int(30/mpp))
def tx(x,y,A,dx=0,dy=0):
    u,v=px(x+dx,y+dy); i=np.clip(np.round(v).astype(int),0,H-1);j=np.clip(np.round(u).astype(int),0,W-1); return A[i,j]
N=9
def track(f):
    d=json.load(open(f)); p=np.array(d.get('positions') or [],float); s=d.get('splits') or []
    if len(p)<100 or len(s)<4: return None
    t=p[:,3]/1000; k=np.r_[True,np.diff(t)>0]; p=p[k];t=t[k]
    x,y=xy(p[:,0],p[:,1]); tt=np.arange(t[0],t[-1]); 
    gap=np.interp(tt,(t[1:]+t[:-1])/2,np.diff(t)) if len(t)>2 else 0
    x=g1(np.interp(tt,t,x),2.);y=g1(np.interp(tt,t,y),2.)
    return tt,x,y,s,d['user_id'],gap
def feats(tr,shift):
    tt,x,y,s,uid,gap=tr; x=x+shift[0];y=y+shift[1]
    # resample by distance 2 m
    ds=np.hypot(np.diff(x),np.diff(y)); L=np.r_[0,np.cumsum(ds)]+np.arange(len(x))*1e-6
    q=np.arange(0,L[-1],2.); X=np.interp(q,L,x);Y=np.interp(q,L,y);TT=np.interp(q,L,tt)
    dx=g1(np.gradient(X),2);dy=g1(np.gradient(Y),2)
    u=Minv@np.stack([dx,dy]); ang=np.arctan2(u[1],u[0])
    # path match: best of 5 lateral offsets
    nx,ny=-dy/np.hypot(dx,dy).clip(1e-6),dx/np.hypot(dx,dy).clip(1e-6)
    best=np.zeros(len(X));w=np.zeros(len(X)); 
    for off in (0,-3,3,-6,6,-8.5,8.5):
        A=lambda F:tx(X,Y,F,nx*off,ny*off)
        al=np.abs(np.cos(A(th)-ang))
        sc=((A(near)<1.6)&(al>.90)&(A(coh)>.6))*1.0
        run=nd.uniform_filter1d(sc,15)  # 30 m
        g=run>best; best=np.where(g,run,best); w=np.where(g,nd.percentile_filter(np.where(sc>0,A(wid),0),75,15),w)
    on=best>=.55; on=nd.binary_opening(nd.binary_closing(on,np.ones(9)),np.ones(8))
    a=tx(X,Y,lab); on|=nd.uniform_filter1d((a==8)*1.,9)>.6
    ms=tx(X,Y,R['marsh']);u7=tx(X,Y,R['u407']);u9=tx(X,Y,R['u409'])
    b=tx(X,Y,br); b0=nd.binary_dilation(b,np.ones(1)); 
    # crossing on 1 px sampling
    q2=np.arange(0,L[-1],.8); b=tx(np.interp(q2,L,x),np.interp(q2,L,y),br); cr=np.zeros(len(b)); 
    last=-9
    for i in np.flatnonzero(b):
        if i-last>3: cr[i]=1
        last=i
    crq=np.interp(q,q2,np.cumsum(cr))
    z=g1(dem(X,Y),6); dz=np.gradient(z)
    zx=(dem(X+15,Y)-dem(X-15,Y))/30;zy=(dem(X,Y+15)-dem(X,Y-15))/30
    n=np.hypot(dx,dy).clip(1e-6); side=np.abs(zx*-dy/n+zy*dx/n); side=np.clip(side,0,.6); dn=tx(X,Y,dens)
    out=[]
    s=[z_ for z_ in s if z_[1]]
    for i in range(len(s)-1):
        a0,a1=s[i][1]/1000,s[i+1][1]/1000; T_=a1-a0
        i0,i1=np.searchsorted(TT,[a0,a1]); 
        if T_<15 or T_>1800 or i1-i0<20: continue
        jj=slice(i0,i1); ks=(tt>=a0)&(tt<=a1)
        if ks.sum()==0 or np.max(gap[ks])>12: continue
        sp=np.hypot(np.gradient(x[ks]),np.gradient(y[ks])); stop=(sp<.7).sum()
        dist=2.*(i1-i0); O=on[jj]; Aa=a[jj]; M=ms[jj];U7=u7[jj];U9=u9[jj]; off=~O
        cl=np.where(M,10,np.where(U9,12,np.where(U7,11,Aa)))
        cnt=[2.*((cl==c)&off).sum() for c in range(13)]
        ww=w[jj]; pw=[2.*(O&(ww>=lo)&(ww<hi)).sum() for lo,hi in ((-1,1.6),(1.6,2.2),(2.2,2.8),(2.8,3.6),(3.6,99))]
        c_=np.diff(crq[i0:i1+1],append=crq[min(i1,len(crq)-1)])[:i1-i0]
        du=np.clip(dz[jj],0,None);dd=np.clip(-dz[jj],0,None)
        out.append(dict(i=i,n=len(s)-1,s0=int(s[i][0]),s1=int(s[i+1][0]),T=T_,dist=dist,cls=cnt,path=pw,crT=c_[off].sum(),crP=c_[O].sum(),uT=du[off].sum(),dT=dd[off].sum(),uP=du[O].sum(),dP=dd[O].sum(),
          side=2*side[jj][off].sum(),dens=2*dn[jj][off].sum(),stop=stop,straight=np.hypot(X[i1-1]-X[i0],Y[i1-1]-Y[i0]),xy=(X[jj][::5],Y[jj][::5]),turn=0))
    return out,on
import random
files=[f for c in courses for f in sorted(glob.glob(f'/tmp/gps/trk/{c}_*.json'))]
P,Q=(int(z) for z in sys.argv[2].split("/")); 
if P==0:
    # map/GPS shift test
    fs=files[::max(1,len(files)//10)]; trs=[t for t in map(track,fs) if t]; 
    res={(sx,sy):np.mean([feats(t,(sx,sy))[1].mean() for t in trs]) for sx in(-6,-3,0,3,6) for sy in(-6,-3,0,3,6)} if len(sys.argv)>3 else {}
    if res: print(sorted(res.items(),key=lambda z:-z[1])[:4],res[(0,0)],res[(6,6)]); sys.exit()
out=[]
for f in files[P::Q]:
    t=track(f)
    if not t: continue
    c,a=re.findall(r'(\d+)_(\d+)',f)[0]; F,on=feats(t,(0,0)); out.append(dict(course=c,act=a,uid=t[4],legs=F))
pickle.dump(out,open(f'/tmp/gps/f_{ev}_{P}.pkl','wb')); print(ev,P,len(out),sum(len(o['legs']) for o in out))
