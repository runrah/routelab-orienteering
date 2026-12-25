import sys,numpy as np
from PIL import Image; from scipy import ndimage as nd
c=sys.argv[1]
a=np.asarray(Image.open(f'/tmp/gps/map/{c}.png').convert('RGB')).astype(np.int16)
mpp={'101067':.85,'101089':.85,'107314':1.27}.get(c,.85)
PAL=[('white',(255,255,255)),('lgreen',(203,226,186)),('mgreen',(150,199,136)),('dgreen',(69,168,75)),('dgreen',(0,135,59)),
('yellow',(250,187,84)),('rough',(255,214,156)),('olive',(171,158,56)),('blue',(0,160,212)),('blue',(73,185,223)),('lblue',(157,212,232)),
('brown',(190,105,40)),('brown',(205,125,60)),('paved',(230,170,130)),('black',(0,0,0)),('grey',(128,128,128)),('purple',(170,70,140)),('lime',(121,232,16)),('red',(227,50,42)),('teal',(73,212,191)),('teal2',(40,160,130))]
P=np.array([p[1] for p in PAL],np.int16); names=[p[0] for p in PAL]
h,w,_=a.shape; idx=np.zeros((h,w),np.uint8)
for y in range(0,h,300):
    b=a[y:y+300]; best=None
    for i,p in enumerate(P):
        d=((b-p).astype(np.int32)**2).sum(-1)
        if best is None: best=d; r=np.zeros(d.shape,np.uint8)
        else: m=d<best; best[m]=d[m]; r[m]=i
    idx[y:y+300]=r
def M(*n): return np.isin(idx,[i for i,x in enumerate(names) if x in n])
o=lambda m,s:nd.binary_opening(m,np.ones(s,bool)); cl=lambda m,s:nd.binary_closing(m,np.ones(s,bool))
blue=M('blue','teal','teal2','lblue'); water=o(M('blue'),(7,7))
s=.85/mpp
R_,G_,B_=a[...,0],a[...,1],a[...,2]
hb=o((nd.grey_closing(R_,(7,1))-R_>35)&(B_-R_>35)&(B_>=G_)&~water,(1,7))|o(blue&~water,(1,7)); marsh=o(cl(hb,(max(3,round(9*s)),1)),(max(3,round(9*s)),9))&~water
gl=M('dgreen','teal2'); fight=o(gl,(7,7))
vg=o((nd.grey_closing(R_,(1,7))-R_>35)&(G_-R_>25)&(G_-B_>8)&~fight,(max(4,round(7*s)),1))
u409=o(cl(vg,(1,max(3,round(7*s)))),(7,max(5,round(13*s))));u407=o(cl(vg,(1,max(5,round(13*s)))),(7,max(7,round(25*s))))&~u409
# area colour: keep solid area pixels, fill lines from nearest
CL=dict(white=0,lgreen=1,mgreen=2,fight=3,yellow=4,rough=5,olive=6,water=7,paved=8,out=9)
lab=np.full((h,w),255,np.uint8)
for n,k,sz in (('white','white',3),('lgreen','lgreen',3),('mgreen','mgreen',3),('yellow','yellow',3),('rough','rough',3),('olive','olive',5),('paved','paved',3),('lime','out',9)):
    lab[o(M(n),(sz,sz))]=CL[k]
rg=cl(M('rough'),(5,5)); lab[(lab==0)&rg]=CL['rough']
lab[fight]=3; lab[water]=7
i=nd.distance_transform_edt(lab==255,return_distances=False,return_indices=True); lab=lab[i[0],i[1]]
# black darkness
lum=a.max(-1); sat=lum-a.min(-1); dark=np.where(sat<45,np.clip((200-lum)/170,0,1),0).astype(np.float32)
bk=dark>.45
nl=nd.binary_opening(bk,np.ones((int(110*s),1),bool)); thick=nd.binary_opening(bk,np.ones((1,4),bool))
nl&=~nd.binary_dilation(thick,np.ones((5,3)))
vr=nd.binary_opening(bk,np.ones((round(14*s),1),bool))&~nd.binary_opening(bk,np.ones((1,5),bool))
cs=nd.maximum_filter1d(vr.sum(0),3); inside=(lab!=9).sum(0)
cols=np.where(cs>.18*h)[0]; print('north cols',len(cols)); nl[:,cols]|=vr[:,cols]
dark[nl]=0; 
# text/dots: remove small round comps
L,n=nd.label(dark>.35,np.ones((3,3))); sl=nd.find_objects(L); ext=np.array([max(q.stop-q.start for q in x) for x in sl]); 
rm=np.zeros(n+1,bool); rm[1:]=ext<5; dark[rm[L]]=0
blk=o(bk,(9,9)); dark[nd.binary_dilation(blk,iterations=2)]=0   # buildings
sg=3.0
gx=nd.gaussian_filter(dark,1.2,order=(0,1));gy=nd.gaussian_filter(dark,1.2,order=(1,0))
Jx=nd.gaussian_filter(gx*gx,sg);Jy=nd.gaussian_filter(gy*gy,sg);Jq=nd.gaussian_filter(gx*gy,sg)
th=.5*np.arctan2(2*Jq,Jx-Jy)+np.pi/2; coh=np.hypot(Jx-Jy,2*Jq)/(Jx+Jy+1e-9); coh[Jx+Jy<1e-5]=0
wid=nd.uniform_filter(dark,11)*11*mpp   # metres
near=nd.distance_transform_edt(dark<.4)*mpp
G5=nd.grey_closing(G_,(7,7)) if mpp<1 else nd.grey_closing(G_,(5,5))
pv=nd.binary_dilation(o(M('paved'),(5,5)),iterations=5)
br=((G5-G_)>28)&(R_-G_>22)&(G_-B_>5)&(R_>150)&~pv&(lab!=6)&(lab!=9)
br=nd.binary_dilation(br)
L,n=nd.label(br,np.ones((3,3))); sl=nd.find_objects(L); ext=np.array([max(q.stop-q.start for q in x) for x in sl]); rm=np.ones(n+1,bool); rm[1:]=ext<12/mpp; br&=~rm[L]
np.savez(f'/tmp/gps/r_{c}.npz',lab=lab,marsh=marsh,u407=u407,u409=u409,th=th.astype(np.float16),coh=coh.astype(np.float16),wid=wid.astype(np.float16),near=near.astype(np.float16),br=br,blueline=blue&~marsh&~water,mpp=mpp)
tot=(lab!=9).sum(); print(c,{k:round(100*(lab==v).mean(),1) for k,v in CL.items()},'marsh',round(100*marsh.mean(),1),'u407',round(100*u407.mean(),1),'u409',round(100*u409.mean(),1),'brown',round(100*br.mean(),1))
col=np.array([(255,255,255),(200,230,180),(120,190,110),(0,110,50),(250,187,84),(255,220,170),(150,140,50),(0,120,220),(230,170,130),(180,180,180)],np.uint8)
v=col[lab]; v[marsh]=(120,210,240); v[u407]=(180,120,220); v[u409]=(110,40,160); v[(near<2)]=(0,0,0); v[br]=(190,105,40)
Image.fromarray(np.concatenate([v[h//2-250:h//2+250,w//2-300:w//2+300],a[h//2-250:h//2+250,w//2-300:w//2+300].astype(np.uint8)],1)).save(f'/tmp/gps/c_{c}.png')
