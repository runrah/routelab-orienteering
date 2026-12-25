import json,numpy as np
from scipy import ndimage as nd
J=json.load(open('/home/user/build/conv.json')); x0,y1,sc=J['org'];k=J['k'];mpp=.846
z=np.load('/tmp/gps/r_map.npz');br=z['br'];lab=z['lab'];ms=z['marsh'];H,W=br.shape
den=nd.uniform_filter(br.astype(np.float32),int(30/mpp))
rows=[];cm={}
names=['white','lgreen','mgreen','fight','yellow','rough','olive','water','paved','out','marsh','u407','u409']
from collections import Counter,defaultdict
conf=defaultdict(Counter)
for o in J['out']:
    P=np.array(o['P']); u=(P[:,0]-x0)*sc;v=(y1-P[:,1])*sc
    L=np.r_[0,np.cumsum(np.hypot(np.diff(u),np.diff(v)))]*mpp
    q=np.arange(0,L[-1],.8);a=np.clip(np.round(np.interp(q,L,v)-.5).astype(int),0,H-1);b=np.clip(np.round(np.interp(q,L,u)-.5).astype(int),0,W-1)
    B=np.flatnonzero(br[a,b]); n=(np.diff(B,prepend=-99)>3).sum()
    c=np.where(ms[a,b],10,np.where(z['u409'][a,b],12,np.where(z['u407'][a,b],11,lab[a,b])))
    cc=np.bincount(c,minlength=13)*.8
    rows.append([n*5,o['V'],o['V2'],.8*den[a,b].sum()*5,o['side'],o['side2'],o['nC']*5,o['nF']*5,L[-1],o['dist2'],o['Vp']]+[cc[i] for i in range(13)]+[o['by'].get(c_,0) for c_ in('forest','slow','walk','fight','open','rough','marsh')])
a=np.array(rows);s=a.sum(0)
print('raster V',s[0],'app V',s[1],'ratio app/raster',s[1]/s[0],'corr',np.corrcoef(a[:,0]/a[:,8],a[:,1]/a[:,8])[0,1])
print('contours',s[6],'form at full',s[7],'raster/(C+F full)',s[0]/(s[6]+s[7]))
print('app V simplified/wiggly',s[2]/s[1],'dist simplified',s[9]/s[8])
print('dens->side: side/dens',s[4]/s[3],'corr',np.corrcoef(a[:,3],a[:,4])[0,1],'simplified',s[5]/s[4]); print('per km: app V',1000*s[1]/s[8],'side',s[4]/s[8])
print('raster cls %',{n:round(100*v/s[8],1) for n,v in zip(names,s[11:24])});print('app cls %',{n:round(100*v/s[8],1) for n,v in zip(('forest','slow','walk','fight','open','rough','marsh'),s[24:])})
for i,n in ((0,'forest'),(1,'slow'),(2,'walk'),(5,'rough'),(4,'open'),(10,'marsh')): print(n,'corr',round(np.corrcoef(a[:,11+i]/a[:,8],a[:,24+['forest','slow','walk','fight','open','rough','marsh'].index(n)]/a[:,8])[0,1],2))
