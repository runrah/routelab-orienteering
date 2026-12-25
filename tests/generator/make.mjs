// Makes a map from a laser file in the built website and opens it. Run after `npm run build` and `npm run generator`:
//   node tests/generator/make.mjs <file.laz> [phone]
import { createReadStream, existsSync } from 'node:fs'
import { createServer } from 'node:http'
import { extname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const root = fileURLToPath(new URL('../../dist/site', import.meta.url))
const [laz, size] = process.argv.slice(2)
if (!laz) { console.error('usage: node tests/generator/make.mjs <file.laz> [phone]'); process.exit(2) }
const types = { '.html': 'text/html', '.mjs': 'text/javascript', '.wasm': 'application/wasm', '.json': 'application/json' }
const server = createServer((q, r) => {
  const p = join(root, decodeURI(q.url.split('?')[0]).replace(/\/$/, '/index.html'))
  if (!existsSync(p)) { r.writeHead(404); return r.end() }
  r.writeHead(200, { 'content-type': types[extname(p)] || 'application/octet-stream' })
  createReadStream(p).pipe(r)
}).listen(0)
let failed = false
const ok = (name, good, more = '') => { failed ||= !good; console.log(good ? 'ok  ' : 'FAIL', name, more) }
const browser = await chromium.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', args: ['--no-sandbox'] })
try {
  const page = await browser.newPage({ viewport: size === 'phone' ? { width: 390, height: 844 } : { width: 1440, height: 800 } })
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  await page.route(/overpass/, r => r.abort())              // the test sends nothing to other servers
  await page.goto(`http://127.0.0.1:${server.address().port}/`)
  await page.click('#gnNew')
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), page.click('#gnSide button:has-text("Choose files")')])
  await chooser.setFiles(laz)
  await page.waitForFunction(() => window.__gen.s.look && !window.__gen.s.busy, null, { timeout: 120000 })
  ok('terrain drawn, area chosen', await page.evaluate(() => !!window.__gen.s.box))
  await page.click('#gnGo')
  await page.waitForFunction(() => !window.__gen.s.busy, null, { timeout: 600000 })
  const made = await page.evaluate(() => ({ err: window.__gen.s.err, n: window.__gen.s.res?.n, sec: window.__gen.s.res?.sec }))
  ok('map made', !made.err && made.n > 0, JSON.stringify(made))
  await page.click('#gnSide button:has-text("Open the map")')
  await page.waitForFunction(() => window.__mt.MD, null, { timeout: 30000 })
  ok('same objects after opening', await page.evaluate(() => window.__mt.MD.n) === made.n)
  ok('no errors on the page', !errors.length, errors.join(' | '))
} finally { await browser.close(); server.close() }
process.exit(failed ? 1 : 0)
