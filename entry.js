import { Buffer } from 'buffer'
window.Buffer = Buffer
const { readOcad, ocadToSvg, ocadToGeoJson } = require('ocad2geojson')
window.WCD = { readOcad, ocadToSvg, ocadToGeoJson, Buffer }
