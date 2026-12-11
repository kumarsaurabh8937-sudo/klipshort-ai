const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

function load(filename, context = {}) {
  const source = fs.readFileSync(path.join(__dirname, '..', filename), 'utf8');
  const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS, esModuleInterop: true}}).outputText;
  const exports = {};
  vm.runInNewContext(code, {exports, require, Date, ...context});
  return exports;
}

test('preview renews before expiry and safely handles expired/older responses', () => {
  const {previewRefreshDelay} = load('lib/media.ts');
  const now = Date.parse('2026-12-05T00:00:00Z');
  assert.equal(previewRefreshDelay('2026-12-05T00:10:00Z', now), 9 * 60_000);
  assert.equal(previewRefreshDelay('2026-12-04T23:59:00Z', now), 15_000);
  assert.equal(previewRefreshDelay(null, now), 30 * 60_000);
  assert.equal(previewRefreshDelay('invalid', now), 30 * 60_000);
});

test('download fetches authenticated API bytes and saves a blob instead of navigating to a stored R2 URL', async () => {
  let calledPath, calledOptions, clicked = false, removed = false, revoked = false;
  const blob = {type: 'video/mp4'};
  const link = {click() {clicked = true;}, remove() {removed = true;}};
  const client = {
    interceptors: {request: {use() {}}, response: {use() {}}},
    async get(url, options) {calledPath = url; calledOptions = options; return {data: blob};},
  };
  const api = load('lib/api.ts', {
    process: {env: {}},
    require: (name) => name === 'axios' ? {create: () => client} : {auth: null},
    URL: {createObjectURL(value) {assert.equal(value, blob); return 'blob:short';}, revokeObjectURL() {revoked = true;}},
    document: {createElement() {return link;}, body: {appendChild() {}}},
    window: {setTimeout(callback) {callback();}},
  });
  await api.downloadJob('job example');
  assert.equal(calledPath, '/jobs/job%20example/download');
  assert.equal(calledOptions.responseType, 'blob');
  assert.equal(calledOptions.params.clip_index, 1);
  assert.equal(link.href, 'blob:short');
  assert.equal(link.target, undefined);
  assert.ok(clicked && removed && revoked);
  await api.downloadJob('job example', 3);
  assert.equal(calledOptions.params.clip_index, 3);
  assert.equal(link.download, 'klipshort-job example-short-3.mp4');
});
