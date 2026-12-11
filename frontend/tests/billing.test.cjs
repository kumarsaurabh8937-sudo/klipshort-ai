const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

function load(api = {}, extra = {}) {
  const source = fs.readFileSync(path.join(__dirname, '../lib/billing.ts'), 'utf8');
  const code = ts.transpileModule(source, {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
  const exports = {};
  vm.runInNewContext(code, {exports, Promise, Error, require: () => ({api}), ...extra});
  return exports;
}

test('checkout asks server for a pack and sends no browser amount or credit grant', async () => {
  let request;
  const billing = load({post: async (url, body) => {request = {url, body}; return {data: {order_id: 'order_test'}};}});
  await billing.createPaymentOrder('starter');
  assert.equal(request.url, '/billing/orders');
  assert.deepEqual(Object.keys(request.body), ['pack_id']);
  assert.equal(request.body.pack_id, 'starter');
});

test('checkout callback is sent to server verification and status recovery is authenticated API', async () => {
  let request, checked;
  const billing = load({post: async (url, body) => {request = {url, body}; return {data: {status: 'paid'}};},
    get: async (url) => {checked = url; return {data: {status: 'pending'}};}});
  const result = await billing.verifyPayment({razorpay_order_id: 'order_a', razorpay_payment_id: 'pay_a', razorpay_signature: 'signature'});
  assert.equal(request.url, '/billing/verify');
  assert.equal(request.body.order_id, 'order_a');
  assert.equal(request.body.signature, 'signature');
  assert.equal(result.status, 'paid');
  await billing.checkPayment('order example');
  assert.equal(checked, '/billing/orders/order%20example');
});

test('concurrent checkout attempts load one provider script and resolve only after SDK exists', async () => {
  const scripts = [];
  const browser = {setTimeout: () => 1, clearTimeout() {}};
  const billing = load({}, {window: browser, document: {createElement: () => ({remove() {}}), head: {appendChild: script => scripts.push(script)}}});
  const first = billing.loadCheckout();
  const second = billing.loadCheckout();
  assert.equal(scripts.length, 1);
  assert.equal(scripts[0].src, 'https://checkout.razorpay.com/v1/checkout.js');
  browser.Razorpay = function () {};
  scripts[0].onload();
  await Promise.all([first, second]);
});

test('failed checkout script can be retried without creating a stuck promise', async () => {
  const scripts = [];
  const browser = {setTimeout: () => 1, clearTimeout() {}};
  const billing = load({}, {window: browser, document: {createElement: () => ({remove() {}}), head: {appendChild: script => scripts.push(script)}}});
  const failed = billing.loadCheckout(); scripts[0].onerror();
  await assert.rejects(failed, /could not load/);
  const retry = billing.loadCheckout();
  assert.equal(scripts.length, 2);
  browser.Razorpay = function () {};
  scripts[1].onload(); await retry;
});
