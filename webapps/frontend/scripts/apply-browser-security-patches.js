// Apply the reviewed Debian backports to the JavaScript consumed by Webpack.
'use strict';

const {spawnSync} = require('node:child_process');
const {readFileSync} = require('node:fs');
const {dirname, join} = require('node:path');
const {xlts} = require('../package.json');

const versions = {
  angular: '1.8.3',
  'angular-resource': '1.8.3',
  'angular-sanitize': '1.8.3',
  bootstrap: '3.4.1'
};

for (const [name, version] of Object.entries(versions)) {
  const manifestPath = require.resolve(`${name}/package.json`);
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  const xltsGroup = name === 'bootstrap' ? 'bootstrap' : 'angular';
  const xltsName = name === 'bootstrap' ? 'bootstrap' : 'angularjs';
  const xltsSuffix = name.startsWith('angular-') ? `-${name.slice('angular-'.length)}` : '';
  if (
    manifest.name === `@neverendingsupport/${xltsName}` &&
    manifest.version === `${xlts[xltsGroup][name]}${xltsSuffix}`
  ) {
    continue;
  }
  if (manifest.name !== name || manifest.version !== version) {
    throw new Error(`Review the security backport for ${name}@${manifest.version}`);
  }

  const directory = dirname(manifestPath);
  const patch = join(__dirname, 'patches', `${name}.patch`);
  const env = {...process.env, GIT_CEILING_DIRECTORIES: dirname(directory)};
  delete env.GIT_DIR;
  delete env.GIT_WORK_TREE;
  const apply = (...flags) =>
    spawnSync('git', ['apply', '--no-index', ...flags, patch], {
      cwd: directory,
      env,
      encoding: 'utf8'
    });

  if (apply('--reverse', '--check').status === 0) continue;
  const result = apply('--whitespace=nowarn');
  if (result.status !== 0) {
    throw new Error(`Could not apply the ${name} security backport: ${result.error || result.stderr}`);
  }
  console.log(`Applied security backports to ${name}@${version}`);
}
