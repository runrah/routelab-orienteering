import pickle,glob,json,re,numpy as np
MAPOF=json.load(open('/tmp/gps/mapof.json'))
RACE={'101067':0,'101089':1,'107314':2,'108852':3,'108843':3,'108860':3}; RN=['DS Long','DS Middle','DM Lang','DivMatch']
IV=[2.5,2.5,2.5,5.]
def load():
    rows=[];runners=[]
    for f in sorted(glob.glob('/tmp/gps/f_*.pkl')):
        ev=re.search(r'f_(\d+)_',f)[1]; rc=RACE[ev]
        for o in pickle.load(open(f,'rb')):
            r=len(runners); d=json.load(open(f'/tmp/gps/raw/c{o["course"]}.json')); ok=0
            items=[(m['positionedItems'][0]['positions'][0]['x'],m['positionedItems'][0]['positions'][0]['y']) for m in d['mapItems']]
            for l in o['legs']:
                if l['i']==0 or l['i']>=l['n']-1: continue
                if l['dist']>4*l['straight']+100 or l['dist']<30: continue
                try: a=items[l['s0']-1];b=items[l['s1']-1]
                except IndexError: continue
                if l['s1']!=l['s0']+1: continue
                key=(rc,round(a[0],5),round(a[1],5),round(b[0],5),round(b[1],5))
                c=l['cls']; k=IV[rc]
                rows.append([r,rc,l['T'],l['dist'],*l['path'],*c,l['crT']*k,l['crP']*k,l['uT'],l['dT'],l['uP'],l['dP'],l['side'],l['dens']*k,l['stop'],l['straight'],hash(key)%(1<<52)]);ok+=1
            runners.append(dict(race=rc,course=o['course'],name=d['raceName'],uid=o['uid'],ok=ok))
    A=np.array(rows,float)
    return A,runners
COL=['r','race','T','dist','pw0','pw1','pw2','pw3','pw4','white','lgreen','mgreen','fight','yellow','rough','olive','water','paved','out','marsh','u407','u409','crT','crP','uT','dT','uP','dP','side','dens','stop','straight','leg']
IX={c:i for i,c in enumerate(COL)}
if __name__=='__main__':
    A,R=load(); print(A.shape,len(R))
    for rc in range(4):
        a=A[A[:,1]==rc]; tot=a[:,IX['dist']].sum()
        print(RN[rc],len(a),'legs, km',round(tot/1000),{c:round(100*a[:,IX[c]].sum()/tot,1) for c in COL[4:22]}, 'contour m/km T',round(1000*a[:,IX['crT']].sum()/tot,1),'DEM up+down/km',round(1000*a[:,[IX[x] for x in('uT','dT','uP','dP')]].sum()/tot,1),'pace',round(1000*a[:,2].sum()/tot), 'stop%',round(100*a[:,IX['stop']].sum()/a[:,2].sum(),1))
