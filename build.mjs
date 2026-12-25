// Bundles entry.js and puts it in app.src.html in place of /*BUNDLE*/. Writes
//   dist/index.html  the whole app in one file
//   dist/site/       the website: the same app, with a web app manifest, icons, a link to the source and the licences
import { build } from 'esbuild'
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const root = fileURLToPath(new URL('.', import.meta.url))
// Where the website says its source code is. The licence (AGPL) asks for this link: a changed copy must point to its own source.
const SOURCE = process.env.SOURCE_URL || 'https://github.com/runrah/routelab-orienteering'

const out = await build({
  absWorkingDir: root,
  entryPoints: ['entry.js'],
  bundle: true,
  minify: true,
  write: false,
  metafile: true,
  platform: 'browser',
  define: { global: 'window' },
  alias: { fs: './emptyfs.js' },
  logLevel: 'warning',
})
const bundle = out.outputFiles[0].text.replaceAll('</script', '<\\/script')
const src = readFileSync(root + 'app.src.html', 'utf8')
const once = (text, from, to) => {
  if (text.split(from).length !== 2) throw new Error('app.src.html must contain this exactly once: ' + from)
  return text.replace(from, () => to)
}
const app = once(src, '/*BUNDLE*/', bundle)
mkdirSync(root + 'dist', { recursive: true })
writeFileSync(root + 'dist/index.html', app)
console.log('dist/index.html written')

// ---- website ----
const attr = s => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c])
let page = once(app, '<title>RouteLab</title>', `<title>RouteLab</title>
<meta name="description" content="Free orienteering course setting and route choice analysis for Condes, OCAD and OpenOrienteering Mapper files. Runs in your browser.">
<meta name="theme-color" content="#0f3d33">
<link rel="manifest" href="manifest.webmanifest">
<link rel="apple-touch-icon" href="icon-180.png">`)
page = once(page, '<script type="application/json" id="claude-artifacts-manifest">{"permissions":["full-access"]}</script>\n', '')
page = once(page, 'Everything runs on your device. The file is never uploaded.</p>', `Everything runs on your device. The file is never uploaded.</p>
  <p style="font-size:12px">Free and <a href="${attr(SOURCE)}" style="color:inherit">open source</a> · <a href="licences.txt" style="color:inherit">licences</a></p>`)
rmSync(root + 'dist/site', { recursive: true, force: true })
cpSync(root + 'site', root + 'dist/site', { recursive: true })
writeFileSync(root + 'dist/site/index.html', page)

// The licence of RouteLab and of every package that ended up in the bundle
const pkgs = new Set()
for (const f of Object.keys(out.metafile.outputs).flatMap(o => Object.keys(out.metafile.outputs[o].inputs))) {
  const m = /^(.*node_modules\/(?:@[^/]+\/)?[^/]+)\//.exec(f)
  if (m) pkgs.add(m[1])
}
const parts = [`RouteLab
Source code: ${SOURCE}
Licence: GNU Affero General Public License, version 3 or later (full text at the end).

Control descriptions follow the International Specification for Control Descriptions 2024,
(c) International Orienteering Federation, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Names are partly shortened.
https://orienteering.sport/iof/rules/control-descriptions/

The drawings of the symbols come from Purple Pen (https://purplepen.golde.org/), through the npm package
svg-control-descriptions, under this licence:

${readFileSync(root + 'third-party/purple-pen.md', 'utf8').trim()}

${readFileSync(root + 'third-party/mapper-symbols.md', 'utf8').trim()}

RouteLab contains the packages below.`]
for (const dir of [...pkgs].sort()) {
  const p = JSON.parse(readFileSync(root + dir + '/package.json', 'utf8'))
  const file = readdirSync(root + dir).find(n => /^licen[cs]e/i.test(n))
  const lic = typeof p.license === 'string' ? p.license : JSON.stringify(p.license || p.licenses || 'unknown')
  const text = lic.startsWith('AGPL') ? 'Full text at the end.' : file ? readFileSync(root + dir + '/' + file, 'utf8').trim() : '(no licence file in the package)'
  parts.push(`${p.name} ${p.version}\nLicence: ${lic}\n\n${text}`)
}
parts.push(readFileSync(root + 'LICENSE', 'utf8').trim())
writeFileSync(root + 'dist/site/licences.txt', parts.join('\n\n' + '='.repeat(80) + '\n\n') + '\n')
if (!existsSync(root + 'dist/site/manifest.webmanifest')) throw new Error('site/manifest.webmanifest is missing')
console.log(`dist/site written (${pkgs.size} packages in licences.txt)`)
