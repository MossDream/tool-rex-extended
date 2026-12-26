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
const { webcrypto, createHash } = require('node:crypto');
const root = path.resolve(__dirname, '..');
const serverArgs = ['-u', 'app.py', '--port', '0'];
if (process.env.TOOLREX_DATASET) serverArgs.push('--dataset', process.env.TOOLREX_DATASET);
const server = spawn(process.env.PYTHON || 'python', serverArgs, { cwd: root, stdio: ['ignore', 'pipe', 'pipe'] });
const pageErrors = [], downloads = [], searchPayloads = [], blobs = new Map();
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
  const [meta, queries, toolData] = await Promise.all(['/api/meta', '/api/queries', '/api/tools'].map(async endpoint => (await fetch(base + endpoint)).json()));
  const console = new VirtualConsole(); console.on('jsdomError', error => pageErrors.push(error));
  dom = await JSDOM.fromURL(base, {
    resources: 'usable', runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole: console,
    beforeParse(window) {
      window.fetch = (url, options) => {
        if (/^\/api\/search(?:\?|$)/.test(String(url)) && options && options.body) searchPayloads.push(JSON.parse(options.body));
        return fetch(new URL(url, base), options);
      };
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
  assert.equal($('dataset-label'), null, 'dataset name appears only in the selector, not repeated beside it');
  assert.deepEqual([...document.querySelector('.dataset-name').children].map(node => node.tagName), ['LABEL', 'SELECT']);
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
  assert.equal(document.querySelectorAll('#panel-profiles .profile-title h2').length, 0, 'redundant tool-document heading removed');
  assert.equal(document.querySelector('.dataset-note').textContent, '采用 BM25 词项检索。', 'preserve latest user copy');
  assert.equal(document.querySelectorAll('.profile-intro').length, 0, 'preserve user removal of catalog caveat');
  assert.deepEqual([...$('methodology-content').children].filter(node => node.tagName === 'P').map(node => node.textContent), ['扩展文档由原始文档与所选字段组成；未选择字段时，两侧结果相同。'], 'preserve concise user methods copy alongside the newly requested BM25 section');
  assert(document.querySelector('.profile-browser-heading').textContent.startsWith('工具目录'));
  const bm25Text = $('bm25-explanation').textContent;
  for (const phrase of ['U(q)', 'ln[1 + (N − df(t) + 0.5) / (df(t) + 0.5)]', '去重', '包含重复词项']) assert(bm25Text.includes(phrase), phrase);
  assert($('bm25-parameter-values').textContent.includes(`k₁ = ${meta.retriever.k1}`));
  assert($('bm25-parameter-values').textContent.includes(`b = ${meta.retriever.b}`));
  assert.equal(document.querySelectorAll('#ablation-section table').length, 0, 'ablation table replaced by unified chart');
  assert.equal(document.querySelectorAll('#ablation-chart-section .visualization-footnote').length, 0, 'remove only requested long ablation note');
  assert(document.querySelector('#rank-flow-section .visualization-footnote'), 'retain independent ranking explanation');
  assert(!$('ablation-section').textContent.includes('图中以当前配置为基准，下表以原始文档为基准'));
  assert.equal($('tab-profiles').textContent, '工具目录');
  assert.deepEqual([...document.querySelectorAll('.result-column-header h3')].map(node => node.textContent), ['原始文档', '扩展文档']);
  assert(!/看看|试试|好不好|只读原文|补充说明后/.test(fs.readFileSync(path.join(root, 'static/index.html'), 'utf8') + fs.readFileSync(path.join(root, 'static/app.js'), 'utf8')), 'UI uses conventional platform terminology');
  $('rank-flow-section').open = true; assert(document.querySelector('#rank-flow svg')); $('rank-flow-section').open = false;

  assert($('query-input').readOnly, 'query original is read-only and copyable');
  assert.equal($('example-select').options.length, queries.queries.length, 'every option is an actual query');
  assert([...$('example-select').options].every(option => option.value), 'no placeholder option');
  assert.equal($('example-select').value, queries.queries[0].id, 'first actual example is initially selected');
  assert.equal($('query-input').value, queries.queries[0].text);
  const toolById = new Map(toolData.tools.map(tool => [tool.id, tool]));
  const nameMaps = ['demo', 'official'].map(name => JSON.parse(fs.readFileSync(path.join(root, `static/translations-${name}.json`), 'utf8')));
  function assertReferenceTools(query, tools = toolById) {
    const names = [...document.querySelectorAll('#query-judgment .query-reference-tool')];
    assert.equal(document.querySelector('#query-judgment .query-judgment-count').textContent, `已标注 ${query.relevant_ids.length} 个相关工具：`);
    assert.deepEqual(names.map(node => node.dataset.toolId), query.relevant_ids, 'reference answers come from this example’s positive qrels, never Top-K');
    names.forEach(node => {
      const tool = tools.get(node.dataset.toolId); assert(tool);
      const translated = nameMaps.map(map => (map.tools || {})[tool.id]).find(item => item && item.source_name === tool.name && (item.source_description === tool.description || item.source_description_sha256 === createHash('sha256').update(tool.description).digest('hex')));
      const showChinese = $('show-translations').checked && translated && translated.name !== (tool.name || tool.id);
      assert.equal(node.textContent, (tool.name || tool.id) + (showChinese ? `（${translated.name}）` : ''));
      if (showChinese) assert.equal(node.querySelector('.query-reference-translation').lang, 'zh-CN');
    });
    assert.equal(document.querySelectorAll('#query-judgment img, #query-judgment script, #query-judgment .result-card').length, 0);
  }
  for (const query of queries.queries) {
    assert.deepEqual(query.relevant_tools, query.relevant_ids.map(id => Object.fromEntries(['id', 'name', 'description'].map(key => [key, toolById.get(id)[key]]))));
    $('example-select').value = query.id; fire('example-select', 'change'); assertReferenceTools(query);
  }
  $('example-select').value = queries.queries[0].id; fire('example-select', 'change');
  assertReferenceTools(queries.queries[0]);
  assert(document.querySelector('#query-judgment .query-reference-translation'), 'reference answers include available Chinese names');
  assert.equal(window.getComputedStyle(document.querySelector('.query-reference-tool')).overflowWrap, 'anywhere', 'long reference names can wrap');
  assert.equal(window.getComputedStyle($('query-judgment')).minWidth, '0', 'reference list can shrink beside the search control');
  assert($('show-translations').checked); assert(!$('query-translation').hidden, 'selected English example has a Chinese reading line');
  const originalQuery = $('query-input').value, translatedQuery = $('query-translation').textContent;
  assert.notEqual(originalQuery, translatedQuery);
  assert($('example-select').selectedOptions[0].textContent.includes(translatedQuery));
  const toolTranslationsExpected = meta.dataset.kind === 'educational' || fs.existsSync(path.join(root, 'static/translations-official.json'));
  if (toolTranslationsExpected) assert(document.querySelector('#raw-results .result-name-translation'), 'tool name has a Chinese second line');
  assert(document.querySelector('#rank-flow .flow-tool-translation'), 'rank graph includes Chinese name lines');
  const bilingualGraphHeight = Number(document.querySelector('#rank-flow svg').getAttribute('viewBox').split(' ')[3]);
  for (const group of document.querySelectorAll('#rank-flow .flow-tool')) {
    assert(/[\u3400-\u9fff]/.test(group.getAttribute('aria-label')), 'rank graph action is bilingual');
    const chinese = group.querySelector('.flow-tool-translation'); if (!chinese) continue;
    assert.equal(chinese.lang || chinese.getAttribute('lang'), 'zh-CN');
    assert.equal(Number(chinese.getAttribute('y')) - Number(group.querySelector('.flow-tool-label').getAttribute('y')), 16, 'Chinese line is below source name');
  }
  $('show-translations').checked = false; fire('show-translations', 'change');
  assertReferenceTools(queries.queries[0]);
  assert.equal(document.querySelectorAll('#query-judgment .query-reference-translation').length, 0);
  assert($('query-translation').hidden); assert.equal($('query-input').value, originalQuery);
  assert.equal(document.querySelectorAll('#raw-results .translation-text').length, 0);
  assert.equal(document.querySelectorAll('#rank-flow .flow-tool-translation').length, 0);
  assert(Number(document.querySelector('#rank-flow svg').getAttribute('viewBox').split(' ')[3]) < bilingualGraphHeight, 'single-language graph returns to compact rows');
  assert.equal($('example-select').selectedOptions[0].textContent, originalQuery);
  $('show-translations').checked = true; fire('show-translations', 'change');
  assertReferenceTools(queries.queries[0]);
  assert.equal($('query-input').value, originalQuery); assert.equal($('query-translation').textContent, translatedQuery);
  assert(document.querySelector('#rank-flow .flow-tool-translation'), 'toggle restores graph translations');
  // Even a matching ID must not attach a translated graph label to changed source text.
  const graphFetch = window.fetch; let changedGraphId;
  window.fetch = async (url, options) => {
    const response = await graphFetch(url, options);
    if (/^\/api\/search(?:\?|$)/.test(url)) {
      const data = await response.json(); changedGraphId = data.raw.results[0].id;
      for (const variant of [data.raw, data.expanded]) for (const tool of variant.results) if (tool.id === changedGraphId) tool.description += ' changed source';
      return { ok: response.ok, status: response.status, headers: response.headers, json: async () => data };
    }
    return response;
  };
  await search();
  assert.equal(document.querySelector(`#rank-flow [data-tool-id="${changedGraphId}"] .flow-tool-translation`), null, 'graph rejects mismatched source translation');
  window.fetch = graphFetch; await search();
  fire('export-search'); let bilingualExport = JSON.parse(await downloads.at(-1).blob.text());
  assert.equal(bilingualExport.result.query, originalQuery, 'Chinese reading lines never replace the original query');
  assert.equal(bilingualExport.dataset.fingerprint, meta.dataset.fingerprint, 'display translations never change the dataset identity');
  assert.deepEqual(bilingualExport.dataset, meta.dataset, 'all provenance fields remain in JSON exports despite source-dialog simplification');
  const sortedQueries = [...queries.queries].sort((a, b) => a.text.length - b.text.length || a.id.localeCompare(b.id));
  const poolSize = Math.min(sortedQueries.length, Math.max(2, Math.ceil(sortedQueries.length / 3)));
  for (const [key, pool] of [['short', sortedQueries.slice(0, poolSize)], ['long', sortedQueries.slice(-poolSize)]]) {
    const seen = new Set(); const button = document.querySelector(`[data-preset="${key}"]`); assert(button && !button.closest('details'));
    for (let index = 0; index < Math.min(4, pool.length + 1); index++) {
      const previous = $('example-select').value; button.click(); await until(() => !$('search-button').disabled, `${key} preset search`);
      assert(pool.some(query => query.id === $('example-select').value));
      assertReferenceTools(queries.queries.find(query => query.id === $('example-select').value));
      if (pool.length > 1) assert.notEqual($('example-select').value, previous, 'repeated clicks select another example');
      seen.add($('example-select').value);
    }
    if (pool.length > 1) assert(seen.size > 1);
  }
  const multi = document.querySelector('[data-preset="multi"]'); assert(multi && !multi.closest('details'), 'multi-tool option remains directly available');
  multi.click(); await until(() => !$('search-button').disabled, 'multi-tool preset');
  assert(queries.queries.find(query => query.id === $('example-select').value).relevant_ids.length > 1);
  assertReferenceTools(queries.queries.find(query => query.id === $('example-select').value));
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
  assert.equal(document.querySelectorAll('#per-query-body .evaluation-query-translation').length, queries.queries.length, 'every evaluation query has its guarded Chinese counterpart');
  const evaluatedChinese = document.querySelector('#per-query-body .evaluation-query-translation').textContent;
  assert(document.querySelector('#per-query-body .table-view').getAttribute('aria-label').includes(evaluatedChinese));
  $('show-translations').checked = false; fire('show-translations', 'change');
  assert.equal(document.querySelectorAll('#per-query-body .evaluation-query-translation').length, 0);
  $('show-translations').checked = true; fire('show-translations', 'change');
  assert.equal(document.querySelectorAll('#per-query-body .evaluation-query-translation').length, queries.queries.length);
  const queryGuardFetch = window.fetch; let changedEvaluatedId;
  window.fetch = async (url, options) => {
    const response = await queryGuardFetch(url, options);
    if (/^\/api\/evaluate(?:\?|$)/.test(url)) {
      const data = await response.json(); changedEvaluatedId = data.per_query[0].id; data.per_query[0].text += ' changed source';
      return { ok: response.ok, status: response.status, headers: response.headers, json: async () => data };
    }
    return response;
  };
  fire('evaluate-button'); await until(() => !$('evaluate-button').disabled, 'changed evaluation query');
  assert.equal(document.querySelector(`[data-query-id="${changedEvaluatedId}"] .evaluation-query-translation`), null, 'evaluation rejects mismatched query source');
  window.fetch = queryGuardFetch; fire('evaluate-button'); await until(() => !$('evaluate-button').disabled, 'evaluation source restored');
  assert(document.querySelectorAll('#ablation-chart .ablation-svg-row').length > 0);
  if (chartDir) exportSvg(window, '#ablation-chart svg', path.join(chartDir, 'toolrex-ablation.svg'));
  const ndcgLabel = document.querySelector('#ablation-chart svg').getAttribute('aria-label');
  $('ablation-metric').value = 'recall'; fire('ablation-metric', 'change');
  assert.notEqual(document.querySelector('#ablation-chart svg').getAttribute('aria-label'), ndcgLabel);
  fire('export-evaluation-json'); fire('export-evaluation-csv');
  const csv = await downloads.at(-1).blob.text(); assert(csv.includes('record_type')); assert(csv.includes('ablation')); assert(csv.includes('dataset_id')); assert(csv.includes('dataset_fingerprint')); assert(csv.includes(meta.dataset.id)); assert(csv.includes(meta.dataset.fingerprint));
  const evaluation = JSON.parse(await downloads.at(-2).blob.text()); assert.equal(evaluation.query_count, queries.queries.length);
  function assertAblation(reference, metric, snapshot) {
    const isRaw = reference === 'raw'; const baselineName = isRaw ? '原始文档' : '当前配置';
    $('ablation-metric').value = metric; fire('ablation-metric', 'change');
    const radio = isRaw ? 'ablation-baseline-raw' : 'ablation-baseline-current'; $(radio).checked = true; fire(radio, 'change');
    assert.equal(document.querySelectorAll('input[name="ablation-baseline"]:checked').length, 1);
    assert.equal(document.querySelectorAll('#ablation-chart svg').length, 1, 'switching does not duplicate charts');
    assert($('ablation-chart-title').textContent.includes(`相对${baselineName}`));
    assert($('ablation-chart-summary').textContent.includes(`Top ${snapshot.k}`));
    assert(document.querySelector('#ablation-chart svg').getAttribute('aria-label').includes(`相对${baselineName}`));
    const rows = [...document.querySelectorAll('#ablation-chart .ablation-svg-row')]; assert.equal(rows.length, snapshot.ablations.length);
    rows.forEach((row, index) => {
      const variant = snapshot.ablations[index]; const score = variant.metrics[metric]; const baseline = snapshot[reference][metric]; const delta = score - baseline;
      assert.equal(row.dataset.reference, reference); assert.equal(Number(row.dataset.value), score); assert.equal(Number(row.dataset.baseline), baseline);
      assert(Math.abs(Number(row.dataset.delta) - delta) < 1e-12, 'delta equals variant minus chosen saved baseline');
      assert.equal(row.querySelector('.ablation-svg-score').textContent, score.toFixed(3));
      const rounded = Number(delta.toFixed(3)); assert.equal(row.querySelector('.ablation-svg-value').textContent, `${rounded > 0 ? '+' : ''}${rounded.toFixed(3)}`);
      assert(!row.textContent.includes('-0.000')); assert(row.getAttribute('aria-label').includes(`相对${baselineName}`));
      assert(row.querySelector('title').textContent.includes('保留字段')); assert.equal(row.getAttribute('tabindex'), '0');
      for (const metricName of ['召回率', '排序质量（NDCG）', '完整覆盖率']) assert(row.getAttribute('aria-label').includes(metricName), 'all metrics retained for assistive reading');
    });
  }
  for (const [reference, metric] of [['raw', 'recall'], ['expanded', 'ndcg'], ['raw', 'ndcg'], ['expanded', 'completeness'], ['raw', 'completeness'], ['expanded', 'ndcg']]) assertAblation(reference, metric, evaluation);
  // Opening a result row must preserve the settings that produced that row.
  $('top-k').value = '1'; fire('top-k', 'change'); fire('clear-fields');
  assertAblation('raw', 'ndcg', evaluation); assertAblation('expanded', 'ndcg', evaluation); // Edited live controls must not change the evaluated reference.
  document.querySelector('#per-query-body .table-view').click();
  await until(() => !$('search-button').disabled, 'reopen evaluated question');
  assert.equal($('top-k').value, String(evaluation.k));
  assert.deepEqual([...document.querySelectorAll('#field-options input:checked')].map(input => input.value), evaluation.fields);
  fire('export-search'); result = JSON.parse(await downloads.at(-1).blob.text()).result;
  assert.equal(result.k, evaluation.k); assert.deepEqual(result.fields, evaluation.fields);
  fire('tab-profiles'); await until(() => document.querySelectorAll('.profile-item').length === meta.dataset.tool_count && document.querySelector('#profile-detail .tool-detail-heading'), 'profile load');
  assert(document.querySelector('.raw-document'), 'full raw input document is inspectable');
  const maps = ['translations-demo.json', 'translations-official.json'].map(name => JSON.parse(fs.readFileSync(path.join(root, 'static', name), 'utf8')));
  const fieldTool = toolData.tools.find(tool => Object.keys(tool.profile || {}).length === 4 && maps.some(map => map.tools[tool.id] && map.tools[tool.id].profile));
  assert(fieldTool, 'at least one fully translated four-field tool exists');
  const fieldEntry = maps.map(map => map.tools[fieldTool.id]).find(Boolean);
  const fieldButton = [...document.querySelectorAll('.profile-item')].find(button => button.dataset.toolId === fieldTool.id);
  fieldButton.click(); await until(() => document.querySelector('#profile-detail .tool-id')?.textContent === fieldTool.id && document.querySelectorAll('#profile-detail .profile-field-translation').length === 4, 'catalog profile counterparts');
  function assertProfileFields(target, tool, expectedKeys = Object.keys(tool.profile)) {
    const container = $(target);
    const blocks = [...container.querySelectorAll('.profile-field')]; assert.equal(blocks.length, Object.keys(tool.profile).length);
    for (const block of blocks) {
      const key = block.dataset.fieldKey; const translated = block.querySelector('.profile-field-translation');
      if (!expectedKeys.includes(key)) { assert.equal(translated, null, `${key} does not reuse mismatched source translation`); continue; }
      assert(translated, `${key} Chinese counterpart exists`);
      const text = fieldEntry.profile[key]; assert.equal(translated.textContent, Array.isArray(text) ? text.join('、') : text);
      assert.equal(translated.lang, 'zh-CN'); assert.equal(block.lastElementChild, translated, 'Chinese appears beneath original field value');
      const original = tool.profile[key]; const originalText = Array.isArray(original) ? original.join('') : original;
      assert(block.textContent.includes(originalText), 'original field remains present');
    }
  }
  assertProfileFields('profile-detail', fieldTool);
  const expectedCategory = { code: '代码工具', web: '网络工具', customized: '定制工具' }[fieldTool.category] || fieldTool.category;
  assert.equal(document.querySelector('#profile-detail .category-tag').textContent, expectedCategory);
  assert.equal(document.querySelector('#profile-detail .category-tag').title, fieldTool.category);
  $('show-translations').checked = false; fire('show-translations', 'change');
  assert.equal(document.querySelectorAll('#profile-detail .profile-field-translation').length, 0);
  assert.equal(document.querySelector('#profile-detail .category-tag').textContent, fieldTool.category, 'toggle restores source category');
  $('show-translations').checked = true; fire('show-translations', 'change');
  await until(() => document.querySelectorAll('#profile-detail .profile-field-translation').length === 4, 'catalog toggle restores fields'); assertProfileFields('profile-detail', fieldTool);
  fire('clear-fields'); assertProfileFields('profile-detail', fieldTool); fire('select-all-fields'); assertProfileFields('profile-detail', fieldTool);
  async function filterCatalog(text) {
    $('profile-search').value = text; fire('profile-search', 'input');
    await new Promise(resolve => setTimeout(resolve, 240));
    await until(() => !$('profiles-status').classList.contains('busy') && !$('profile-detail').hasAttribute('aria-busy'), 'Chinese catalog filter');
    assert(!$('profiles-status').classList.contains('error'), $('profiles-status').textContent);
  }
  await filterCatalog(fieldEntry.name);
  assert(document.querySelector(`.profile-item[data-tool-id="${fieldTool.id}"]`), 'catalog accepts validated Chinese tool names');
  $('show-translations').checked = false; fire('show-translations', 'change');
  await until(() => !$('profiles-status').classList.contains('busy'), 'catalog display toggle');
  assert(document.querySelector(`.profile-item[data-tool-id="${fieldTool.id}"]`), 'display toggle preserves Chinese catalog filtering');
  $('show-translations').checked = true; fire('show-translations', 'change');
  await until(() => !$('profiles-status').classList.contains('busy'), 'catalog Chinese restored');
  await filterCatalog(fieldEntry.description);
  assert(document.querySelector(`.profile-item[data-tool-id="${fieldTool.id}"]`), 'catalog accepts validated Chinese descriptions');
  const catalogGuardFetch = window.fetch;
  window.fetch = async (url, options) => {
    const response = await catalogGuardFetch(url, options);
    if (/^\/api\/tools(?:\?|$)/.test(url)) {
      const data = await response.json(); data.tools.find(tool => tool.id === fieldTool.id).description += ' changed source';
      return { ok: response.ok, status: response.status, headers: response.headers, json: async () => data };
    }
    return response;
  };
  await filterCatalog(fieldEntry.name);
  assert.equal(document.querySelector(`.profile-item[data-tool-id="${fieldTool.id}"]`), null, 'Chinese catalog search rejects obsolete translated source');
  window.fetch = catalogGuardFetch; await filterCatalog(fieldTool.id);
  assert(document.querySelector(`.profile-item[data-tool-id="${fieldTool.id}"]`), 'original tool ID remains searchable');
  await filterCatalog('');

  // Exercise profile source guards through the real tool-detail request path.
  const profileFetch = window.fetch;
  let detailTool = structuredClone(fieldTool);
  window.fetch = async (url, options) => {
    if (String(url).startsWith('/api/tool?')) return { ok: true, status: 200, headers: new Headers(), json: async () => structuredClone(detailTool) };
    return profileFetch(url, options);
  };
  async function openFieldDialog(tool) {
    detailTool = structuredClone(tool); fire('tab-search'); document.querySelector('.result-name').click();
    await until(() => document.querySelector('#dialog-content .tool-id')?.textContent === tool.id && document.querySelector('#dialog-content .detail-section'), 'profile test dialog');
  }
  await openFieldDialog(fieldTool); assertProfileFields('dialog-content', fieldTool);
  $('show-translations').checked = false; fire('show-translations', 'change');
  await until(() => document.querySelector('#dialog-content .tool-id')?.textContent === fieldTool.id && !document.querySelector('#dialog-content .profile-field-translation'), 'dialog toggle off');
  $('show-translations').checked = true; fire('show-translations', 'change');
  await until(() => document.querySelectorAll('#dialog-content .profile-field-translation').length === 4, 'dialog toggle on'); assertProfileFields('dialog-content', fieldTool); fire('close-dialog');
  for (const key of Object.keys(fieldTool.profile)) {
    const changed = structuredClone(fieldTool); changed.profile[key] = Array.isArray(changed.profile[key]) ? [...changed.profile[key], 'source changed'] : changed.profile[key] + ' source changed';
    await openFieldDialog(changed); assertProfileFields('dialog-content', changed, Object.keys(changed.profile).filter(field => field !== key)); fire('close-dialog');
  }
  const missing = structuredClone(fieldTool); delete missing.profile.when_to_use;
  await openFieldDialog(missing); assertProfileFields('dialog-content', missing); assert(!$('dialog-content').querySelector('[data-field-key="when_to_use"]')); fire('close-dialog');
  const unknown = structuredClone(fieldTool); unknown.id = 'unknown-source-tool';
  await openFieldDialog(unknown); assert.equal(document.querySelectorAll('#dialog-content .translation-text').length, 0, 'unknown source entry keeps originals'); fire('close-dialog');
  const renamed = structuredClone(fieldTool); renamed.name += ' source changed';
  await openFieldDialog(renamed); assert.equal(document.querySelectorAll('#dialog-content .translation-text').length, 0, 'renamed source does not reuse translations'); fire('close-dialog');
  window.fetch = profileFetch;
  fire('tab-profiles');

  $('profile-search').value = 'zzzzdoesnotexist'; fire('profile-search', 'input');
  await until(() => $('profile-result-count').textContent === '0 项', 'empty profile search');
  assert.equal(document.querySelectorAll('.profile-item').length, 0);
  assert(!$('profile-detail').querySelector('.tool-detail-heading'), 'stale profile cleared');
  fire('tab-search'); document.querySelector('.result-name').click();
  await until(() => document.querySelector('#dialog-content .detail-section'), 'tool detail dialog'); assert($('detail-dialog').open);
  fire('close-dialog'); assert(!$('detail-dialog').open);
  // A changed source document must not receive an old display translation.
  const sourceFetch = window.fetch;
  window.fetch = async (url, options) => { const response = await sourceFetch(url, options); if (String(url).startsWith('/api/tool?')) { const data = await response.json(); data.description = 'Source content changed for guard validation'; return { ok: true, status: 200, headers: new Headers(), json: async () => data }; } return response; };
  document.querySelector('.result-name').click(); await until(() => document.querySelector('#dialog-content .detail-section'), 'source guard dialog');
  assert.equal(document.querySelectorAll('#dialog-content .translation-text').length, 0, 'mismatched original text never reuses a translation');
  fire('close-dialog'); window.fetch = sourceFetch;
  fire('dataset-info'); assert.equal($('dialog-title').textContent, '数据来源'); assert(!/官方 Tool-REX ·/.test($('dialog-title').textContent));
  const sourceSections = [...document.querySelectorAll('.dataset-detail > .source-section > h3')].map(node => node.textContent);
  assert.deepEqual(sourceSections, ['数据概况', '导入与使用', '常见问题'], 'source guidance has three clear sections');
  const sourceHelp = document.querySelector('.source-import-guide');
  assert(sourceHelp.textContent.includes('262 个工具和 36 条查询'));
  assert(sourceHelp.textContent.includes('首次导入需要联网'));
  assert(sourceHelp.textContent.includes('完整且兼容'));
  assert(sourceHelp.textContent.includes('否则使用教学样例'));
  assert.deepEqual([...sourceHelp.querySelectorAll('.source-command')].map(node => node.textContent), ['python3 -m pip install pyarrow==25.0.1', 'python3 data/import_official.py', 'python3 app.py']);
  assert.equal(sourceHelp.querySelectorAll('.source-command a, .source-command script').length, 0, 'commands are plain copyable text');
  assert.equal(window.getComputedStyle(sourceHelp.querySelector('.source-command')).whiteSpace, 'pre-wrap', 'commands can wrap within narrow dialogs');
  for (const selector of ['.source-provenance', '.source-refresh-help', '.source-certificate-help']) assert(!document.querySelector(selector).open, `${selector} is collapsed by default`);
  const certificateHelp = document.querySelector('.source-certificate-help');
  for (const text of ['CERTIFICATE_VERIFY_FAILED', 'python.org 安装包', '实际主次版本号', 'Install Certificates.command', '保留 HTTPS 证书校验']) assert(certificateHelp.textContent.includes(text), text);
  assert(document.querySelector('.source-refresh-help').textContent.includes('刷新页面'));
  assert(document.querySelector('.source-refresh-help').textContent.includes('先切换到“原创教学样例”'));
  const certificateLink = certificateHelp.querySelector('a');
  assert.equal(certificateLink.href, 'https://docs.python.org/3/using/mac.html#installation-steps');
  assert.equal(certificateLink.target, '_blank'); assert(certificateLink.rel.includes('noopener')); assert(certificateLink.rel.includes('noreferrer'));
  assert(!sourceHelp.textContent.includes('--full-corpus'));
  const sourceText = $('dialog-content').textContent;
  assert(sourceText.includes(meta.dataset.id)); assert(sourceText.includes(meta.dataset.fingerprint));
  const sourceLabels = [...document.querySelectorAll('.source-provenance dt')].map(node => node.textContent);
  assert.deepEqual(sourceLabels, [['数据标识', meta.dataset.id], ['来源', meta.dataset.source], ['上游提交', meta.dataset.upstream_commit], ['版本', meta.dataset.version], ['数据指纹（SHA-256）', meta.dataset.fingerprint]].filter(([, value]) => value !== undefined && value !== null && value !== '').map(([label]) => label));
  for (const removed of ['处理方式', '查询选取', '候选工具选取', '原始文档基线', '扩展字段异常处理', '使用限制', '许可说明', '官方项目仓库', '任务标识', '来源文件与校验信息', '指标由当前本地数据计算；数据范围与相关性标注以本页记录为准。']) assert(!sourceText.includes(removed), removed);
  assert.equal(document.querySelectorAll('.source-records, .source-record, .source-note').length, 0);
  if (meta.dataset.kind === 'educational') {
    assert(sourceText.includes('原创教学样例')); assert(sourceText.includes('独立编写')); assert(!sourceText.includes('概念与字段名称参考 Tool-REX；工具、描述、扩展字段和查询均为独立编写的教学样例。')); assert(!sourceText.includes('不属于独立留出的科学评测')); assert(!sourceText.includes('未重新分发任何官方数据集记录'));
    assert(!sourceText.includes('Original educational fixture')); assert(!sourceText.includes('Concepts and field names')); assert(!sourceText.includes('Small, designed corpus'));
  } else {
    assert(!sourceText.includes('未找到明确的数据许可')); assert(sourceText.includes(meta.dataset.upstream_commit));
    assert(!sourceText.includes('No explicit dataset license')); assert(!sourceText.includes('Retain original tool'));
    for (const source of meta.dataset.sources || []) {
      assert(!sourceText.includes(source.sha256));
      assert(![...$('dialog-content').querySelectorAll('a')].some(link => link.getAttribute('href') === source.url));
    }
  }
  fire('close-dialog');
  fire('tab-search');
  const methodology = document.querySelector('.methodology');
  assert(!methodology.hidden);
  fire('methodology-toggle'); assert(!$('methodology-content').hidden);
  for (const tab of ['profiles', 'evaluate', 'profiles', 'search']) {
    fire(`tab-${tab}`);
    assert.equal(methodology.hidden, tab === 'profiles');
    assert(!$('methodology-content').hidden, 'tab changes preserve disclosure state');
  }
  $('tab-search').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'End', bubbles: true }));
  assert(methodology.hidden);
  $('tab-profiles').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Home', bubbles: true }));
  assert(!methodology.hidden);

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
  // Re-evaluation edge cases: removing the only selected field, no fields,
  // disabling/re-enabling ablation, and repeated baseline changes.
  fire('tab-evaluate'); $('top-k').value = '5'; fire('top-k', 'change'); fire('clear-fields');
  const firstField = document.querySelector('#field-options input'); firstField.checked = true; firstField.dispatchEvent(new window.Event('change', { bubbles: true }));
  async function evaluateSnapshot() {
    fire('evaluate-button'); await until(() => !$('evaluate-button').disabled, 'edge-case evaluation');
    assert(!$('evaluate-status').classList.contains('error')); fire('export-evaluation-json'); return JSON.parse(await downloads.at(-1).blob.text());
  }
  const singleField = await evaluateSnapshot(); assert.equal(singleField.fields.length, 1);
  assertAblation('expanded', 'ndcg', singleField); assertAblation('raw', 'ndcg', singleField);
  const rowNames = [...document.querySelectorAll('.ablation-svg-label')].map(node => node.textContent);
  assert(rowNames.includes('原始文档')); assert(rowNames.some(name => name.startsWith('移除') && name.includes('仅原始文档')));
  fire('clear-fields'); const noFields = await evaluateSnapshot(); assert.equal(noFields.fields.length, 0);
  assertAblation('expanded', 'ndcg', noFields); assertAblation('raw', 'ndcg', noFields);
  assert([...document.querySelectorAll('.ablation-svg-value')].every(node => node.textContent === '0.000'));
  $('enable-ablation').checked = false; fire('enable-ablation', 'change'); await evaluateSnapshot();
  assert($('ablation-section').hidden); assert($('ablation-chart-section').hidden); assert.equal(document.querySelectorAll('#ablation-chart svg').length, 0);
  $('enable-ablation').checked = true; fire('enable-ablation', 'change'); const restored = await evaluateSnapshot();
  assert(!$('ablation-section').hidden); assertAblation('expanded', 'recall', restored); assertAblation('raw', 'recall', restored);
  // Every selection owns its requests, examples, tools, metrics and exports.
  const catalog = await (await fetch(base + '/api/datasets')).json();
  assert($('dataset-select').querySelector('option[value="demo"]'));
  const datasetMeta = {};
  for (const item of catalog.datasets.filter(item => item.available)) datasetMeta[item.key] = await (await fetch(base + '/api/meta?dataset=' + item.key)).json();
  async function switchDataset(key) {
    $('dataset-select').value = key; fire('dataset-select', 'change');
    assert($('export-search').disabled); assert($('export-evaluation-json').disabled);
    assert($('evaluation-content').hidden); assert.equal($('profile-list').children.length, 0);
    assert.equal(document.querySelectorAll('#query-judgment .query-reference-tool').length, 0, 'switching clears old reference answers immediately');
    await until(() => !$('search-button').disabled && $('search-summary').textContent.length > 0, 'dataset ' + key);
    assert.equal(Number($('tool-count').textContent), datasetMeta[key].dataset.tool_count);
    assert.equal($('example-select').options.length, datasetMeta[key].dataset.query_count);
    assert(!$('global-status').classList.contains('error'), $('global-status').textContent);
    fire('export-search'); const exported = JSON.parse(await downloads.at(-1).blob.text());
    assert.equal(exported.dataset.fingerprint, datasetMeta[key].dataset.fingerprint);
    assert.equal(exported.result.dataset.fingerprint, exported.dataset.fingerprint);
    const selected = (await (await fetch(base + '/api/queries?dataset=' + key)).json()).queries.find(query => query.id === $('example-select').value);
    const tools = new Map((await (await fetch(base + '/api/tools?dataset=' + key)).json()).tools.map(tool => [tool.id, tool]));
    assertReferenceTools(selected, tools);
  }
  await switchDataset('demo');
  if (datasetMeta.pairs) {
    await switchDataset('pairs');
    assert.equal($('example-select').options.length, 32);
    assert.equal($('ablation-metric').options.length, 5);
    $('example-select').value = 'p03a'; fire('example-select', 'change');
    assert.equal($('pair-id').textContent, 'p03a');
    assert(!$('pair-switch').hidden);
    fire('switch-pair-query');
    await until(() => !$('search-button').disabled && $('pair-id').textContent === 'p03b', 'matched conversion request');
    assert.equal(searchPayloads.at(-1).query_id, 'p03b');
    assert($('query-translation').textContent.includes('坐标'));
    $('top-k').value = '5'; fire('top-k', 'change'); fire('select-all-fields');
    fire('tab-evaluate'); const pairs = await evaluateSnapshot();
    const cards = [...document.querySelectorAll('#evaluation-metrics > .metric-card')];
    assert.equal(cards.length, 5);
    for (const [idx, metric, title, expected] of [[3, 'pair_coverage', '成对查询完整覆盖率', 13/16], [4, 'pair_order', '成对查询排序正确率', 11/16]]) {
      const card = cards[idx];
      assert.equal(card.dataset.metric, metric);
      assert.equal(card.querySelector('h3').textContent, title);
      assert.equal(card.querySelector('.metric-main').textContent, expected.toFixed(3));
      assert.match(card.title, /比例。$/);
      assert.doesNotMatch(card.title, /原始|扩展|[0-9]+\/[0-9]+/);
      assert.equal(pairs.expanded[metric], expected);
      assert.equal(pairs.per_query[0].expanded[metric], undefined);
    }
    $('ablation-metric').value = 'pair_order'; fire('ablation-metric', 'change');
    assert($('ablation-chart-summary').textContent.includes('全部候选'));
    assert.equal(document.querySelectorAll('#ablation-chart [data-metric="pair_order"]').length, 6);
    fire('export-evaluation-csv');
    const pairCsv = await downloads.at(-1).blob.text();
    assert(pairCsv.includes('expanded_pair_coverage') && pairCsv.includes('expanded_pair_order'));
    await switchDataset('demo');
    assert($('pair-switch').hidden);
    assert.equal($('ablation-metric').options.length, 3);
    await evaluateSnapshot();
    assert.equal(document.querySelectorAll('#evaluation-metrics > .metric-card').length, 3);
  }
  if (datasetMeta.official) {
    await switchDataset('official');
    await evaluateSnapshot(); fire('export-evaluation-csv');
    const switchedCsv = await downloads.at(-1).blob.text();
    assert(switchedCsv.includes(datasetMeta.official.dataset.id)); assert(switchedCsv.includes(datasetMeta.official.dataset.fingerprint));
    await switchDataset('demo');
    // Deliberately ignore cancellation and hold responses AFTER server completion.
    // A late old retrieval, evaluation or catalog response must remain invisible.
    const release = []; let held = 0;
    window.fetch = async (url, options) => {
      if (/\/api\/(search|evaluate|tools)(?:\?|$)/.test(url) && url.includes('dataset=demo')) {
        const response = await originalFetch(url, { ...options, signal: undefined });
        held++; await new Promise(resolve => release.push(resolve)); return response;
      }
      return originalFetch(url, options);
    };
    fire('search-form', 'submit'); fire('evaluate-button'); fire('tab-profiles');
    await until(() => held === 3, 'old dataset requests held');
    await switchDataset('official');
    await until(() => $('profile-list').children.length > 0 && !$('profile-detail').hasAttribute('aria-busy'), 'new catalog');
    const newCatalog = $('profile-list').textContent;
    release.forEach(resolve => resolve()); await new Promise(resolve => setTimeout(resolve, 150));
    assert.equal($('profile-list').textContent, newCatalog); assert($('evaluation-content').hidden);
    fire('export-search'); assert.equal(JSON.parse(await downloads.at(-1).blob.text()).dataset.fingerprint, datasetMeta.official.dataset.fingerprint);
    window.fetch = originalFetch;
    const releaseDetails = []; let detailsHeld = 0;
    window.fetch = async (url, options) => {
      if (url.startsWith('/api/tool?') && url.includes('dataset=official')) {
        const response = await originalFetch(url, { ...options, signal: undefined });
        detailsHeld++; await new Promise(resolve => releaseDetails.push(resolve)); return response;
      }
      return originalFetch(url, options);
    };
    document.querySelector('.profile-item').click(); document.querySelector('.result-name').click();
    await until(() => detailsHeld === 2, 'old tool detail and dialog held');
    assert($('detail-dialog').open); await switchDataset('demo'); assert(!$('detail-dialog').open);
    await until(() => $('profile-list').children.length > 0 && !$('profiles-status').classList.contains('busy') && !$('profile-detail').hasAttribute('aria-busy'), 'replacement detail');
    const replacementDetail = $('profile-detail').textContent;
    releaseDetails.forEach(resolve => resolve()); await new Promise(resolve => setTimeout(resolve, 150));
    assert.equal($('profile-detail').textContent, replacementDetail); assert(!$('detail-dialog').open);
    assert.equal($('dialog-content').textContent, ''); window.fetch = originalFetch;
    // Hold initialization itself, then make several newer selections.
    let releaseMeta; let metaHeld = false;
    window.fetch = async (url, options) => {
      if (url === '/api/meta?dataset=demo' && !metaHeld) {
        metaHeld = true; const response = await originalFetch(url, { ...options, signal: undefined });
        await new Promise(resolve => { releaseMeta = resolve; }); return response;
      }
      return originalFetch(url, options);
    };
    $('dataset-select').value = 'demo'; fire('dataset-select', 'change');
    await until(() => releaseMeta, 'held initialization');
    await switchDataset('official'); await switchDataset('demo'); await switchDataset('official');
    releaseMeta(); await new Promise(resolve => setTimeout(resolve, 150));
    assert.equal(Number($('tool-count').textContent), datasetMeta.official.dataset.tool_count);
    assert.equal($('dataset-select').value, 'official'); window.fetch = originalFetch;
    // A dataset becoming unavailable is an explicit failure, never demo results
    // under an official label. The other dataset is still selectable.
    window.fetch = async (url, options) => url.startsWith('/api/meta?dataset=official')
      ? new Response(JSON.stringify({ error: '官方数据集未导入' }), { status: 503 }) : originalFetch(url, options);
    $('dataset-select').value = 'official'; fire('dataset-select', 'change');
    await until(() => $('global-status').classList.contains('error'), 'unavailable official');
    assert($('global-status').textContent.includes('官方数据集未导入'));
    assert($('export-search').disabled); assert.equal($('tool-count').textContent, '—');
    window.fetch = originalFetch; await switchDataset('demo');
  }
  // File replacement between metadata and query loading is rejected honestly.
  window.fetch = async (url, options) => {
    const response = await originalFetch(url, options);
    if (url.startsWith('/api/queries?dataset=demo')) return new Response(await response.text(), { status: 200, headers: { 'X-Dataset-Fingerprint': 'changed-during-load' } });
    return response;
  };
  $('dataset-select').value = 'demo'; fire('dataset-select', 'change');
  await until(() => $('global-status').classList.contains('error'), 'mismatched query snapshot rejected');
  assert($('global-status').textContent.includes('数据文件已更新')); assert($('export-search').disabled);
  window.fetch = originalFetch; await switchDataset('demo');
  await until(() => $('profile-list').children.length && !$('profile-detail').hasAttribute('aria-busy') && !$('profiles-status').classList.contains('busy'), 'fingerprint test catalog');
  const beforeMismatchedDetail = $('profile-detail').textContent;
  window.fetch = async (url, options) => {
    const response = await originalFetch(url, options);
    if (url.startsWith('/api/tool?')) return new Response(await response.text(), { status: 200, headers: { 'X-Dataset-Fingerprint': 'changed-during-detail' } });
    return response;
  };
  document.querySelector('.profile-item').click();
  await until(() => $('profiles-status').classList.contains('error'), 'mismatched detail rejected');
  assert($('profiles-status').textContent.includes('数据文件已更新')); assert.equal($('profile-detail').textContent, beforeMismatchedDetail);
  window.fetch = originalFetch;
  // Query reference names are plain display text and use the same source guard
  // as every other Chinese tool-name surface.
  let changedReference;
  window.fetch = async (url, options) => {
    const response = await originalFetch(url, options);
    if (url.startsWith('/api/queries?dataset=demo')) {
      const data = await response.json(); const query = data.queries[0];
      changedReference = { id: query.relevant_ids[0], query: query.text, name: '<img src=x onerror=alert(1)> changed reference' };
      query.relevant_tools[0].name = changedReference.name;
      query.relevant_tools[0].description += ' changed reference source';
      query.relevant_tools.push({ id: 'not-in-positive-qrels', name: 'must stay hidden', description: '' });
      return { ok: response.ok, status: response.status, headers: response.headers, json: async () => data };
    }
    return response;
  };
  $('dataset-select').value = 'demo'; fire('dataset-select', 'change');
  await until(() => !$('search-button').disabled && document.querySelector('#query-judgment .query-reference-tool'), 'reference source guard');
  const changedName = document.querySelector('#query-judgment .query-reference-tool');
  assert.equal(changedName.dataset.toolId, changedReference.id);
  assert.equal(changedName.textContent, changedReference.name);
  assert.equal(changedName.querySelector('.query-reference-translation'), null, 'changed reference source rejects stale Chinese translation');
  assert.equal(document.querySelectorAll('#query-judgment img, #query-judgment script').length, 0, 'reference names are never interpreted as HTML');
  assert(!$('query-judgment').textContent.includes('must stay hidden'), 'only positive relevant_ids select reference tools');
  fire('export-search'); const guardedReferenceResult = JSON.parse(await downloads.at(-1).blob.text()).result;
  assert.equal(guardedReferenceResult.query, changedReference.query, 'reference answers do not enter the retrieval query');
  const referenceBaseline = await (await fetch(base + '/api/search?dataset=demo', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(searchPayloads.at(-1)) })).json();
  assert.deepEqual(guardedReferenceResult.raw, referenceBaseline.raw);
  assert.deepEqual(guardedReferenceResult.expanded, referenceBaseline.expanded);
  window.fetch = originalFetch;
  window.fetch = async (url, options) => url === '/api/datasets'
    ? new Response(JSON.stringify({ ...catalog, datasets: catalog.datasets.map(item => item.key === 'official' ? { ...item, available: false, error: '官方数据集未导入' } : item) }), { status: 200 }) : originalFetch(url, options);
  await switchDataset('demo');
  assert($('dataset-select').querySelector('option[value="official"]').disabled);
  assert.equal($('dataset-availability').textContent, '官方数据集未导入');
  assert(!$('dataset-availability').textContent.includes('导入命令'));
  window.fetch = originalFetch;
  await until(() => !$('profile-detail').hasAttribute('aria-busy') && !$('profiles-status').classList.contains('busy'), 'final catalog settled');
  assert(searchPayloads.length > 0);
  for (const payload of searchPayloads) assert.deepEqual(Object.keys(payload).sort(), ['fields', 'k', 'query', 'query_id'], 'reference descriptors never enter retrieval request payloads');
  assert.equal(pageErrors.length, 0, pageErrors.map(String).join('\n'));
  process.stdout.write(JSON.stringify({ status: 'PASS', dataset: meta.dataset.id, tools: meta.dataset.tool_count, queries: queries.queries.length, checks: ['real HTTP API and static resources', 'Chinese platform terminology and progressive disclosure', 'evaluated row preserves its configuration', 'initial comparison', 'rank-flow SVG', 'lexical evidence', 'zero-field identity', 'bilingual display and original-query preservation', 'translation source guards', 'all expanded-field counterparts', 'catalog and modal toggle/rerender', 'per-field hash and missing-source guards', 'unknown translation fallback', 'preserved remote copy and scoped note removal', 'cycling short/long and multi-tool presets', 'example-only query selection and safe text', 'Top 20', 'batch and ablation SVG', 'metric selector and baseline roundtrips', 'saved-snapshot deltas and visible scores', 'single/no-field and disabled ablation', 'simplified source provenance with unchanged exports', 'implementation-matched BM25 explanation', 'profile filter and stale-detail clearing', 'full original raw_text', 'tool and source dialogs', 'keyboard tabs', 'catalog hides methodology and preserves disclosure state', 'error state recovery', 'out-of-order response protection', 'JSON and CSV blobs', 'live dataset roundtrips and fingerprint-correct exports', 'pending retrieval evaluation tools details and dialog invalidation', 'rapid initialization races', 'unavailable dataset and teaching fallback', 'reimport metadata query and detail fingerprint guards', 'bilingual rank graph labels and geometry', 'rank graph translation source guards', 'bilingual evaluation queries and source guards', 'translated category toggle', 'Chinese catalog name description and source-guard filtering', 'structured source import guidance and safe macOS certificate help', 'qrels reference names for every example and dataset', 'reference Chinese toggle and source guards', 'reference text safety and retrieval isolation'], downloads: downloads.map(item => item.name), chart_exports: chartDir || null, browser_layout_verified: false }, null, 2) + '\n');
})().catch(error => { process.stderr.write(error.stack + '\n'); process.exitCode = 1; }).finally(() => { if (dom) dom.window.close(); server.kill('SIGTERM'); });
