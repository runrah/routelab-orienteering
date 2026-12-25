// Worker: runs AutOmap's neural network on one square at a time with ONNX Runtime.
// On the graphics card when `gpu` is asked for and works, else on one processor core; several workers share the work then.
import * as ort from './ort.webgpu.min.mjs'

const here = f => new URL(f, import.meta.url).href
ort.env.wasm.numThreads = 1
ort.env.wasm.wasmPaths = { mjs: here('./ort-wasm-simd-threaded.asyncify.mjs'), wasm: here('./ort-wasm-simd-threaded.asyncify.wasm') }
let session, side = 512

const run = async x => {
  const t = new ort.Tensor('float32', x, [1, x.length / side / side, side, side])
  const out = await session.run({ x: t })
  const p = await out.p.getData()
  t.dispose(); out.p.dispose()
  return p
}
const ops = {
  async start({ model, gpu }) {
    if (gpu && !(self.navigator.gpu && await self.navigator.gpu.requestAdapter().catch(() => null))) throw new Error('no graphics card')
    session = await ort.InferenceSession.create(model, { executionProviders: [gpu ? 'webgpu' : 'wasm'] })
  },
  run: ({ x }) => run(new Float32Array(x)),
}
let turn = Promise.resolve()
self.onmessage = e => {
  const m = e.data
  turn = turn.then(async () => {
    try { const r = await ops[m.op](m); self.postMessage({ id: m.id, r }, r ? [r.buffer] : []) }
    catch (err) { self.postMessage({ id: m.id, err: String(err && err.message || err) }) }
  })
}
