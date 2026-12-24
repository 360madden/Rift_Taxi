// Build-time only. Inline a local copy of Three.js, including its MIT
// notice, so playback from file: has no fetch, server or package manager.
const fs = require('node:fs');
const path = require('node:path');
const modules = process.argv[2];
const read = p => fs.readFileSync(p, 'utf8');
const js = require(path.join(modules, 'esbuild')).buildSync({
  entryPoints: [path.join(__dirname, 'player.js')],
  nodePaths: [modules], write: false, bundle: true, minify: true,
  // Keep the two original surface textures in the page. Playback from
  // disk has no path resolution, local server or external requests.
  loader: {'.png': 'dataurl'},
  target: 'es2020', platform: 'browser', format: 'iife',
}).outputFiles[0].text;
const page = read('index.html')
  .replace('__THREE_LICENSE__', () => read(path.join(modules, 'three', 'LICENSE')))
  .replace('__VIEWER__', () => js.replace(/<\/script/gi, '<\\/script'))
  .replace('__CSS__', () => read('style.css'));
process.stdout.write(page);
