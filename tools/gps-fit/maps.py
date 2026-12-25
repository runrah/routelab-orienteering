import json,glob,re,subprocess
from concurrent.futures import ThreadPoolExecutor
seen={};out={}
for f in sorted(glob.glob('/tmp/gps/raw/c*.json')):
    d=json.load(open(f)); c=re.search(r'c(\d+)',f)[1]
    m=[x for x in d['maps'] if x['type']=='PNG']
    if not m or not d['parameters'].get('stored-uri'): continue
    m=m[0]; k=(d['eventName'],tuple(m['corners'].values()),m['width'],m['height'])
    if k not in seen: seen[k]=(c,m)
    out[c]=seen[k][0]
json.dump(out,open('/tmp/gps/mapof.json','w'))
def g(v):
    c,m=v
    return c,m['width'],m['height'],subprocess.run(['curl','-sSf','-m','50',m['location'],'-o',f'/tmp/gps/map/{c}.png']).returncode
with ThreadPoolExecutor(6) as ex:
    for r in ex.map(g,seen.values()): print(r)
