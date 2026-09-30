'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const state = { meta: null, queries: [], fields: [], tab: 'search', search: null, evaluation: null, tools: [], selectedTool: null, requests: {}, sequences: {}, initialized: false };
  const metricNames = { recall: '找回多少', ndcg: '排得好不好', completeness: '是否找全' };
  const metricTerms = { recall: 'Recall', ndcg: 'NDCG', completeness: 'Completeness' };
  const fieldNames = { function: '功能', tags: '关键词', when_to_use: '使用场景', limitation: '限制' };
  const metricKeys = Object.keys(metricNames);
  const sectionNames = { search: '查找工具', evaluate: '看看效果', profiles: '工具目录' };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function fmt(value, digits = 3) { return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—'; }
  function deltaText(value) { return typeof value === 'number' && Number.isFinite(value) ? `${value > 0 ? '+' : ''}${value.toFixed(3)}` : '—'; }
  function deltaClass(value) { return typeof value !== 'number' || Math.abs(value) < 0.0000001 ? 'neutral' : value > 0 ? 'positive' : 'negative'; }
  function fieldKeys() { return [...document.querySelectorAll('#field-options input:checked')].map(input => input.value); }
  function kValue() { return Number($('top-k').value); }
  function selectedQuery() { const text = $('query-input').value.trim(); return state.queries.find(query => query.text.trim() === text) || null; }
  function fieldLabel(key) { return fieldNames[key] || (state.fields.find(field => field.key === key) || {}).label || key; }
  function ablationLabel(item, selected) {
    if (!(item.fields || []).length) return '只读原文';
    const removed = selected.filter(key => !item.fields.includes(key));
    return removed.length ? `不看${removed.map(fieldLabel).join('、')}` : '当前组合';
  }
  function scrollToWorkspace() {
    $('workspace').scrollIntoView({ behavior: window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
  }
  function status(id, message = '', type = '') { const node = $(id); node.textContent = message; node.className = `${id === 'global-status' ? 'global-status' : 'inline-status'} ${type}`.trim(); }
  function busy(buttonId, active, idleText, busyText) {
    const button = $(buttonId); button.disabled = active;
    button.textContent = active ? busyText : idleText;
    if (!active) { const arrow = el('span', '', '↗'); arrow.setAttribute('aria-hidden', 'true'); button.append(arrow); }
  }
  function errorMessage(error) { return error instanceof Error ? error.message : '请求失败，请重试'; }

  async function api(path, payload, key) {
    if (key && state.requests[key]) state.requests[key].abort();
    const controller = new AbortController();
    if (key) state.requests[key] = controller;
    try {
      const response = await fetch(path, { method: payload ? 'POST' : 'GET', headers: payload ? { 'Content-Type': 'application/json' } : undefined, body: payload ? JSON.stringify(payload) : undefined, signal: controller.signal });
      let data;
      try { data = await response.json(); } catch (_) { throw new Error(`服务器未返回有效 JSON（HTTP ${response.status}）`); }
      if (!response.ok) throw new Error(typeof data.error === 'string' ? data.error : typeof data.detail === 'string' ? data.detail : `请求失败（HTTP ${response.status}）`);
      return data;
    } finally { if (key && state.requests[key] === controller) delete state.requests[key]; }
  }
  function nextSequence(key) { state.sequences[key] = (state.sequences[key] || 0) + 1; return state.sequences[key]; }

  function activateTab(name, focus = false) {
    if (!sectionNames[name]) return;
    state.tab = name;
    document.querySelectorAll('.nav-tab').forEach(button => {
      const active = button.dataset.tab === name;
      button.classList.toggle('active', active);
      button.setAttribute('aria-selected', String(active));
      button.tabIndex = active ? 0 : -1;
      if (active && focus) button.focus();
    });
    document.querySelectorAll('.tab-panel').forEach(panel => { panel.hidden = panel.id !== `panel-${name}`; });
    $('current-section').textContent = sectionNames[name];
    document.querySelector('.section-number').textContent = String(Object.keys(sectionNames).indexOf(name) + 1).padStart(2, '0');
    $('configuration').hidden = name === 'profiles';
    if (name === 'profiles' && !state.tools.length) loadTools();
  }
  document.querySelectorAll('.nav-tab').forEach(button => button.addEventListener('click', () => { activateTab(button.dataset.tab); scrollToWorkspace(); }));
  document.querySelector('.nav-tabs').addEventListener('keydown', event => {
    if (!['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const names = Object.keys(sectionNames); let index = names.indexOf(state.tab);
    if (event.key === 'Home') index = 0;
    else if (event.key === 'End') index = names.length - 1;
    else index = (index + (['ArrowDown', 'ArrowRight'].includes(event.key) ? 1 : -1) + names.length) % names.length;
    activateTab(names[index], true);
  });

  function updateFields() {
    $('field-count').textContent = `已选 ${fieldKeys().length} 项`;
    if (state.search) markSearchStale();
    if (state.evaluation) status('evaluate-status', '设置变了。下面还是上次的结果，再评测一次就会更新。');
    if (state.selectedTool) renderTool(state.selectedTool, $('profile-detail'));
  }
  function markSearchStale() {
    if (state.search) status('search-status', '问题或设置变了。下面还是上次的结果，点击「看看结果」更新。');
  }
  $('select-all-fields').addEventListener('click', () => { document.querySelectorAll('#field-options input').forEach(input => { input.checked = true; }); updateFields(); });
  $('clear-fields').addEventListener('click', () => { document.querySelectorAll('#field-options input').forEach(input => { input.checked = false; }); updateFields(); });
  $('top-k').addEventListener('change', updateFields);
  $('enable-ablation').addEventListener('change', () => { if (state.evaluation) status('evaluate-status', '比较方式变了，请重新评测。'); });

  function updateQueryStatus() {
    const match = selectedQuery();
    $('example-select').value = match ? match.id : '';
    const note = $('query-judgment');
    note.textContent = match ? `这个示例有参考答案，包含 ${match.relevant_ids.length} 个相关工具` : '自己写的问题也能搜索，但没有参考答案';
    note.classList.toggle('unjudged', !match);
  }
  $('query-input').addEventListener('input', () => { updateQueryStatus(); markSearchStale(); });
  $('example-select').addEventListener('change', () => {
    const query = state.queries.find(item => item.id === $('example-select').value);
    if (query) { $('query-input').value = query.text; updateQueryStatus(); markSearchStale(); }
  });

  function showSkeleton(target) { target.replaceChildren(...Array.from({ length: 3 }, () => el('div', 'skeleton'))); target.setAttribute('aria-busy', 'true'); }
  function renderSearchMetrics(metrics, target, k) {
    const block = el('div', `result-metrics${metrics ? '' : ' unjudged'}`);
    if (!metrics) block.textContent = '没有参考答案，暂不计算指标';
    else metricKeys.forEach(key => { const item = el('div'); item.title = `${metricTerms[key]}@${k}`; item.append(el('span', '', metricNames[key]), el('strong', '', fmt(metrics[key]))); block.append(item); });
    target.append(block);
  }
  function renderResults(variant, target, data, isExpanded) {
    target.replaceChildren(); target.removeAttribute('aria-busy');
    renderSearchMetrics(variant.metrics, target, data.k);
    if (!variant.results || !variant.results.length) {
      const empty = el('div', 'empty-state'); empty.append(el('span', '', '⌕'), el('h3', '', '没有匹配结果'), el('p', '', '换个说法，或选一个示例问题试试')); target.append(empty); return;
    }
    variant.results.forEach(result => {
      const card = el('article', 'result-card');
      const top = el('div', 'result-top'); const nameWrap = el('div', 'result-name-wrap');
      const name = el('button', 'result-name', result.name || result.id); name.type = 'button'; name.title = '阅读这个工具的说明'; name.addEventListener('click', () => openToolDialog(result.id));
      nameWrap.append(name, el('div', 'result-id', result.id));
      top.append(el('span', 'rank-number', String(result.rank).padStart(2, '0')), nameWrap);
      if (typeof result.relevant === 'boolean') top.append(el('span', `relevance-badge${result.relevant ? '' : ' miss'}`, result.relevant ? '答案中有它' : '未标为相关'));
      card.append(top, el('p', 'result-description', result.description || '无原始描述'));
      const footer = el('div', 'result-footer'); footer.append(document.createTextNode('匹配分数'), el('strong', '', fmt(result.score, 4)));
      if (isExpanded) {
        const rawResult = data.raw.results.find(raw => raw.id === result.id);
        const change = data.rank_changes ? data.rank_changes[result.id] : undefined;
        let label, cls;
        if (typeof change === 'number' && Number.isFinite(change)) { label = change > 0 ? `↑ ${change} 位` : change < 0 ? `↓ ${Math.abs(change)} 位` : '排名不变'; cls = deltaClass(change); }
        else if (!rawResult) { label = `新进前 ${data.k} 名`; cls = 'positive'; }
        else { label = '排名不变'; cls = 'neutral'; }
        footer.append(el('span', `rank-delta ${cls}`, label));
      }
      card.append(footer);
      const terms = el('div', 'matched-terms'); terms.append(el('span', '', '匹配词'));
      if (Array.isArray(result.matched_terms) && result.matched_terms.length) result.matched_terms.forEach(term => terms.append(el('span', 'term-pill', term)));
      else terms.append(el('span', '', '没有相同的词'));
      card.append(terms);
      if (result.evidence) {
        const evidence = el('details', 'evidence-details'); evidence.append(el('summary', '', '看看匹配到了哪些词'));
        evidence.append(el('p', 'evidence-caveat', '下面列出问题和各段说明中相同的词，不能据此拆算匹配分数。'));
        const sources = [['原文', result.evidence.raw || []], ...Object.entries(result.evidence.fields || {}).map(([key, value]) => [fieldLabel(key), value])];
        sources.forEach(([label, matches]) => { const row = el('div', 'evidence-row'); row.append(el('strong', '', label)); const tokens = el('span'); if (Array.isArray(matches) && matches.length) matches.forEach(term => tokens.append(el('span', 'term-pill', term))); else tokens.textContent = '没有相同的词'; row.append(tokens); evidence.append(row); });
        card.append(evidence);
      }
      target.append(card);
    });
  }
  function svgEl(tag, attributes = {}, text) {
    const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
    if (text !== undefined) node.textContent = String(text);
    return node;
  }
  function renderRankFlow(data) {
    const raw = data.raw.results || []; const expanded = data.expanded.results || [];
    const byRaw = new Map(raw.map(result => [result.id, result])); const byExpanded = new Map(expanded.map(result => [result.id, result]));
    const union = [...new Set([...byRaw.keys(), ...byExpanded.keys()])];
    $('rank-flow-section').hidden = !union.length;
    if (!union.length) return;
    const rows = Math.max(raw.length, expanded.length); const step = rows > 10 ? 27 : 39; const top = 57; const height = top + rows * step + 68;
    const svg = svgEl('svg', { viewBox: `0 0 900 ${height}`, role: 'group', 'aria-label': `前 ${data.k} 个结果的排名变化，点击工具名称查看说明` });
    svg.append(svgEl('text', { x: 22, y: 20, class: 'flow-column-label' }, '只读原文'), svgEl('text', { x: 624, y: 20, class: 'flow-column-label' }, '补充说明后'));
    for (let i = 0; i < rows; i++) svg.append(svgEl('line', { x1: 18, y1: top + i * step + step / 2, x2: 878, y2: top + i * step + step / 2, class: 'flow-grid' }));
    const outY = height - 31;
    svg.append(svgEl('text', { x: 306, y: outY + 4, class: 'flow-outside-label', 'text-anchor': 'end' }, `前 ${data.k} 名之外`), svgEl('text', { x: 619, y: outY + 4, class: 'flow-outside-label' }, `前 ${data.k} 名之外`));
    const paths = svgEl('g', { class: 'flow-paths' }); const nodes = svgEl('g', { class: 'flow-nodes' });
    
    union.forEach(id => {
      const left = byRaw.get(id); const right = byExpanded.get(id); const result = right || left;
      const y1 = left ? top + (left.rank - 1) * step : outY; const y2 = right ? top + (right.rank - 1) * step : outY;
      const relevant = result.relevant === true; const className = `flow-path${relevant ? ' is-relevant' : ''}${!left || !right ? ' is-outside' : ''}`;
      const path = svgEl('path', { d: `M 325 ${y1} C 430 ${y1}, 495 ${y2}, 600 ${y2}`, class: className });
      path.append(svgEl('title', {}, `${result.name || id}：${left ? '原文第 ' + left.rank : '原文结果未显示'} → ${right ? '补充后第 ' + right.rank : '补充后结果未显示'}`));
      paths.append(path); const group = svgEl('g', { class: `flow-tool${relevant ? ' is-relevant' : ''}`, tabindex: 0, role: 'button', 'aria-label': `阅读 ${result.name || id} 的说明` });
      function addSide(item, x, y, isRight) {
        if (!item) return;
        group.append(svgEl('circle', { cx: x, cy: y, r: 4.4, class: 'flow-node' }));
        const name = item.name || id; const cropped = name.length > 28 ? name.slice(0, 27) + '…' : name;
        group.append(svgEl('text', { x: isRight ? 622 : 22, y: y + 4, class: 'flow-tool-label' }, `${String(item.rank).padStart(2, '0')}  ${cropped}`));
      }
      addSide(left, 325, y1, false); addSide(right, 600, y2, true);
      const highlight = active => { svg.classList.toggle('has-highlight', active); path.classList.toggle('highlighted', active); group.classList.toggle('highlighted', active); };
      group.addEventListener('mouseenter', () => highlight(true)); group.addEventListener('mouseleave', () => highlight(false)); group.addEventListener('focus', () => highlight(true)); group.addEventListener('blur', () => highlight(false));
      group.addEventListener('click', () => openToolDialog(id)); group.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openToolDialog(id); } });
      if (data.rank_positions && data.rank_positions[id]) { const position = data.rank_positions[id]; group.append(svgEl('title', {}, `${result.name || id}。完整排名：原文第 ${position.raw} 名，补充后第 ${position.expanded} 名`)); }
      nodes.append(group);
    });
    svg.append(paths, nodes); $('rank-flow').replaceChildren(svg);
    const overlap = raw.filter(result => byExpanded.has(result.id)).length;
    const improved = expanded.filter(result => typeof data.rank_changes[result.id] === 'number' && data.rank_changes[result.id] > 0).length;
    const fallen = expanded.filter(result => typeof data.rank_changes[result.id] === 'number' && data.rank_changes[result.id] < 0).length;
    const newcomers = expanded.filter(result => !byRaw.has(result.id)).length;
    $('rank-flow-stats').replaceChildren();
    [[overlap, '两边都有', ''], [improved, '排名上升', 'positive'], [fallen, '排名下降', 'negative'], [newcomers, '新进结果', '']].forEach(([value, label, cls]) => { const item = el('div', 'flow-stat'); item.append(el('strong', cls, value), el('span', '', label)); $('rank-flow-stats').append(item); });
  }
  function renderAblationChart(data) {
    const ablations = data.ablations || []; $('ablation-chart-section').hidden = !ablations.length;
    $('ablation-chart').replaceChildren(); if (!ablations.length) return;
    const metric = $('ablation-metric').value; const baseline = Number(data.expanded[metric]);
    const changes = ablations.map(item => Number(item.metrics[metric]) - baseline); const range = Math.max(0.01, ...changes.map(Math.abs));
    const height = 47 + ablations.length * 43; const svg = svgEl('svg', { viewBox: `0 0 900 ${height}`, role: 'img', 'aria-label': `${metricNames[metric]}：当前组合的平均值 ${fmt(baseline)} 作为零点` });
    const zeroX = 568; const maxWidth = 229;
    svg.append(svgEl('text', { x: 335, y: 16, class: 'ablation-svg-axis' }, '更低'), svgEl('text', { x: zeroX, y: 16, 'text-anchor': 'middle', class: 'ablation-svg-axis' }, '0'), svgEl('text', { x: 805, y: 16, 'text-anchor': 'end', class: 'ablation-svg-axis' }, '更高'));
    [zeroX - maxWidth, zeroX - maxWidth / 2, zeroX + maxWidth / 2, zeroX + maxWidth].forEach(x => svg.append(svgEl('line', { x1: x, y1: 28, x2: x, y2: height - 8, class: 'ablation-svg-grid' })));
    svg.append(svgEl('line', { x1: zeroX, y1: 27, x2: zeroX, y2: height - 8, class: 'ablation-svg-zero' }));
    ablations.forEach((item, index) => {
      const value = changes[index]; const y = 48 + index * 43; const end = zeroX + value / range * maxWidth; const cls = deltaClass(value);
      const group = svgEl('g', { class: 'ablation-svg-row' });
      const name = ablationLabel(item, data.fields); const cropped = name.length > 34 ? name.slice(0, 33) + '…' : name;
      group.append(svgEl('text', { x: 4, y: y + 4, class: 'ablation-svg-label' }, cropped));
      group.append(svgEl('line', { x1: zeroX, y1: y, x2: end, y2: y, class: `ablation-svg-bar ${cls}` }));
      group.append(svgEl('circle', { cx: end, cy: y, r: 5.5, class: `ablation-svg-dot ${cls}` }));
      group.append(svgEl('text', { x: 888, y: y + 4, 'text-anchor': 'end', class: `ablation-svg-value ${cls}` }, deltaText(value)));
      group.append(svgEl('title', {}, `${name}：${metricNames[metric]} ${fmt(item.metrics[metric])}，相对当前配置 ${deltaText(value)}。保留的说明：${(item.fields || []).map(fieldLabel).join('、') || '只读原文'}`));
      svg.append(group);
    });
    $('ablation-chart').append(svg);
  }
  $('ablation-metric').addEventListener('change', () => { if (state.evaluation) renderAblationChart(state.evaluation); });

  function renderSearch(data) {
    renderRankFlow(data);
    renderResults(data.raw, $('raw-results'), data, false);
    renderResults(data.expanded, $('expanded-results'), data, true);
    const summary = $('search-summary'); summary.replaceChildren(); summary.hidden = false;
    const items = [['问题：', data.query], ['查看', `前 ${data.k} 个结果`], ['补充', `${data.fields.length} 种说明`], ['用时', `${fmt(data.timing_ms, 1)} 毫秒`]];
    items.forEach(([label, value]) => { const part = el('span'); part.append(document.createTextNode(`${label} `), el('strong', '', value)); summary.append(part); });
    if (data.judgment && data.judgment.source) summary.append(el('span', '', `标注来源：${data.judgment.source}`));
    if (Array.isArray(data.warnings)) data.warnings.forEach(warning => summary.append(el('span', 'summary-warning', warning)));
    $('export-search').disabled = false;
  }
  async function runSearch(event) {
    if (event) event.preventDefault();
    const query = $('query-input').value.trim();
    if (!query) { $('query-input').focus(); status('search-status', '先写一个问题，再看看结果。', 'error'); return; }
    const seq = nextSequence('search'); const match = selectedQuery();
    const payload = { query, k: kValue(), fields: fieldKeys() }; if (match) payload.query_id = match.id;
    busy('search-button', true, '看看结果', '正在检索…'); status('search-status', '正在比较补充说明前后的结果…', 'busy');
    $('export-search').disabled = true; $('search-summary').hidden = true;
    $('rank-flow-section').hidden = true;
    showSkeleton($('raw-results')); showSkeleton($('expanded-results'));
    try {
      const data = await api('/api/search', payload, 'search');
      if (seq !== state.sequences.search) return;
      state.search = data; renderSearch(data); status('search-status');
      if (query !== $('query-input').value.trim() || payload.k !== kValue() || payload.fields.join('|') !== fieldKeys().join('|')) markSearchStale();
    } catch (error) {
      if (error.name === 'AbortError' || seq !== state.sequences.search) return;
      status('search-status', `检索失败：${errorMessage(error)}。请稍后重试。`, 'error');
      if (state.search) renderSearch(state.search);
      else ['raw-results', 'expanded-results'].forEach(id => { $(id).replaceChildren(el('div', 'empty-state', '暂时无法检索，请重试')); $(id).removeAttribute('aria-busy'); });
    } finally { if (seq === state.sequences.search) busy('search-button', false, '看看结果', '正在检索…'); }
  }
  $('search-form').addEventListener('submit', runSearch);
  $('query-input').addEventListener('keydown', event => { if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') runSearch(event); });

  function metricCell(raw, expanded, change) {
    const td = el('td', 'table-metric'); td.append(document.createTextNode(`${fmt(raw)} → ${fmt(expanded)}`), el('small', deltaClass(change), deltaText(change))); return td;
  }
  function renderEvaluation(data) {
    $('evaluation-content').hidden = false; $('evaluation-empty').hidden = true;
    $('evaluation-summary').textContent = `试了 ${data.query_count} 个问题，每次查看前 ${data.k} 个结果。${data.fields.length ? `补充的说明包括${data.fields.map(fieldLabel).join('、')}。` : '这次只读原文。'}用时 ${fmt(data.timing_ms, 1)} 毫秒。`;
    $('evaluation-metrics').replaceChildren();
    metricKeys.forEach(key => {
      const card = el('article', 'metric-card'); const header = el('div', 'metric-card-heading');
      header.title = `${metricTerms[key]}@${data.k}`;
      header.append(el('h3', '', metricNames[key]), el('span', `metric-change ${deltaClass(data.delta[key])}`, deltaText(data.delta[key])));
      const bar = el('div', 'metric-bar'); const fill = el('span'); fill.style.width = `${Math.max(0, Math.min(1, Number(data.expanded[key]) || 0)) * 100}%`; bar.append(fill);
      card.append(header, el('div', 'metric-main', fmt(data.expanded[key])), el('div', 'metric-baseline', `补充后的平均值。原文为 ${fmt(data.raw[key])}`), bar); $('evaluation-metrics').append(card);
    });
    $('per-query-body').replaceChildren();
    (data.per_query || []).forEach(query => {
      const row = el('tr'); const first = el('td', '', query.text); first.append(el('small', '', `参考答案包含 ${(query.relevant_ids || []).length} 个工具`)); row.append(first);
      const raw = query.raw.metrics || query.raw; const expanded = query.expanded.metrics || query.expanded; const changes = query.delta.metrics || query.delta;
      metricKeys.forEach(key => row.append(metricCell(raw[key], expanded[key], changes[key])));
      const last = el('td'); const button = el('button', 'table-view', '看看 ↗'); button.type = 'button'; button.setAttribute('aria-label', `比较这个问题：${query.text}`);
      button.addEventListener('click', () => {
        // Reopen exactly the configuration that produced this table row.
        $('top-k').value = String(data.k);
        document.querySelectorAll('#field-options input').forEach(input => { input.checked = data.fields.includes(input.value); });
        updateFields(); $('query-input').value = query.text; updateQueryStatus(); activateTab('search'); $('query-input').focus({ preventScroll: true }); runSearch(); $('search-form').scrollIntoView({ behavior: typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' }); }); last.append(button); row.append(last); $('per-query-body').append(row);
    });
    renderAblationChart(data);
    $('ablation-section').hidden = !Array.isArray(data.ablations) || !data.ablations.length;
    $('ablation-body').replaceChildren();
    (data.ablations || []).forEach(ablation => {
      const row = el('tr'); const first = el('td', '', ablationLabel(ablation, data.fields)); first.append(el('small', '', (ablation.fields || []).map(fieldLabel).join('、') || '只读原文')); row.append(first);
      metricKeys.forEach(key => { const cell = el('td', 'table-metric', fmt(ablation.metrics[key])); if (ablation.delta) cell.append(el('small', deltaClass(ablation.delta[key]), deltaText(ablation.delta[key]))); row.append(cell); }); $('ablation-body').append(row);
    });
  }
  async function runEvaluation() {
    const seq = nextSequence('evaluation'); const payload = { k: kValue(), fields: fieldKeys(), ablation: $('enable-ablation').checked };
    busy('evaluate-button', true, '开始评测', '正在评测…'); status('evaluate-status', '正在试所有示例问题，比较不同说明组合会多花一点时间。', 'busy');
    $('evaluation-content').setAttribute('aria-busy', 'true');
    try {
      const data = await api('/api/evaluate', payload, 'evaluation');
      if (seq !== state.sequences.evaluation) return;
      state.evaluation = data; renderEvaluation(data); status('evaluate-status');
      if (payload.k !== kValue() || payload.fields.join('|') !== fieldKeys().join('|') || payload.ablation !== $('enable-ablation').checked) status('evaluate-status', '运行时设置变了。下面是刚才提交的结果，重新评测就会更新。');
    } catch (error) { if (error.name !== 'AbortError' && seq === state.sequences.evaluation) status('evaluate-status', `评测失败：${errorMessage(error)}。请检查服务后重试。`, 'error'); }
    finally { if (seq === state.sequences.evaluation) { busy('evaluate-button', false, '开始评测', '正在评测…'); $('evaluation-content').removeAttribute('aria-busy'); } }
  }
  $('evaluate-button').addEventListener('click', runEvaluation);

  function renderTool(tool, target, dialog = false) {
    target.replaceChildren();
    const heading = el('div', 'tool-detail-heading'); const title = el('div'); const h = el('h2', '', tool.name || tool.id); if (dialog) h.id = 'dialog-title';
    title.append(h, el('p', '', tool.id)); heading.append(title); if (tool.category) heading.append(el('span', 'category-tag', tool.category)); target.append(heading);
    const original = el('section', 'detail-section'); const originalLabel = el('h3', 'detail-section-label', '工具原文');
    original.append(originalLabel, el('p', 'detail-description', tool.description || '暂无原始描述'));
    if (tool.raw_text && tool.raw_text !== tool.description) { const details = el('details', 'raw-document'); details.append(el('summary', '', '展开搜索时读取的完整原文'), el('pre', '', tool.raw_text)); original.append(details); }
    target.append(original);
    const expanded = el('section', 'detail-section'); const expandedLabel = el('h3', 'detail-section-label', '补充说明'); expanded.append(expandedLabel);
    const profile = tool.profile || {}; const keys = [...new Set([...state.fields.map(field => field.key), ...Object.keys(profile)])].filter(key => profile[key] !== undefined);
    if (!keys.length) expanded.append(el('p', 'detail-description', '这个工具没有补充说明'));
    keys.forEach(key => {
      const block = el('section', 'profile-field'); const h3 = el('h3', '', fieldLabel(key));
      if (fieldKeys().includes(key)) h3.append(el('span', '', '这次会参考')); block.append(h3);
      const value = profile[key];
      if (Array.isArray(value)) { const ul = el('ul'); value.forEach(item => ul.append(el('li', '', typeof item === 'object' ? JSON.stringify(item) : item))); if (value.length) block.append(ul); else block.append(el('p', '', '暂无内容')); }
      else block.append(el('p', '', typeof value === 'object' ? JSON.stringify(value, null, 2) : value || '暂无内容'));
      expanded.append(block);
    }); target.append(expanded);
  }
  async function selectTool(id) {
    const seq = nextSequence('tool');
    document.querySelectorAll('.profile-item').forEach(button => { const active = button.dataset.toolId === id; button.classList.toggle('active', active); button.setAttribute('aria-pressed', String(active)); });
    $('profile-detail').setAttribute('aria-busy', 'true');
    try {
      const tool = await api(`/api/tool?id=${encodeURIComponent(id)}`, undefined, 'tool');
      if (seq !== state.sequences.tool) return;
      state.selectedTool = tool.tool || tool; renderTool(state.selectedTool, $('profile-detail')); status('profiles-status');
    } catch (error) { if (error.name !== 'AbortError' && seq === state.sequences.tool) status('profiles-status', `工具详情加载失败：${errorMessage(error)}`, 'error'); }
    finally { if (seq === state.sequences.tool) $('profile-detail').removeAttribute('aria-busy'); }
  }
  async function loadTools() {
    const seq = nextSequence('tools'); nextSequence('tool'); if (state.requests.tool) state.requests.tool.abort(); $('profile-detail').removeAttribute('aria-busy'); status('profiles-status', '正在加载工具目录…', 'busy');
    try {
      const data = await api(`/api/tools?q=${encodeURIComponent($('profile-search').value.trim())}`, undefined, 'tools');
      if (seq !== state.sequences.tools) return;
      state.tools = data.tools || []; $('profile-list').replaceChildren(); $('profile-result-count').textContent = `${state.tools.length} 项`;
      state.tools.forEach(tool => {
        const button = el('button', 'profile-item'); button.type = 'button'; button.dataset.toolId = tool.id;
        const active = state.selectedTool && state.selectedTool.id === tool.id; button.classList.toggle('active', Boolean(active)); button.setAttribute('aria-pressed', String(Boolean(active)));
        button.append(el('strong', '', tool.name || tool.id), el('small', '', tool.category || tool.id)); button.addEventListener('click', () => selectTool(tool.id)); $('profile-list').append(button);
      });
      status('profiles-status');
      if (!state.tools.length) { $('profile-list').append(el('div', 'empty-state', '没有找到匹配工具')); state.selectedTool = null; $('profile-detail').replaceChildren(el('div', 'empty-state', '试试其他关键词，或清空搜索查看全部工具')); $('profile-detail').removeAttribute('aria-busy'); }
      else if (!state.selectedTool || !state.tools.some(tool => tool.id === state.selectedTool.id)) selectTool(state.tools[0].id);
    } catch (error) { if (error.name !== 'AbortError' && seq === state.sequences.tools) status('profiles-status', `目录加载失败：${errorMessage(error)}`, 'error'); }
  }
  let profileTimer;
  $('profile-search').addEventListener('input', () => { clearTimeout(profileTimer); if (state.requests.tools) state.requests.tools.abort(); nextSequence('tools'); profileTimer = setTimeout(loadTools, 200); });

  function showDialog() { const dialog = $('detail-dialog'); if (!dialog.open) dialog.showModal(); }
  $('close-dialog').addEventListener('click', () => $('detail-dialog').close());
  $('detail-dialog').addEventListener('click', event => { if (event.target === $('detail-dialog')) { const rect = event.target.getBoundingClientRect(); if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) event.target.close(); } });
  $('detail-dialog').addEventListener('close', () => { if (state.requests.dialog) state.requests.dialog.abort(); nextSequence('dialog'); });
  async function openToolDialog(id) {
    const seq = nextSequence('dialog'); const title = el('h2', '', '正在加载工具详情…'); title.id = 'dialog-title'; $('dialog-content').replaceChildren(title); showDialog();
    try { const data = await api(`/api/tool?id=${encodeURIComponent(id)}`, undefined, 'dialog'); if (seq === state.sequences.dialog) renderTool(data.tool || data, $('dialog-content'), true); }
    catch (error) { if (error.name !== 'AbortError' && seq === state.sequences.dialog) { title.textContent = '工具详情加载失败'; $('dialog-content').append(el('p', 'detail-description', errorMessage(error))); } }
  }
  $('dataset-info').addEventListener('click', () => {
    if (!state.meta) return;
    if (state.requests.dialog) state.requests.dialog.abort(); nextSequence('dialog');
    const dataset = state.meta.dataset || {}; const section = el('section', 'dataset-detail'); const title = el('h2', '', dataset.label || '数据集来源'); title.id = 'dialog-title'; section.append(title);
    const list = el('dl');
    [['数据名称', dataset.id], ['种类', dataset.kind], ['来源', dataset.source], ['整理方式', dataset.provenance], ['范围', `${dataset.tool_count} 个工具，${dataset.query_count} 个有参考答案的问题`]].forEach(([label, value]) => {
      if (value === undefined || value === null) return;
      list.append(el('dt', '', label)); const dd = el('dd');
      if (typeof value === 'string' && /^https?:\/\/[^\s]+$/i.test(value)) { const link = el('a', '', value); link.href = value; link.target = '_blank'; link.rel = 'noopener noreferrer'; dd.append(link); }
      else dd.textContent = typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value);
      list.append(dd);
    });
    section.append(list, el('p', 'dataset-warning', '这里使用 BM25 按词语匹配搜索工具。数据范围和参考答案都会影响结果，不能把这里的数值当作 Tool-REX 论文的完整实验结果。')); $('dialog-content').replaceChildren(section); showDialog();
  });
  $('methodology-toggle').addEventListener('click', () => { const expanded = $('methodology-toggle').getAttribute('aria-expanded') === 'true'; $('methodology-toggle').setAttribute('aria-expanded', String(!expanded)); $('methodology-content').hidden = expanded; document.querySelector('.disclosure-plus').textContent = expanded ? '+' : '−'; });

  function download(content, filename, type) {
    const blob = new Blob([content], { type }); const url = URL.createObjectURL(blob); const anchor = el('a'); anchor.href = url; anchor.download = filename; document.body.append(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function timestamp() { return new Date().toISOString().replace(/[:.]/g, '-'); }
  $('export-search').addEventListener('click', () => { if (state.search) download(JSON.stringify({ exported_at: new Date().toISOString(), dataset: state.meta.dataset, result: state.search }, null, 2), `tool-rex-search-${timestamp()}.json`, 'application/json;charset=utf-8'); });
  $('export-evaluation-json').addEventListener('click', () => { if (state.evaluation) download(JSON.stringify({ exported_at: new Date().toISOString(), ...state.evaluation }, null, 2), `tool-rex-evaluation-${timestamp()}.json`, 'application/json;charset=utf-8'); });
  function csvCell(value) {
    let text = value === undefined || value === null ? '' : String(value);
    // Keep spreadsheet applications from treating dataset strings as executable formulas.
    if (/^[=+@\-\t\r]/.test(text) && typeof value !== 'number') text = `'${text}`;
    return `"${text.replace(/"/g, '""')}"`;
  }
  $('export-evaluation-csv').addEventListener('click', () => {
    const data = state.evaluation; if (!data) return;
    const rows = [['record_type', 'id', 'query_or_label', 'k', 'fields', 'raw_recall', 'expanded_recall', 'delta_recall', 'raw_ndcg', 'expanded_ndcg', 'delta_ndcg', 'raw_completeness', 'expanded_completeness', 'delta_completeness']];
    rows.push(['macro', '', 'macro average', data.k, data.fields.join('|'), ...metricKeys.flatMap(key => [data.raw[key], data.expanded[key], data.delta[key]])]);
    (data.per_query || []).forEach(query => { const raw = query.raw.metrics || query.raw; const expanded = query.expanded.metrics || query.expanded; const changes = query.delta.metrics || query.delta; rows.push(['query', query.id, query.text, data.k, data.fields.join('|'), ...metricKeys.flatMap(key => [raw[key], expanded[key], changes[key]])]); });
    (data.ablations || []).forEach(ablation => rows.push(['ablation', '', ablation.label, data.k, (ablation.fields || []).join('|'), ...metricKeys.flatMap(key => [data.raw[key], ablation.metrics[key], ablation.delta ? ablation.delta[key] : ''])]));
    download('\uFEFF' + rows.map(row => row.map(csvCell).join(',')).join('\r\n'), `tool-rex-evaluation-${timestamp()}.csv`, 'text/csv;charset=utf-8');
  });

  async function initialize() {
    $('search-button').disabled = true; $('evaluate-button').disabled = true;
    try {
      const [meta, queryData] = await Promise.all([api('/api/meta'), api('/api/queries')]);
      state.meta = meta; state.queries = queryData.queries || []; state.fields = meta.fields || [];
      const datasetLabels = { educational: '原创教学样例', official_subset: '官方数据的部分问题，候选工具也经过筛选', official_full_candidates: '官方完整候选工具，部分问题' };
      $('dataset-label').textContent = datasetLabels[meta.dataset.kind] || (meta.dataset.label || meta.dataset.id).replace(/\s*·\s*/g, '，');
      $('tool-count').textContent = meta.dataset.tool_count;
      $('query-count').textContent = meta.dataset.query_count;
      $('top-k').replaceChildren(); (meta.k_values || [1, 3, 5, 10, 20]).forEach(value => { const option = el('option', '', `前 ${value} 个`); option.value = value; option.selected = value === 5; $('top-k').append(option); });
      $('field-options').replaceChildren(); state.fields.forEach(field => {
        const label = el('label', 'field-option'); label.title = field.description || field.label;
        const input = el('input'); input.type = 'checkbox'; input.value = field.key; input.checked = (meta.default_fields || []).includes(field.key); input.addEventListener('change', updateFields);
        const text = el('span', '', fieldLabel(field.key)); label.append(input, text); $('field-options').append(label);
      }); updateFields();
      state.queries.forEach(query => { const option = el('option', '', query.text); option.value = query.id; $('example-select').append(option); });
      const byLength = [...state.queries].sort((a, b) => a.text.length - b.text.length);
      const presets = [['找多个工具', state.queries.find(query => query.relevant_ids.length > 1)], ['短一点的问题', byLength[0]], ['长一点的问题', byLength[byLength.length - 1]]];
      $('query-presets').replaceChildren(el('span', 'presets-label', '也可以试试'));
      const seenPresets = new Set(); presets.forEach(([label, query]) => { if (!query || seenPresets.has(query.id)) return; seenPresets.add(query.id); const button = el('button', 'query-preset', label + ' ↗'); button.type = 'button'; button.title = query.text; button.addEventListener('click', () => { $('query-input').value = query.text; updateQueryStatus(); runSearch(); }); $('query-presets').append(button); });
      $('metric-definitions').replaceChildren();
      const fallbackDefinitions = { recall: '前 k 个结果中找回的相关工具数量，占该查询全部相关工具的比例。', ndcg: '衡量相关工具的排名质量，并用理想排名归一化；越靠前的相关工具贡献越大。', completeness: '以服务端评测定义为准，衡量该查询所需相关工具是否被完整找回。' };
      metricKeys.forEach(key => { const block = el('div', 'metric-definition'); const definition = (meta.metrics || {})[key]; block.append(el('h3', '', `${metricNames[key]}（${metricTerms[key]}@k）`), el('p', '', typeof definition === 'string' ? definition : definition && definition.description ? definition.description : fallbackDefinitions[key])); $('metric-definitions').append(block); });
      state.initialized = true; status('global-status'); $('search-button').disabled = false; $('evaluate-button').disabled = false;
      if (state.queries.length || $('query-input').value.trim()) { if (!$('query-input').value.trim()) $('query-input').value = state.queries[0].text; updateQueryStatus(); runSearch(); } else updateQueryStatus();
    } catch (error) {
      status('global-status', `暂时连不上服务：${errorMessage(error)}。请确认启动命令还在运行，再刷新页面。`, 'error'); $('dataset-label').textContent = '数据集尚未加载';
    }
  }
  initialize();
})();
