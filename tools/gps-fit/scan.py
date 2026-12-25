import json,sys,subprocess
from concurrent.futures import ThreadPoolExecutor
def g(i):
    r=subprocess.run(['curl','-sS','-m','40','--retry','2','-w','\n%{http_code}',f'https://o-track.dk/api/v1/courses/{i}/params_file.json'],capture_output=True,text=True).stdout
    b,_,c=r.rpartition('\n')
    if c!='200': return i,c,None
    open(f'/tmp/gps/raw/c{i}.json','w').write(b)
    return i,c,json.loads(b)
ids=[*range(101050,101110),*range(107314,107347),*range(108843,108861)]
with ThreadPoolExecutor(4) as ex:
    for i,c,d in ex.map(g,ids):
        if d: print(i,d['eventName'],'|',d['raceName'],'|',d['eventStartTime'][:10],len(d['parameters'].get('stored-uri',[])))
        else: print(i,c,end='; ')
