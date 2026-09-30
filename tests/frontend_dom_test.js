#!/usr/bin/env node
/**
 * Optional, development-only real-API DOM integration test. No app dependency.
 * Install: npm install --prefix /tmp/toolrex-ui-check --cache /tmp/toolrex-npm-cache jsdom@26 --ignore-scripts
 * Run from project root:
 *   NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
 * The runner starts/stops its own local server in the same process namespace.
 * It validates DOM behavior, not browser rendering/layout. Dialog/download/scroll
 * platform APIs are shimmed because jsdom does not implement those browser APIs.
 * Optional chart exports: TOOLREX_CHART_EXPORT_DIR=/tmp (SVG; no screenshot claim).
 */
'use strict';
const { JSDOM, VirtualConsole } = require('jsdom');
const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '..');
const serverArgs = ['-u', 'app.py', '--port', '0'];
if (process.env.TOOLREX_DATASET) serverArgs.push('--dataset', process.env.TOOLREX_DATASET);
const server = spawn(process.env.PYTHON || 'python', serverArgs, { cwd: root, stdio: ['ignore', 'pipe', 'pipe'] });
const pageErrors = [], downloads = [], blobs = new Map();
let serverLog = '', dom;
server.stdout.on('data', chunk => { serverLog += chunk; });
server.stderr.on('data', chunk => { if (!String(chunk).includes('HTTP/1.1')) process.stderr.write(chunk); });
server.on('error', error => pageErrors.push(error));
async function until(predicate, message, timeout = 20000) {
  const start = Date.now();
  while (!predicate()) { if (Date.now() - start > timeout) throw new Error(`Timeout: ${message}`); await new Promise(resolve => setTimeout(resolve, 20)); }
}
function exportSvg(window, selector, filename) {
  const svg = window.document.querySelector(selector).cloneNode(true);
  svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  const viewBox = svg.getAttribute('viewBox').split(' ').map(Number);
  svg.setAttribute('width', viewBox[2]); svg.setAttribute('height', viewBox[3]);
  // Inline computed styles so the standalone chart matches the DOM stylesheet.
  const originalNodes = [...window.document.querySelector(selector).querySelectorAll('*')];
  [...svg.querySelectorAll('*')].forEach((node, index) => {
    const style = window.getComputedStyle(originalNodes[index]);
    for (const property of ['fill', 'stroke', 'stroke-width', 'stroke-dasharray', 'stroke-linecap', 'opacity', 'font-size', 'font-family', 'font-weight']) {
      let value = style.getPropertyValue(property);
      if (value.includes('var(')) value = 'monospace';
      if (value) node.setAttribute(property, value);
    }
  });
  fs.writeFileSync(filename, svg.outerHTML);
}
(async () => {
  await until(() => /http:\/\/127\.0\.0\.1:\d+/.test(serverLog), 'local server startup');
  const base = serverLog.match(/http:\/\/127\.0\.0\.1:\d+/)[0];
  const [meta, queries] = await Promise.all(['/api/meta', '/api/queries'].map(async endpoint => (await fetch(base + endpoint)).json()));
  const console = new VirtualConsole(); console.on('jsdomError', error => pageErrors.push(error));
  dom = await JSDOM.fromURL(base, {
    resources: 'usable', runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: console,
    beforeParse(window) {
      window.fetch = (url, options) => fetch(new URL(url, base), options);
      window.AbortController = AbortController; window.Blob = Blob;
      window.URL.createObjectURL = blob => { const url = `blob:test-${blobs.size}`; blobs.set(url, blob); return url; };
      window.URL.revokeObjectURL = () => {};
      window.HTMLAnchorElement.prototype.click = function () { downloads.push({ name: this.download, blob: blobs.get(this.href) }); };
      window.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
      window.HTMLDialogElement.prototype.close = function () { this.open = false; this.dispatchEvent(new window.Event('close')); };
      window.HTMLElement.prototype.scrollIntoView = function () {};
      window.matchMedia = () => ({ matches: true, addEventListener() {}, removeEventListener() {} });
    }
  });
  const { window } = dom; const document = window.document; const $ = id => document.getElementById(id);
  const fire = (id, type = 'click') => $(id).dispatchEvent(new window.Event(type, { bubbles: true, cancelable: true }));
  const search = async () => { fire('search-form', 'submit'); await until(() => !$('search-button').disabled, 'search completion'); assert(!$('search-status').classList.contains('error'), $('search-status').textContent); };
  await until(() => document.querySelectorAll('#raw-results .result-card').length > 0 && !$('search-button').disabled, 'initial search');
  assert.equal(Number($('tool-count').textContent), meta.dataset.tool_count);
  assert.equal(document.querySelector('.nav-tabs').getAttribute('aria-orientation'), 'horizontal');
  assert.equal(document.querySelectorAll('.sidebar, .query-card, .table-card').length, 0);
  assert.equal(window.getComputedStyle(document.documentElement).getPropertyValue('--paper').trim(), '#f2efe7');
  assert.equal(window.getComputedStyle(document.documentElement).getPropertyValue('--accent').trim(), '#ad3423');
  assert.equal(window.getComputedStyle($('search-button')).borderRadius, '0');
  assert.equal($('tab-search').textContent, '查找工具');
  assert.equal($('search-button').textContent, '看看结果↗');
  assert(!/·/.test($('dataset-label').textContent), 'data summary uses prose, not label chains');
  assert(document.querySelector('#raw-results .result-metrics').textContent.includes('找回多少'));
  assert($('metric-definitions').textContent.includes('NDCG@k'), 'precise definitions stay in the optional explanation');
  assert.equal(document.querySelectorAll('#raw-results .result-card').length, 5);
  assert(document.querySelector('#rank-flow svg'));
  assert(document.querySelectorAll('.flow-path').length >= 5);
  assert(document.querySelectorAll('.query-preset').length >= 2);
  assert(document.querySelector('.evidence-details'), 'lexical evidence disclosure exists');
  const chartDir = process.env.TOOLREX_CHART_EXPORT_DIR;
  if (chartDir) exportSvg(window, '#rank-flow svg', path.join(chartDir, 'toolrex-rank-flow.svg'));
  fire('clear-fields'); await search();
  fire('export-search'); let result = JSON.parse(await downloads.at(-1).blob.text()).result;
  assert.deepEqual(result.fields, []);
  assert.deepEqual(result.raw, result.expanded, 'zero fields must match raw exactly');
  assert.equal(document.querySelectorAll('#field-options input:checked').length, 0);
  $('query-input').value = '<img src=x onerror=alert(1)> totally custom & unjudged'; fire('query-input', 'input'); await search();
  assert.equal(document.querySelectorAll('#search-summary img').length, 0, 'query rendered as text');
  assert(document.querySelector('#raw-results .unjudged'));
  fire('export-search'); result = JSON.parse(await downloads.at(-1).blob.text()).result;
  assert.equal(result.raw.metrics, null); assert.equal(result.expanded.metrics, null);
  $('top-k').value = '20'; fire('top-k', 'change'); await search();
  assert.equal(document.querySelectorAll('#raw-results .result-card').length, Math.min(20, meta.dataset.tool_count));
  $('top-k').value = '5'; fire('top-k', 'change'); fire('select-all-fields');
  fire('tab-evaluate'); fire('evaluate-button');
  await until(() => !$('evaluate-button').disabled && !$('evaluation-content').hidden, 'batch evaluation');
  assert.equal(document.querySelectorAll('#per-query-body tr').length, queries.queries.length);
  assert(document.querySelectorAll('#ablation-chart .ablation-svg-row').length > 0);
  if (chartDir) exportSvg(window, '#ablation-chart svg', path.join(chartDir, 'toolrex-ablation.svg'));
  const ndcgLabel = document.querySelector('#ablation-chart svg').getAttribute('aria-label');
  $('ablation-metric').value = 'recall'; fire('ablation-metric', 'change');
  assert.notEqual(document.querySelector('#ablation-chart svg').getAttribute('aria-label'), ndcgLabel);
  fire('export-evaluation-json'); fire('export-evaluation-csv');
  const csv = await downloads.at(-1).blob.text(); assert(csv.includes('record_type')); assert(csv.includes('ablation'));
  const evaluation = JSON.parse(await downloads.at(-2).blob.text()); assert.equal(evaluation.query_count, queries.queries.length);
  // Opening a result row must preserve the settings that produced that row.
  $('top-k').value = '1'; fire('top-k', 'change'); fire('clear-fields');
  document.querySelector('#per-query-body .table-view').click();
  await until(() => !$('search-button').disabled, 'reopen evaluated question');
  assert.equal($('top-k').value, String(evaluation.k));
  assert.deepEqual([...document.querySelectorAll('#field-options input:checked')].map(input => input.value), evaluation.fields);
  fire('export-search'); result = JSON.parse(await downloads.at(-1).blob.text()).result;
  assert.equal(result.k, evaluation.k); assert.deepEqual(result.fields, evaluation.fields);
  fire('tab-profiles'); await until(() => document.querySelectorAll('.profile-item').length === meta.dataset.tool_count && document.querySelector('#profile-detail .tool-detail-heading'), 'profile load');
  assert(document.querySelector('.raw-document'), 'full raw input document is inspectable');
  $('profile-search').value = 'zzzzdoesnotexist'; fire('profile-search', 'input');
  await until(() => $('profile-result-count').textContent === '0 项', 'empty profile search');
  assert.equal(document.querySelectorAll('.profile-item').length, 0);
  assert(!$('profile-detail').querySelector('.tool-detail-heading'), 'stale profile cleared');
  fire('tab-search'); document.querySelector('.result-name').click();
  await until(() => document.querySelector('#dialog-content .detail-section'), 'tool detail dialog'); assert($('detail-dialog').open);
  fire('close-dialog'); assert(!$('detail-dialog').open);
  fire('dataset-info'); assert($('dialog-title').textContent); fire('close-dialog');
  fire('methodology-toggle'); assert(!$('methodology-content').hidden);
  document.querySelector('#tab-search').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
  assert.equal($('tab-evaluate').getAttribute('aria-selected'), 'true');
  // Deliberately issue an invalid query to check user-facing error recovery.
  fire('tab-search'); $('query-input').value = '!!!'; fire('query-input', 'input'); fire('search-form', 'submit');
  await until(() => !$('search-button').disabled, 'error response');
  assert($('search-status').classList.contains('error')); assert($('search-status').textContent.includes('检索失败'));
  // Even a response that resolves after cancellation must not overwrite a newer query.
  const originalFetch = window.fetch; let delayed = false;
  window.fetch = async (url, options) => { const response = await originalFetch(url, options); if (url === '/api/search' && !delayed) { delayed = true; await new Promise(resolve => setTimeout(resolve, 120)); } return response; };
  $('query-input').value = 'old query response'; fire('query-input', 'input'); fire('search-form', 'submit');
  await new Promise(resolve => setTimeout(resolve, 35));
  $('query-input').value = 'new query response'; fire('query-input', 'input'); fire('search-form', 'submit');
  await until(() => !$('search-button').disabled && $('search-summary').textContent.includes('new query response'), 'newest result');
  await new Promise(resolve => setTimeout(resolve, 150));
  assert($('search-summary').textContent.includes('new query response'));
  assert(!$('search-summary').textContent.includes('old query response'));
  window.fetch = originalFetch;
  assert.equal(pageErrors.length, 0, pageErrors.map(String).join('\n'));
  process.stdout.write(JSON.stringify({ status: 'PASS', dataset: meta.dataset.id, tools: meta.dataset.tool_count, queries: queries.queries.length, checks: ['real HTTP API and static resources', 'editorial layout semantics and plain labels', 'evaluated row preserves its configuration', 'initial comparison', 'rank-flow SVG', 'lexical evidence', 'zero-field identity', 'unjudged metrics and XSS-safe text', 'Top 20', 'batch and ablation SVG', 'metric selector', 'profile filter and stale-detail clearing', 'full original raw_text', 'tool and source dialogs', 'keyboard tabs', 'error state recovery', 'out-of-order response protection', 'JSON and CSV blobs'], downloads: downloads.map(item => item.name), chart_exports: chartDir || null, browser_layout_verified: false }, null, 2) + '\n');
})().catch(error => { process.stderr.write(error.stack + '\n'); process.exitCode = 1; }).finally(() => { if (dom) dom.window.close(); server.kill('SIGTERM'); });
