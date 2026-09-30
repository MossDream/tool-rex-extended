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
const { webcrypto } = require('node:crypto');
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
      window.TextEncoder = TextEncoder; Object.defineProperty(window.crypto, 'subtle', { value: webcrypto.subtle });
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
  assert.equal($('tab-search').textContent, '工具检索');
  assert.equal($('search-button').textContent, '检索↗');
  assert(!/·/.test($('dataset-label').textContent), 'data summary uses prose, not label chains');
  assert(document.querySelector('#raw-results .result-metrics').textContent.includes('召回率'));
  assert($('metric-definitions').textContent.includes('NDCG@k'), 'precise definitions stay in the optional explanation');
  assert.equal(document.querySelectorAll('#raw-results .result-card').length, 5);
  assert(document.querySelector('#rank-flow svg'));
  assert(document.querySelectorAll('.flow-path').length >= 5);
  assert(document.querySelectorAll('.query-preset').length >= 2);
  assert(document.querySelector('.evidence-details'), 'lexical evidence disclosure exists');
  for (const selector of ['#rank-flow-section', '#per-query-section', '#ablation-section', '.run-record', '.evidence-details']) {
    const details = document.querySelector(selector); assert.equal(details.tagName, 'DETAILS'); assert(!details.open, `${selector} is optional and collapsed`);
  }
  assert.equal(document.querySelectorAll('.eyebrow').length, 0, 'no repeated label overlines');
  assert.equal(document.querySelector('#raw-results .result-name-wrap .result-id'), null, 'technical IDs stay in optional details');
  assert(document.querySelector('#raw-results .evidence-details .result-id'));
  assert(document.querySelector('#raw-results .evidence-details .result-footer'));
  assert.equal($('tab-evaluate').textContent, '检索评估');
  assert.equal($('tab-profiles').textContent, '工具目录');
  assert.deepEqual([...document.querySelectorAll('.result-column-header h3')].map(node => node.textContent), ['原始文档', '扩展文档']);
  assert(!/看看|试试|好不好|只读原文|补充说明后/.test(fs.readFileSync(path.join(root, 'static/index.html'), 'utf8') + fs.readFileSync(path.join(root, 'static/app.js'), 'utf8')), 'UI uses conventional platform terminology');
  $('rank-flow-section').open = true; assert(document.querySelector('#rank-flow svg')); $('rank-flow-section').open = false;

  assert($('query-input').readOnly, 'query original is read-only and copyable');
  assert.equal($('example-select').options.length, queries.queries.length, 'every option is an actual query');
  assert([...$('example-select').options].every(option => option.value), 'no placeholder option');
  assert.equal($('example-select').value, queries.queries[0].id, 'first actual example is initially selected');
  assert.equal($('query-input').value, queries.queries[0].text);
  assert($('show-translations').checked); assert(!$('query-translation').hidden, 'selected English example has a Chinese reading line');
  const originalQuery = $('query-input').value, translatedQuery = $('query-translation').textContent;
  assert.notEqual(originalQuery, translatedQuery);
  assert($('example-select').selectedOptions[0].textContent.includes(translatedQuery));
  const toolTranslationsExpected = meta.dataset.kind === 'educational' || fs.existsSync(path.join(root, 'static/translations-official.json'));
  if (toolTranslationsExpected) assert(document.querySelector('#raw-results .result-name-translation'), 'tool name has a Chinese second line');
  $('show-translations').checked = false; fire('show-translations', 'change');
  assert($('query-translation').hidden); assert.equal($('query-input').value, originalQuery);
  assert.equal(document.querySelectorAll('#raw-results .translation-text').length, 0);
  assert.equal($('example-select').selectedOptions[0].textContent, originalQuery);
  $('show-translations').checked = true; fire('show-translations', 'change');
  assert.equal($('query-input').value, originalQuery); assert.equal($('query-translation').textContent, translatedQuery);
  fire('export-search'); let bilingualExport = JSON.parse(await downloads.at(-1).blob.text());
  assert.equal(bilingualExport.result.query, originalQuery, 'Chinese reading lines never replace the original query');
  assert.equal(bilingualExport.dataset.fingerprint, meta.dataset.fingerprint, 'display translations never change the dataset identity');
  const sortedQueries = [...queries.queries].sort((a, b) => a.text.length - b.text.length || a.id.localeCompare(b.id));
  const poolSize = Math.min(sortedQueries.length, Math.max(2, Math.ceil(sortedQueries.length / 3)));
  for (const [key, pool] of [['short', sortedQueries.slice(0, poolSize)], ['long', sortedQueries.slice(-poolSize)]]) {
    const seen = new Set(); const button = document.querySelector(`[data-preset="${key}"]`); assert(button && !button.closest('details'));
    for (let index = 0; index < Math.min(4, pool.length + 1); index++) {
      const previous = $('example-select').value; button.click(); await until(() => !$('search-button').disabled, `${key} preset search`);
      assert(pool.some(query => query.id === $('example-select').value));
      if (pool.length > 1) assert.notEqual($('example-select').value, previous, 'repeated clicks select another example');
      seen.add($('example-select').value);
    }
    if (pool.length > 1) assert(seen.size > 1);
  }
  const multi = document.querySelector('[data-preset="multi"]'); assert(multi && !multi.closest('details'), 'multi-tool option remains directly available');
  multi.click(); await until(() => !$('search-button').disabled, 'multi-tool preset');
  assert(queries.queries.find(query => query.id === $('example-select').value).relevant_ids.length > 1);
  const chartDir = process.env.TOOLREX_CHART_EXPORT_DIR;
  if (chartDir) exportSvg(window, '#rank-flow svg', path.join(chartDir, 'toolrex-rank-flow.svg'));
  fire('clear-fields'); await search();
  fire('export-search'); let result = JSON.parse(await downloads.at(-1).blob.text()).result;
  assert.deepEqual(result.fields, []);
  assert.deepEqual(result.raw, result.expanded, 'zero fields must match raw exactly');
  assert.equal(document.querySelectorAll('#field-options input:checked').length, 0);
  const selectedOriginal = queries.queries.find(query => query.id === $('example-select').value).text;
  $('query-input').value = '<img src=x onerror=alert(1)> programmatic mutation'; await search();
  assert.equal($('query-input').value, selectedOriginal, 'search uses only the selected example, even after programmatic text mutation');
  fire('export-search'); result = JSON.parse(await downloads.at(-1).blob.text()).result;
  assert.equal(result.query, selectedOriginal);
  assert.equal(document.querySelectorAll('#search-summary img').length, 0, 'query rendering remains text-only');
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
  // A changed source document must not receive an old display translation.
  const sourceFetch = window.fetch;
  window.fetch = async (url, options) => { const response = await sourceFetch(url, options); if (String(url).startsWith('/api/tool?')) { const data = await response.json(); data.description = 'Source content changed for guard validation'; return { ok: true, status: 200, json: async () => data }; } return response; };
  document.querySelector('.result-name').click(); await until(() => document.querySelector('#dialog-content .detail-section'), 'source guard dialog');
  assert.equal(document.querySelectorAll('#dialog-content .translation-text').length, 0, 'mismatched original text never reuses a translation');
  fire('close-dialog'); window.fetch = sourceFetch;
  fire('dataset-info'); assert.equal($('dialog-title').textContent, '数据来源'); assert(!/官方 Tool-REX ·/.test($('dialog-title').textContent)); fire('close-dialog');
  fire('methodology-toggle'); assert(!$('methodology-content').hidden);
  document.querySelector('#tab-search').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
  assert.equal($('tab-evaluate').getAttribute('aria-selected'), 'true');
  // Network errors remain recoverable without exposing custom-query editing.
  fire('tab-search'); const originalFetch = window.fetch;
  window.fetch = async (url, options) => { if (url === '/api/search') throw new TypeError('Failed to fetch'); return originalFetch(url, options); };
  fire('search-form', 'submit'); await until(() => !$('search-button').disabled, 'network error response');
  assert($('search-status').classList.contains('error')); assert($('search-status').textContent.includes('无法连接本地服务'));
  window.fetch = originalFetch; await search();
  // Even a response that resolves after cancellation must not overwrite a newer selected example.
  let delayed = false;
  window.fetch = async (url, options) => { const response = await originalFetch(url, options); if (url === '/api/search' && !delayed) { delayed = true; await new Promise(resolve => setTimeout(resolve, 120)); } return response; };
  const oldQuery = queries.queries[0], newQuery = queries.queries[1];
  $('example-select').value = oldQuery.id; fire('example-select', 'change'); fire('search-form', 'submit');
  await new Promise(resolve => setTimeout(resolve, 35));
  $('example-select').value = newQuery.id; fire('example-select', 'change'); fire('search-form', 'submit');
  await until(() => !$('search-button').disabled && $('search-summary').textContent.includes(newQuery.text), 'newest result');
  await new Promise(resolve => setTimeout(resolve, 150));
  assert($('search-summary').textContent.includes(newQuery.text));
  assert(!$('search-summary').textContent.includes(oldQuery.text));
  window.fetch = originalFetch;
  assert.equal(pageErrors.length, 0, pageErrors.map(String).join('\n'));
  process.stdout.write(JSON.stringify({ status: 'PASS', dataset: meta.dataset.id, tools: meta.dataset.tool_count, queries: queries.queries.length, checks: ['real HTTP API and static resources', 'Chinese platform terminology and progressive disclosure', 'evaluated row preserves its configuration', 'initial comparison', 'rank-flow SVG', 'lexical evidence', 'zero-field identity', 'bilingual display and original-query preservation', 'translation source guards', 'cycling short/long and multi-tool presets', 'example-only query selection and safe text', 'Top 20', 'batch and ablation SVG', 'metric selector', 'profile filter and stale-detail clearing', 'full original raw_text', 'tool and source dialogs', 'keyboard tabs', 'error state recovery', 'out-of-order response protection', 'JSON and CSV blobs'], downloads: downloads.map(item => item.name), chart_exports: chartDir || null, browser_layout_verified: false }, null, 2) + '\n');
})().catch(error => { process.stderr.write(error.stack + '\n'); process.exitCode = 1; }).finally(() => { if (dom) dom.window.close(); server.kill('SIGTERM'); });
