# Make a 2 m terrain model (GeoTIFF, EPSG:25832) from Danish PUNKTSKY LAZ tiles: mean height of ground points (class 2)
# per cell, gaps filled from neighbours. usage: python3 -I laz2dtm.py out.tif tile1.laz tile2.laz ...
import sys,numpy as np,laspy,rasterio
from rasterio.transform import from_origin
from scipy import ndimage
out=sys.argv[1];files=sys.argv[2:];cs=2.0
def tile_xy(f):
    import re;m=re.search(r'_(\d{4})_(\d{3})\.la[sz]$',f);return int(m.group(2))*1000,int(m.group(1))*1000
xs=[tile_xy(f) for f in files]
E0=min(x for x,_ in xs);N0=min(y for _,y in xs);E1=max(x for x,_ in xs)+1000;N1=max(y for _,y in xs)+1000
nx=int((E1-E0)/cs);ny=int((N1-N0)/cs)
S=np.zeros(ny*nx);C=np.zeros(ny*nx)
for f in files:
    with laspy.open(f) as r:
        for pts in r.chunk_iterator(5_000_000):
            g=pts.classification==2
            x=np.asarray(pts.x)[g];y=np.asarray(pts.y)[g];z=np.asarray(pts.z)[g]
            i=((x-E0)/cs).astype(int);j=((N1-y)/cs).astype(int);ok=(i>=0)&(i<nx)&(j>=0)&(j<ny)
            k=j[ok]*nx+i[ok];np.add.at(S,k,z[ok]);np.add.at(C,k,1)
    print(f,int(C.sum()),flush=True)
Z=np.full(ny*nx,np.nan,np.float32);m=C>0;Z[m]=S[m]/C[m];Z=Z.reshape(ny,nx)
# fill small gaps (under buildings, water) with the nearest ground value, but leave large empty areas (sea, missing tiles) empty
miss=np.isnan(Z);d,idx=ndimage.distance_transform_edt(miss,return_indices=True)
F=Z[idx[0],idx[1]];F[d*cs>40]=np.nan;F=np.round(F*100)/100
with rasterio.open(out,'w',driver='GTiff',width=nx,height=ny,count=1,dtype='float32',crs='EPSG:25832',transform=from_origin(E0,N1,cs,cs),nodata=-9999,compress='deflate',predictor=3,tiled=True,blockxsize=256,blockysize=256) as o:
    o.write(np.where(np.isnan(F),-9999,F).astype(np.float32),1)
print('wrote',out,nx,ny,'filled',int((miss&~np.isnan(F)).sum()),'empty',int(np.isnan(F).sum()))
