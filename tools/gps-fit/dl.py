import json,glob,os,subprocess,re
from concurrent.futures import ThreadPoolExecutor
jobs=[];seen={}
for f in sorted(glob.glob('/tmp/gps/raw/c*.json')):
    d=json.load(open(f)); c=re.search(r'c(\d+)',f)[1]
    for u in d['parameters'].get('stored-uri',[]):
        a=re.search(r'activities/(\d+)/',u)[1]; jobs.append((u,f'/tmp/gps/trk/{c}_{a}.json'))
def g(j):
    u,o=j
    if os.path.exists(o) and os.path.getsize(o)>100: return 0
    r=subprocess.run(['curl','-sSf','-m','50','--retry','2',u,'-o',o]); return r.returncode
with ThreadPoolExecutor(8) as ex: r=list(ex.map(g,jobs))
print(len(jobs),'fail',sum(x!=0 for x in r))
