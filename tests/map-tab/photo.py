import sys,numpy as np
from PIL import Image,ImageDraw,ImageFilter
src,out,mode=sys.argv[1:4]
im=Image.open(src).convert('RGB');w,h=im.size;d=ImageDraw.Draw(im);k=w/297 # px/mm landscape A4
for x,y in [(60,50),(230,60),(150,105),(70,160),(240,150)]: d.ellipse([x*k-1*k,y*k-1*k,x*k+1*k,y*k+1*k],fill=(205,25,45))
d.line([(100*k,120*k),(130*k,140*k),(160*k,130*k),(200*k,140*k)],fill=(205,25,45),width=int(.6*k))
if mode=='scan': im.rotate(180.8,expand=True,fillcolor=(250,250,250),resample=3).save(out,quality=85);sys.exit()
W,H=(3000,4000);dst={'photo':[(500,3300),(420,520),(2600,300),(2700,3560)]}[mode] # turned a quarter, seen at an angle
def H8(a,b):
    A=[];B=[]
    for (x,y),(u,v) in zip(a,b):A+=[[x,y,1,0,0,0,-u*x,-u*y],[0,0,0,x,y,1,-v*x,-v*y]];B+=[u,v]
    return np.linalg.solve(np.array(A,float),np.array(B,float))
c=H8(dst,[(0,0),(w,0),(w,h),(0,h)])
page=im.transform((W,H),Image.PERSPECTIVE,tuple(c),3,fillcolor=None);m=Image.new('L',(w,h),255).transform((W,H),Image.PERSPECTIVE,tuple(c),0)
rng=np.random.default_rng(1);tab=Image.fromarray((rng.normal(0,1,(H//8,W//8,1))*10+np.array([95,70,50])).clip(0,255).astype('uint8')).resize((W,H))
tab.paste(page,(0,0),m);tab=tab.filter(ImageFilter.GaussianBlur(1.5))
L=Image.fromarray((np.add.outer(np.linspace(0,1,200),np.linspace(0,1,150))/2*110+130).astype('uint8')).resize((W,H))
from PIL import ImageChops
ImageChops.multiply(tab,Image.merge('RGB',[L,L,L])).save(out,quality=80)
