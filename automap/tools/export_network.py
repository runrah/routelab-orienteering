import sys,json,numpy as np,torch
sys.path.insert(0,sys.argv[1])
from automap.ml import unet
from automap.ml.models import DEFAULT_DIR
m,cfg=unet.load_model(DEFAULT_DIR/'unet.pt',torch.device('cpu'))
print(cfg)
class W(torch.nn.Module):
    def __init__(s,m): super().__init__(); s.m=m
    def forward(s,x):
        v,k=s.m(x); return torch.cat([torch.softmax(v,1),torch.sigmoid(k)],1)
x=torch.randn(1,len(cfg['channels']),512,512)
for mod in m.modules():
    if isinstance(mod,torch.nn.SiLU): mod.inplace=False
torch.onnx.export(W(m),(x,),sys.argv[2]+'/unet32.onnx',input_names=['x'],output_names=['p'],opset_version=17,dynamo=False)
import onnx,collections
g=onnx.load(sys.argv[2]+'/unet32.onnx'); print(collections.Counter(n.op_type for n in g.graph.node))
# half-size weights: stored as float16 with a Cast back to float32
from onnx import numpy_helper as nh,helper
new=[];casts=[]
for t in g.graph.initializer:
    a=nh.to_array(t)
    if a.dtype==np.float32 and a.size>1000:
        new.append(nh.from_array(a.astype(np.float16),t.name+'_h')); casts.append(helper.make_node('Cast',[t.name+'_h'],[t.name],to=1))
    else: new.append(t)
del g.graph.initializer[:]; g.graph.initializer.extend(new)
nodes=list(g.graph.node); del g.graph.node[:]; g.graph.node.extend(casts+nodes)
g.producer_name='';onnx.save(g,sys.argv[2]+'/unet.onnx')
import onnxruntime as ort,time
a=W(m)(x).detach().numpy()
for f in ('unet32','unet'):
    s=ort.InferenceSession(sys.argv[2]+f'/{f}.onnx'); t=time.time(); b=s.run(None,{'x':x.numpy()})[0]; print(f,abs(a-b).max(),abs(a-b).mean(),time.time()-t)
json.dump({k:cfg[k] for k in ('channels','marks','n_veg','base','res')},open(sys.argv[2]+'/unet.json','w'))
