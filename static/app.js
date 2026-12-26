'use strict';

(() => {
  const $ = id => document.getElementById(id);
  const state = { datasetKey: null, meta: null, queries: [], fields: [], tab: 'search', search: null, evaluation: null, tools: [], selectedTool: null, requests: {}, sequences: {}, initialized: false, translations: [], showTranslations: true, sourceHashes: new Map() };
  const metricNames = { recall: '召回率', ndcg: '排序质量（NDCG）', completeness: '完整覆盖率' };
  const metricDescriptions = { recall: '衡量 Top-K 结果对已标注相关工具的覆盖比例，取值 0～1；1 表示全部检出。', ndcg: '衡量 Top-K 中相关工具的排序质量。相关程度越高的工具越靠前，得分越高；取值 0～1，1 表示达到理想排序。', completeness: '衡量相关工具是否被完整覆盖。单条查询全部覆盖时为 1，否则为 0；批量值表示完整覆盖查询的比例。' };
  const metricTerms = { recall: 'Recall', ndcg: 'NDCG', completeness: 'Completeness' };
  const fieldNames = { function: '功能说明', tags: '关键词', when_to_use: '使用场景', limitation: '限制条件' };
  const metricKeys = Object.keys(metricNames);
  const pairKeys = ['pair_coverage', 'pair_order'];
  Object.assign(metricNames, { pair_coverage: '成对查询完整覆盖率', pair_order: '成对查询排序正确率' });
  Object.assign(metricDescriptions, {
    pair_coverage: '每组包含两次查询。两次查询所需的工具都进入各自的前 K 名时，该组计为完整覆盖。指标为完整覆盖的组数占总组数的比例。',
    pair_order: '两次查询共用一个工具，另一个随需求变化。比较两个备选工具在全部候选中的得分。两次查询中所需工具的得分都更高时，该组计为排序正确。指标为排序正确的组数占总组数的比例。'
  });
  const batchKeys = data => data.pair_diagnostics ? [...metricKeys, ...pairKeys] : metricKeys;
  const sectionNames = { search: '工具检索', evaluate: '检索评估', profiles: '工具目录' };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function fmt(value, digits = 3) { return typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—'; }
  function deltaText(value) { if (typeof value !== 'number' || !Number.isFinite(value)) return '—'; const rounded = Number(value.toFixed(3)); return `${rounded > 0 ? '+' : ''}${rounded.toFixed(3)}`; }
  function deltaClass(value) { return typeof value !== 'number' || Math.abs(value) < 0.0000001 ? 'neutral' : value > 0 ? 'positive' : 'negative'; }
  async function prepareTranslations(records, type = 'tools') {
    if (!window.crypto || !window.crypto.subtle || !window.TextEncoder) return;
    const hashes = []; const pending = new Set(); const sourceHashes = state.sourceHashes;
    function prepareHash(text) {
      if (typeof text !== 'string' || sourceHashes.has(text) || pending.has(text)) return;
      pending.add(text);
      hashes.push(window.crypto.subtle.digest('SHA-256', new window.TextEncoder().encode(text)).then(buffer => {
        sourceHashes.set(text, [...new Uint8Array(buffer)].map(byte => byte.toString(16).padStart(2, '0')).join(''));
      }).catch(() => { }));
    }
    for (const record of records) {
      const entries = state.translations.flatMap(map => type === 'tools' ? [(map.tools || {})[record.id]] : Object.values(map.queries || {}).map(group => group[record.id]));
      const text = type === 'tools' ? record.description : record.text;
      if (entries.some(item => item && (item.source_description_sha256 || item.source_text_sha256))) prepareHash(text);
      if (type === 'tools') {
        for (const [key, value] of Object.entries(record.profile || {})) {
          if (entries.some(item => item && item.source_profile_sha256 && item.source_profile_sha256[key])) prepareHash(JSON.stringify(value));
        }
      }
    }
    await Promise.all(hashes);
  }
  function validatedToolTranslation(tool) {
    return state.translations.map(map => (map.tools || {})[tool.id]).find(item => item && item.source_name === tool.name && (item.source_description === tool.description || (item.source_description_sha256 && item.source_description_sha256 === state.sourceHashes.get(tool.description)))) || null;
  }
  function translationForTool(tool) { return state.showTranslations ? validatedToolTranslation(tool) : null; }
  function categoryLabel(value) {
    return state.showTranslations ? ({ code: '代码工具', web: '网络工具', customized: '定制工具' }[value] || value) : value;
  }
  function bilingualToolName(tool) {
    const name = tool.name || tool.id; const translated = translationForTool(tool);
    return translated && translated.name !== name ? `${name}（${translated.name}）` : name;
  }
  function catalogMatches(tool, query) {
    const needle = query.toLocaleLowerCase();
    if (!needle) return true;
    const original = [tool.id, tool.name, tool.description, tool.category || ''].join(' ');
    // Catalog filtering is display-only. Only source-validated names and descriptions
    // may add matches; the Chinese display toggle never changes the query itself.
    const translated = validatedToolTranslation(tool);
    return [original, translated ? `${translated.name} ${translated.description}` : ''].some(text => text.toLocaleLowerCase().includes(needle));
  }
  function translationForProfile(tool, translated, key) {
    if (!state.showTranslations || !translated || !translated.profile || !Object.prototype.hasOwnProperty.call(tool.profile || {}, key)) return null;
    const value = translated.profile[key];
    if (typeof value !== 'string' && !(Array.isArray(value) && value.every(item => typeof item === 'string'))) return null;
    const source = JSON.stringify(tool.profile[key]);
    const exactMatch = translated.source_profile && Object.prototype.hasOwnProperty.call(translated.source_profile, key) && JSON.stringify(translated.source_profile[key]) === source;
    const expectedHash = translated.source_profile_sha256 && translated.source_profile_sha256[key];
    const hashMatch = typeof expectedHash === 'string' && expectedHash === state.sourceHashes.get(source);
    return exactMatch || hashMatch ? value : null;
  }
  function translationForQuery(query) {
    if (!state.showTranslations || !query) return '';
    for (const map of state.translations) {
      for (const group of Object.values(map.queries || {})) {
        const item = group[query.id];
        if (item && item.text !== query.text && (item.source_text === query.text || (item.source_text_sha256 && item.source_text_sha256 === state.sourceHashes.get(query.text))) && typeof item.text === 'string') return item.text;
      }
    }
    return '';
  }
  function appendTranslation(target, text, original, className = '') {
    if (typeof text !== 'string' || !text.trim() || text.trim() === String(original || '').trim()) return;
    const line = el('p', `translation-text ${className}`.trim(), text); line.lang = 'zh-CN'; target.append(line);
  }
  function renderQueryOptions() {
    const selected = $('example-select').value || (state.queries[0] || {}).id;
    $('example-select').replaceChildren();
    state.queries.forEach(query => {
      const prefix = state.meta?.dataset.kind === 'contrast_pairs' ? `${query.id}  ` : '';
      const translated = translationForQuery(query); const option = el('option', '', prefix + query.text + (translated ? `（${translated}）` : ''));
      option.value = query.id; $('example-select').append(option);
    });
    $('example-select').value = selected; $('example-select').disabled = !state.queries.length;
  }
  function datasetLabel(dataset) {
    return { educational: '原创教学样例', contrast_pairs: '成对查询实验', official_subset: '官方数据集' }[dataset.kind] || (dataset.label || dataset.id || '未命名数据集').replace(/\s*·\s*/g, '，');
  }
  // Display-only translations; the source metadata, identifiers and hashes stay intact.
  function sourceText(value) {
    if (typeof value !== 'string') return value;
    const translations = {
      'Controlled query pairs built for this project using the original 48 teaching tools and their fixed profiles.': '本项目设计的成对查询，沿用原有的 48 个教学工具及其画像。',
      'Original educational fixture authored for this extension; no official dataset rows redistributed.': '本扩展独立编写的原创教学样例。',
      'Concepts and field names follow Tool-REX. All tools, descriptions, profiles and questions in this fixture are independently authored teaching examples. Profiles and judgments are intentionally related educational material, not held-out scientific evaluation.': '概念与字段名称参考 Tool-REX；工具、描述、扩展字段和查询均为独立编写的教学样例。',
      'Small, designed teaching corpus; not an independent benchmark of official data.': '这是专门设计的小型教学语料，不属于官方数据的独立基准。',
      'Hand-authored profile expansions and questions are not an independent test of LLM-generated profiles.': '扩展字段与查询由人工编写，不能作为对大语言模型生成画像的独立检验。',
      'BM25 lexical baseline; no neural encoder, LLM generation, task execution, or automatic translation.': '检索采用 BM25 词项基线，不含神经编码器、大语言模型生成、工具执行或自动翻译；页面中文对照仅用于阅读。',
      "No explicit dataset license found in the pinned dataset cards. Download locally; do not apply the code's Apache-2.0 license to this data or redistribute without checking source terms.": '固定版本的数据集说明中未找到明确的数据许可。请仅下载至本地使用；本项目代码的 Apache-2.0 许可不适用于这些数据，重新分发前需核对来源条款。',
      'Retain original tool with empty profile; never drop its qrels or invent replacement text': '保留原始工具并将无法解析的扩展字段留空，不删除相关性标注，也不编造替代内容。',
      'All queries in selected tasks': '所选任务中的全部查询。',
      'Every tool from selected tasks, plus all positive qrels if needed; same candidate IDs across methods': '保留所选任务的全部工具，并在需要时补齐正相关标注涉及的工具；两种检索方法使用相同候选工具 ID。',
      'Actual mangopy/ToolRet-Tools documentation, not a reconstructed short description': '原始检索基线使用 mangopy/ToolRet-Tools 的实际完整文档，不以重新编写的短描述替代。'
    };
    const firstQueries = value.match(/^Each task's first (\d+) source-order queries$/);
    if (firstQueries) return `按源数据顺序选取每个任务的前 ${firstQueries[1]} 条查询。`;
    return translations[value] || value;
  }
  function appendSourceEntry(list, label, value) {
    if (value === undefined || value === null || value === '') return;
    list.append(el('dt', '', label)); const dd = el('dd');
    if (typeof value === 'string' && /^https?:\/\/[^\s]+$/i.test(value)) { const link = el('a', '', value); link.href = value; link.target = '_blank'; link.rel = 'noopener noreferrer'; dd.append(link); }
    else if (Array.isArray(value)) { const ul = el('ul', 'source-list'); value.forEach(item => ul.append(el('li', '', sourceText(item)))); dd.append(ul); }
    else dd.textContent = typeof value === 'object' ? JSON.stringify(value, null, 2) : String(sourceText(value));
    list.append(dd);
  }
  function fieldKeys() { return [...document.querySelectorAll('#field-options input:checked')].map(input => input.value); }
  function kValue() { return Number($('top-k').value); }
  function selectedQuery() { return state.queries.find(query => query.id === $('example-select').value) || null; }
  function fieldLabel(key) { return fieldNames[key] || (state.fields.find(field => field.key === key) || {}).label || key; }
  function ablationLabel(item, selected) {
    if (item.label === '原始文档' || (!selected.length && !(item.fields || []).length)) return '原始文档';
    const removed = selected.filter(key => !item.fields.includes(key));
    return removed.length ? `移除${removed.map(fieldLabel).join('、')}${(item.fields || []).length ? '' : '（仅原始文档）'}` : '当前配置';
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
  function errorMessage(error) {
    const message = error && typeof error.message === 'string' ? error.message : '请求失败';
    return /failed to fetch|fetch failed|networkerror|network request failed|load failed/i.test(message) ? '无法连接本地服务' : message.replace(/[。.!]+$/, '');
  }

  async function api(path, payload, key) {
    if (state.datasetKey && path.startsWith('/api/') && path !== '/api/datasets') path += `${path.includes('?') ? '&' : '?'}dataset=${encodeURIComponent(state.datasetKey)}`;
    if (key && state.requests[key]) state.requests[key].abort();
    const controller = new AbortController();
    if (key) state.requests[key] = controller;
    try {
      const response = await fetch(path, { method: payload ? 'POST' : 'GET', headers: payload ? { 'Content-Type': 'application/json' } : undefined, body: payload ? JSON.stringify(payload) : undefined, signal: controller.signal });
      let data;
      try { data = await response.json(); } catch (_) { throw new Error(`服务器未返回有效 JSON（HTTP ${response.status}）`); }
      if (!response.ok) throw new Error(typeof data.error === 'string' ? data.error : typeof data.detail === 'string' ? data.detail : `请求失败（HTTP ${response.status}）`);
      const fingerprint = response.headers.get('X-Dataset-Fingerprint');
      if (fingerprint) {
        Object.defineProperty(data, '_datasetFingerprint', { value: fingerprint });
        if (state.meta && /\/api\/(tools|tool)(?:\?|$)/.test(path) && fingerprint !== state.meta.dataset.fingerprint) throw new Error('数据文件已更新，请重新选择当前数据集');
      }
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
    document.querySelector('.methodology').hidden = name === 'profiles';
    if (state.initialized && name === 'profiles' && !state.tools.length) loadTools();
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
    if (state.evaluation) status('evaluate-status', '配置已修改，请重新运行评估。');
    if (state.selectedTool) renderTool(state.selectedTool, $('profile-detail'));
  }
  function markSearchStale() {
    if (state.search) status('search-status', '查询或配置已修改，请重新检索。');
  }
  $('select-all-fields').addEventListener('click', () => { document.querySelectorAll('#field-options input').forEach(input => { input.checked = true; }); updateFields(); });
  $('clear-fields').addEventListener('click', () => { document.querySelectorAll('#field-options input').forEach(input => { input.checked = false; }); updateFields(); });
  $('top-k').addEventListener('change', updateFields);
  $('enable-ablation').addEventListener('change', () => { if (state.evaluation) status('evaluate-status', '消融设置已修改，请重新运行评估。'); });

  function updatePairSwitch(query) {
    const id = state.meta?.dataset.kind === 'contrast_pairs' && query?.id.match(/^(p\d+)([ab])$/);
    const other = id && state.queries.find(item => item.id === id[1] + (id[2] === 'a' ? 'b' : 'a'));
    const button = $('switch-pair-query');
    $('pair-switch').hidden = !other;
    $('query-presets').hidden = Boolean(other);
    $('pair-id').textContent = other ? query.id : '';
    button.value = other ? other.id : '';
    button.textContent = other ? `切换到 ${other.id} 并检索 ↗` : '';
    $('pair-description').textContent = '';
    if (!other) return;
    const targetName = (current, paired) => {
      const target = current.relevant_ids.find(key => !paired.relevant_ids.includes(key));
      const tool = current.relevant_tools?.find(item => item.id === target);
      return tool ? translationForTool(tool)?.name || tool.name : target;
    };
    $('pair-description').textContent = `两次查询共用一个工具。切换后，另一项需求由“${targetName(query, other)}”改为“${targetName(other, query)}”。`;
  }
  $('switch-pair-query').addEventListener('click', () => {
    const nextId = $('switch-pair-query').value;
    if (!nextId || !state.initialized) return;
    $('example-select').value = nextId;
    updateQueryStatus();
    runSearch();
  });
  function updateQueryStatus() {
    const match = selectedQuery();
    updatePairSwitch(match);
    $('query-input').value = match ? match.text : '';
    const note = $('query-judgment');
    note.replaceChildren(el('span', 'query-judgment-count', match ? `已标注 ${match.relevant_ids.length} 个相关工具：` : '暂无可用示例查询'));
    if (match) {
      const answers = el('span', 'query-reference-tools'); answers.setAttribute('aria-label', '参考答案');
      const tools = new Map((match.relevant_tools || []).map(tool => [tool.id, tool]));
      match.relevant_ids.forEach((id, index) => {
        if (index) answers.append(document.createTextNode('、'));
        const tool = tools.get(id); const name = el('span', 'query-reference-tool', tool ? tool.name || id : id); name.dataset.toolId = id;
        const translated = tool && translationForTool(tool);
        if (translated && translated.name !== (tool.name || id)) {
          const translation = el('span', 'query-reference-translation', `（${translated.name}）`); translation.lang = 'zh-CN'; name.append(translation);
        }
        answers.append(name);
      });
      note.append(answers);
    }
    note.classList.toggle('unjudged', !match);
    const translation = translationForQuery(match);
    $('query-translation').textContent = translation; $('query-translation').hidden = !translation;
    $('query-translation').title = '中文对照仅供阅读；检索使用所选示例的原始查询';
  }
  $('example-select').addEventListener('change', () => {
    const query = state.queries.find(item => item.id === $('example-select').value);
    if (query) { $('query-input').value = query.text; updateQueryStatus(); markSearchStale(); }
  });

  function showSkeleton(target) { target.replaceChildren(...Array.from({ length: 3 }, () => el('div', 'skeleton'))); target.setAttribute('aria-busy', 'true'); }
  function renderSearchMetrics(metrics, target, k) {
    const block = el('div', `result-metrics${metrics ? '' : ' unjudged'}`);
    if (!metrics) return;
    else metricKeys.forEach(key => { const item = el('div'); item.title = `${metricTerms[key]}@${k}：${metricDescriptions[key]}`; item.append(el('span', '', metricNames[key]), el('strong', '', fmt(metrics[key]))); block.append(item); });
    target.append(block);
  }
  function renderResults(variant, target, data, isExpanded) {
    target.replaceChildren(); target.removeAttribute('aria-busy');
    renderSearchMetrics(variant.metrics, target, data.k);
    if (!variant.results || !variant.results.length) {
      const empty = el('div', 'empty-state'); empty.append(el('span', '', '⌕'), el('h3', '', '无检索结果'), el('p', '', '请选择其他示例查询')); target.append(empty); return;
    }
    variant.results.forEach(result => {
      const card = el('article', 'result-card');
      const top = el('div', 'result-top'); const nameWrap = el('div', 'result-name-wrap');
      const name = el('button', 'result-name', result.name || result.id); name.type = 'button'; name.title = '查看工具文档'; name.addEventListener('click', () => openToolDialog(result.id));
      nameWrap.append(name);
      const translated = translationForTool(result);
      if (translated) appendTranslation(nameWrap, translated.name, result.name, 'result-name-translation');
      top.append(el('span', 'rank-number', String(result.rank).padStart(2, '0')), nameWrap);
      if (typeof result.relevant === 'boolean') top.append(el('span', `relevance-badge${result.relevant ? '' : ' miss'}`, result.relevant ? '标注相关' : '未标注相关'));
      card.append(top, el('p', 'result-description', result.description || '暂无原始文档说明'));
      if (translated) appendTranslation(card, (translated.description_kind === 'summary' ? '中文摘要：' : '') + translated.description, result.description, 'result-description-translation');
      const details = el('details', 'evidence-details'); const summary = el('summary', '', '检索详情'); details.append(summary);
      const footer = el('div', 'result-footer'); footer.append(document.createTextNode('BM25 分数'), el('strong', '', fmt(result.score, 4)));
      details.append(el('p', 'result-id', result.id), footer);
      if (isExpanded) {
        const rawResult = data.raw.results.find(raw => raw.id === result.id);
        const change = data.rank_changes ? data.rank_changes[result.id] : undefined;
        let label, cls;
        if (typeof change === 'number' && Number.isFinite(change)) { label = change > 0 ? `↑ ${change} 位` : change < 0 ? `↓ ${Math.abs(change)} 位` : '排名不变'; cls = deltaClass(change); }
        else if (!rawResult) { label = `进入 Top ${data.k}`; cls = 'positive'; }
        else { label = '排名不变'; cls = 'neutral'; }
        summary.append(el('span', `rank-delta ${cls}`, label));
      }

      const terms = el('div', 'matched-terms'); terms.append(el('span', '', '匹配词项'));
      if (Array.isArray(result.matched_terms) && result.matched_terms.length) result.matched_terms.forEach(term => terms.append(el('span', 'term-pill', term)));
      else terms.append(el('span', '', '无匹配词项'));
      details.append(terms);
      if (result.evidence) {
        const evidence = el('div', 'evidence-sources');
        evidence.append(el('p', 'evidence-caveat', '词项交集不代表分数归因。'));
        const sources = [['原始文档', result.evidence.raw || []], ...Object.entries(result.evidence.fields || {}).map(([key, value]) => [fieldLabel(key), value])];
        sources.forEach(([label, matches]) => { const row = el('div', 'evidence-row'); row.append(el('strong', '', label)); const tokens = el('span'); if (Array.isArray(matches) && matches.length) matches.forEach(term => tokens.append(el('span', 'term-pill', term))); else tokens.textContent = '无匹配词项'; row.append(tokens); evidence.append(row); });
        details.append(evidence);
      }
      card.append(details); target.append(card);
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
    const hasTranslations = union.some(id => { const tool = byExpanded.get(id) || byRaw.get(id); const translated = translationForTool(tool); return translated && translated.name !== (tool.name || id); });
    const rows = Math.max(raw.length, expanded.length); const step = hasTranslations ? (rows > 10 ? 43 : 52) : (rows > 10 ? 27 : 39); const top = 57; const height = top + rows * step + 68;
    const svg = svgEl('svg', { viewBox: `0 0 900 ${height}`, role: 'group', 'aria-label': `Top ${data.k} 排名变化，点击工具名称查看文档` });
    svg.append(svgEl('text', { x: 22, y: 20, class: 'flow-column-label' }, '原始文档'), svgEl('text', { x: 624, y: 20, class: 'flow-column-label' }, '扩展文档'));
    for (let i = 0; i < rows; i++) svg.append(svgEl('line', { x1: 18, y1: top + i * step + step / 2, x2: 878, y2: top + i * step + step / 2, class: 'flow-grid' }));
    const outY = height - 31;
    svg.append(svgEl('text', { x: 306, y: outY + 4, class: 'flow-outside-label', 'text-anchor': 'end' }, `前 ${data.k} 名之外`), svgEl('text', { x: 619, y: outY + 4, class: 'flow-outside-label' }, `前 ${data.k} 名之外`));
    const paths = svgEl('g', { class: 'flow-paths' }); const nodes = svgEl('g', { class: 'flow-nodes' });

    union.forEach(id => {
      const left = byRaw.get(id); const right = byExpanded.get(id); const result = right || left; const translated = translationForTool(result); const displayName = bilingualToolName(result);
      const y1 = left ? top + (left.rank - 1) * step : outY; const y2 = right ? top + (right.rank - 1) * step : outY;
      const relevant = result.relevant === true; const className = `flow-path${relevant ? ' is-relevant' : ''}${!left || !right ? ' is-outside' : ''}`;
      const path = svgEl('path', { d: `M 325 ${y1} C 430 ${y1}, 495 ${y2}, 600 ${y2}`, class: className });
      path.append(svgEl('title', {}, `${displayName}：${left ? '原始文档第 ' + left.rank : '原始文档结果未显示'} → ${right ? '扩展文档第 ' + right.rank : '扩展文档结果未显示'}`));
      paths.append(path); const group = svgEl('g', { class: `flow-tool${relevant ? ' is-relevant' : ''}`, tabindex: 0, role: 'button', 'data-tool-id': id, 'aria-label': `查看 ${displayName} 的工具文档` });
      function addSide(item, x, y, isRight) {
        if (!item) return;
        group.append(svgEl('circle', { cx: x, cy: y, r: 4.4, class: 'flow-node' }));
        const name = item.name || id; const cropped = name.length > 28 ? name.slice(0, 27) + '…' : name;
        group.append(svgEl('text', { x: isRight ? 622 : 22, y: y + 4, class: 'flow-tool-label' }, `${String(item.rank).padStart(2, '0')}  ${cropped}`));
        if (translated && translated.name !== name) {
          const chinese = translated.name.length > 20 ? translated.name.slice(0, 19) + '…' : translated.name;
          group.append(svgEl('text', { x: isRight ? 646 : 46, y: y + 20, class: 'flow-tool-translation', lang: 'zh-CN' }, chinese));
        }
      }
      addSide(left, 325, y1, false); addSide(right, 600, y2, true);
      const highlight = active => { svg.classList.toggle('has-highlight', active); path.classList.toggle('highlighted', active); group.classList.toggle('highlighted', active); };
      group.addEventListener('mouseenter', () => highlight(true)); group.addEventListener('mouseleave', () => highlight(false)); group.addEventListener('focus', () => highlight(true)); group.addEventListener('blur', () => highlight(false));
      group.addEventListener('click', () => openToolDialog(id)); group.addEventListener('keydown', event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); openToolDialog(id); } });
      if (data.rank_positions && data.rank_positions[id]) { const position = data.rank_positions[id]; group.append(svgEl('title', {}, `${displayName}。完整排名：原始文档第 ${position.raw} 名，扩展文档第 ${position.expanded} 名`)); }
      nodes.append(group);
    });
    svg.append(paths, nodes); $('rank-flow').replaceChildren(svg);
    const overlap = raw.filter(result => byExpanded.has(result.id)).length;
    const improved = expanded.filter(result => typeof data.rank_changes[result.id] === 'number' && data.rank_changes[result.id] > 0).length;
    const fallen = expanded.filter(result => typeof data.rank_changes[result.id] === 'number' && data.rank_changes[result.id] < 0).length;
    const newcomers = expanded.filter(result => !byRaw.has(result.id)).length;
    $('rank-flow-stats').replaceChildren();
    [[overlap, '共同结果', ''], [improved, '排名上升', 'positive'], [fallen, '排名下降', 'negative'], [newcomers, '新进入 Top-K', '']].forEach(([value, label, cls]) => { const item = el('div', 'flow-stat'); item.append(el('strong', cls, value), el('span', '', label)); $('rank-flow-stats').append(item); });
  }
  function renderAblationChart(data) {
    const ablations = data.ablations || []; $('ablation-chart-section').hidden = !ablations.length;
    $('ablation-chart').replaceChildren(); if (!ablations.length) { $('ablation-chart-summary').textContent = ''; return; }
    const metric = $('ablation-metric').value;
    const reference = document.querySelector('input[name="ablation-baseline"]:checked').value === 'raw' ? 'raw' : 'expanded';
    const baselineName = reference === 'raw' ? '原始文档' : '当前配置';
    const baseline = Number(data[reference][metric]);
    $('ablation-chart-title').textContent = `消融结果：相对${baselineName}`;
    // Both references come from this saved evaluation, never the edited controls.
    const changes = ablations.map(item => Number(item.metrics[metric]) - baseline);
    const range = Math.max(0.01, ...changes.map(Math.abs));
    const scope = metric === 'pair_order' ? '全部候选' : `Top ${data.k}`;
    $('ablation-chart-summary').textContent = `${metricNames[metric]}，${scope}，相对${baselineName}，基准值 ${fmt(baseline)}。`;
    const height = 43 + ablations.length * 61;
    const svg = svgEl('svg', { viewBox: `0 0 1000 ${height}`, role: 'group', 'aria-label': `${metricNames[metric]}相对${baselineName}的变化，基准值为 ${fmt(baseline)}`, 'aria-describedby': 'ablation-chart-summary' });
    const zeroX = 535; const maxWidth = 185;
    svg.append(svgEl('text', { x: 4, y: 16, class: 'ablation-svg-axis' }, '字段组合 / 保留字段'), svgEl('text', { x: 350, y: 16, class: 'ablation-svg-axis' }, '低于基准'), svgEl('text', { x: zeroX, y: 16, 'text-anchor': 'middle', class: 'ablation-svg-axis' }, '0'), svgEl('text', { x: 720, y: 16, 'text-anchor': 'end', class: 'ablation-svg-axis' }, '高于基准'), svgEl('text', { x: 850, y: 16, 'text-anchor': 'end', class: 'ablation-svg-axis' }, '指标值'), svgEl('text', { x: 988, y: 16, 'text-anchor': 'end', class: 'ablation-svg-axis' }, '变化量'));
    [zeroX - maxWidth, zeroX - maxWidth / 2, zeroX + maxWidth / 2, zeroX + maxWidth].forEach(x => svg.append(svgEl('line', { x1: x, y1: 28, x2: x, y2: height - 8, class: 'ablation-svg-grid' })));
    svg.append(svgEl('line', { x1: zeroX, y1: 27, x2: zeroX, y2: height - 8, class: 'ablation-svg-zero' }));
    ablations.forEach((item, index) => {
      const score = Number(item.metrics[metric]); const value = changes[index]; const y = 49 + index * 61; const end = zeroX + value / range * maxWidth; const cls = deltaClass(value);
      const name = ablationLabel(item, data.fields); const kept = (item.fields || []).map(fieldLabel).join('、') || '仅原始文档';
      const allMetrics = batchKeys(data).filter(key => key in item.metrics).map(key => `${metricNames[key]} ${fmt(item.metrics[key])}，相对${baselineName} ${deltaText(item.metrics[key] - data[reference][key])}`).join('；');
      const description = `${name}。保留字段：${kept}。${allMetrics}。`;
      const group = svgEl('g', { class: 'ablation-svg-row', tabindex: 0, role: 'img', 'aria-label': description, 'data-value': score, 'data-delta': value, 'data-baseline': baseline, 'data-metric': metric, 'data-reference': reference });
      group.append(svgEl('text', { x: 4, y: y + 4, class: 'ablation-svg-label' }, name.length > 26 ? name.slice(0, 25) + '…' : name));
      group.append(svgEl('text', { x: 4, y: y + 23, class: 'ablation-svg-fields' }, kept.length > 26 ? kept.slice(0, 25) + '…' : kept));
      group.append(svgEl('line', { x1: zeroX, y1: y, x2: end, y2: y, class: `ablation-svg-bar ${cls}` }));
      group.append(svgEl('circle', { cx: end, cy: y, r: 5.5, class: `ablation-svg-dot ${cls}` }));
      group.append(svgEl('text', { x: 850, y: y + 4, 'text-anchor': 'end', class: 'ablation-svg-score' }, fmt(score)));
      group.append(svgEl('text', { x: 988, y: y + 4, 'text-anchor': 'end', class: `ablation-svg-value ${cls}` }, deltaText(value)));
      group.append(svgEl('title', {}, description)); svg.append(group);
    });
    $('ablation-chart').append(svg);
  }
  $('ablation-metric').addEventListener('change', () => { if (state.evaluation) renderAblationChart(state.evaluation); });
  document.querySelectorAll('input[name="ablation-baseline"]').forEach(input => input.addEventListener('change', () => { if (state.evaluation) renderAblationChart(state.evaluation); }));

  function renderSearch(data) {
    renderRankFlow(data);
    renderResults(data.raw, $('raw-results'), data, false);
    renderResults(data.expanded, $('expanded-results'), data, true);
    const summary = $('search-summary'); summary.replaceChildren(); summary.hidden = false;
    const record = el('details', 'run-record'); record.append(el('summary', 'type-subheading', '检索记录'));
    const list = el('dl');
    const items = [['查询', data.query], ['返回数量', `Top ${data.k}`], ['扩展字段', data.fields.map(fieldLabel).join('、') || '未启用'], ['耗时', `${fmt(data.timing_ms, 1)} ms`]];
    if (data.judgment && data.judgment.source) items.push(['标注来源', { 'dataset qrels': '数据集相关性标注（qrels）', 'unjudged custom query': '未标注查询' }[data.judgment.source] || data.judgment.source]);
    items.forEach(([label, value]) => list.append(el('dt', '', label), el('dd', '', value)));
    record.append(list); summary.append(record);
    if (Array.isArray(data.warnings)) data.warnings.forEach(warning => summary.append(el('span', 'summary-warning', warning)));
    $('export-search').disabled = false;
  }
  async function runSearch(event) {
    if (event) event.preventDefault();
    if (!state.initialized) return;
    const match = selectedQuery(); const query = match ? match.text.trim() : '';
    if (!query) { status('search-status', '暂无可用示例查询。', 'error'); return; }
    $('query-input').value = match.text;
    const seq = nextSequence('search');
    const payload = { query, k: kValue(), fields: fieldKeys() }; if (match) payload.query_id = match.id;
    busy('search-button', true, '检索', '正在检索…'); status('search-status', '正在检索…', 'busy');
    $('export-search').disabled = true; $('search-summary').hidden = true;
    $('rank-flow-section').hidden = true;
    showSkeleton($('raw-results')); showSkeleton($('expanded-results'));
    try {
      const data = await api('/api/search', payload, 'search');
      if (seq !== state.sequences.search) return;
      await prepareTranslations([...(data.raw.results || []), ...(data.expanded.results || [])]);
      if (seq !== state.sequences.search) return;
      if (data.dataset.fingerprint !== state.meta.dataset.fingerprint) throw new Error('数据文件已更新，请重新选择当前数据集');
      state.search = data; renderSearch(data); status('search-status');
      if (query !== $('query-input').value.trim() || payload.k !== kValue() || payload.fields.join('|') !== fieldKeys().join('|')) markSearchStale();
    } catch (error) {
      if (error.name === 'AbortError' || seq !== state.sequences.search) return;
      status('search-status', `检索失败：${errorMessage(error)}`, 'error');
      if (state.search) renderSearch(state.search);
      else['raw-results', 'expanded-results'].forEach(id => { $(id).replaceChildren(el('div', 'empty-state', '暂时无法检索，请重试')); $(id).removeAttribute('aria-busy'); });
    } finally { if (seq === state.sequences.search) busy('search-button', false, '检索', '正在检索…'); }
  }
  $('search-form').addEventListener('submit', runSearch);
  $('query-input').addEventListener('keydown', event => { if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') runSearch(event); });

  function metricCell(raw, expanded, change) {
    const td = el('td', 'table-metric'); td.append(document.createTextNode(`${fmt(raw)} → ${fmt(expanded)}`), el('small', deltaClass(change), deltaText(change))); return td;
  }
  function reopenQuery(data, id) {
    // Return to the exact field selection and cutoff used in this evaluation.
    $('top-k').value = String(data.k);
    document.querySelectorAll('#field-options input').forEach(input => { input.checked = data.fields.includes(input.value); });
    updateFields();
    $('example-select').value = id;
    updateQueryStatus();
    activateTab('search');
    $('query-input').focus({ preventScroll: true });
    runSearch();
    const reduced = typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    $('search-form').scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
  }
  function renderEvaluation(data) {
    $('evaluation-content').hidden = false; $('evaluation-empty').hidden = true;
    $('export-evaluation-json').disabled = false; $('export-evaluation-csv').disabled = false;
    const stats = data.pair_diagnostics;
    $('evaluation-summary').textContent = stats
      ? `${data.query_count} 条查询，共 ${stats.pairs} 组，Top ${data.k}。前三项按查询统计，后两项按组统计。`
      : `${data.query_count} 条查询，Top ${data.k}，等权宏平均`;
    $('evaluation-metrics').classList.toggle('is-paired', Boolean(stats));
    $('evaluation-metrics').replaceChildren();
    batchKeys(data).forEach(key => {
      const card = el('article', 'metric-card'); const header = el('div', 'metric-card-heading');
      card.dataset.metric = key;
      if (pairKeys.includes(key)) {
        card.title = metricDescriptions[key].replace('前 K 名', '前 ' + data.k + ' 名');
      } else {
        card.title = `${metricTerms[key]}@${data.k}：${metricDescriptions[key]}`;
      }
      card.setAttribute('aria-label', `${metricNames[key]}。${card.title}`);
      header.append(el('h3', 'type-item-title', metricNames[key]), el('span', `metric-change ${deltaClass(data.delta[key])}`, deltaText(data.delta[key])));
      const bar = el('div', 'metric-bar'); const fill = el('span'); fill.style.width = `${Math.max(0, Math.min(1, Number(data.expanded[key]) || 0)) * 100}%`; bar.append(fill);
      card.append(header, el('div', 'metric-main', fmt(data.expanded[key])), el('div', 'metric-baseline', `原始 ${fmt(data.raw[key])} → 扩展 ${fmt(data.expanded[key])}`), bar); $('evaluation-metrics').append(card);
    });
    $('per-query-body').replaceChildren();
    (data.per_query || []).forEach(query => {
      const queryLabel = data.pair_diagnostics ? `${query.id}  ${query.text}` : query.text;
      const row = el('tr'); row.dataset.queryId = query.id; const first = el('td', '', queryLabel); first.title = `${(query.relevant_ids || []).length} 个标注相关工具`;
      const translated = translationForQuery(query); if (translated) appendTranslation(first, translated, query.text, 'evaluation-query-translation'); row.append(first);
      const raw = query.raw.metrics || query.raw; const expanded = query.expanded.metrics || query.expanded; const changes = query.delta.metrics || query.delta;
      metricKeys.forEach(key => row.append(metricCell(raw[key], expanded[key], changes[key])));
      const last = el('td'); const button = el('button', 'table-view', '对照 ↗'); button.type = 'button'; button.setAttribute('aria-label', `检索对照：${query.text}${translated ? `（${translated}）` : ''}`);
      button.addEventListener('click', () => reopenQuery(data, query.id)); last.append(button); row.append(last); $('per-query-body').append(row);
    });
    renderAblationChart(data);
    $('ablation-section').hidden = !Array.isArray(data.ablations) || !data.ablations.length;

  }
  async function runEvaluation() {
    if (!state.initialized) return;
    const seq = nextSequence('evaluation'); const payload = { k: kValue(), fields: fieldKeys(), ablation: $('enable-ablation').checked };
    busy('evaluate-button', true, '运行评估', '正在评估…'); status('evaluate-status', '正在运行批量评估…', 'busy');
    $('evaluation-content').setAttribute('aria-busy', 'true');
    try {
      const data = await api('/api/evaluate', payload, 'evaluation');
      if (seq !== state.sequences.evaluation) return;
      if (data.dataset.fingerprint !== state.meta.dataset.fingerprint) throw new Error('数据文件已更新，请重新选择当前数据集');
      // An already-running server may supply group IDs without their rates.
      const stats = data.pair_diagnostics;
      if (stats && data.raw.pair_coverage === undefined) {
        for (const [key, ids] of [['pair_coverage', 'both_complete'], ['pair_order', 'both_preferred']]) {
          for (const side of ['raw', 'expanded']) data[side][key] = stats[side][ids].length / stats.pairs;
          data.delta[key] = data.expanded[key] - data.raw[key];
        }
      }
      state.evaluation = data; renderEvaluation(data); status('evaluate-status');
      if (payload.k !== kValue() || payload.fields.join('|') !== fieldKeys().join('|') || payload.ablation !== $('enable-ablation').checked) status('evaluate-status', '运行期间配置已修改，请重新运行评估。');
    } catch (error) { if (error.name !== 'AbortError' && seq === state.sequences.evaluation) status('evaluate-status', `评估失败：${errorMessage(error)}`, 'error'); }
    finally { if (seq === state.sequences.evaluation) { busy('evaluate-button', false, '运行评估', '正在评估…'); $('evaluation-content').removeAttribute('aria-busy'); } }
  }
  $('evaluate-button').addEventListener('click', runEvaluation);

  function renderTool(tool, target, dialog = false) {
    target.replaceChildren(); if (dialog) target.dataset.toolId = tool.id;
    const heading = el('div', 'tool-detail-heading'); const title = el('div'); const h = el('h2', 'type-title', tool.name || tool.id); if (dialog) h.id = 'dialog-title';
    title.append(h);
    const translated = translationForTool(tool); if (translated) appendTranslation(title, translated.name, tool.name, 'tool-name-translation');
    title.append(el('p', 'tool-id', tool.id)); heading.append(title); if (tool.category) { const category = el('span', 'category-tag', categoryLabel(tool.category)); category.title = tool.category; heading.append(category); } target.append(heading);
    const original = el('section', 'detail-section'); const originalLabel = el('h3', 'detail-section-label type-heading', '原始文档');
    original.append(originalLabel, el('p', 'detail-description', tool.description || '暂无原始文档说明'));
    if (translated) appendTranslation(original, (translated.description_kind === 'summary' ? '中文摘要：' : '') + translated.description, tool.description, 'detail-translation');
    if (tool.raw_text && tool.raw_text !== tool.description) { const details = el('details', 'raw-document'); details.append(el('summary', '', '完整原始文档'), el('pre', '', tool.raw_text)); original.append(details); }
    target.append(original);
    const expanded = el('section', 'detail-section'); const expandedLabel = el('h3', 'detail-section-label type-heading', '扩展字段'); expanded.append(expandedLabel);
    const profile = tool.profile || {}; const keys = [...new Set([...state.fields.map(field => field.key), ...Object.keys(profile)])].filter(key => profile[key] !== undefined);
    if (!keys.length) expanded.append(el('p', 'detail-description', '暂无扩展字段'));
    keys.forEach(key => {
      const block = el('section', 'profile-field'); block.dataset.fieldKey = key; const h3 = el('h3', 'type-item-title', fieldLabel(key));
      if (fieldKeys().includes(key)) h3.append(el('span', '', '已启用')); block.append(h3);
      const value = profile[key];
      if (Array.isArray(value)) { const ul = el('ul'); value.forEach(item => ul.append(el('li', '', typeof item === 'object' ? JSON.stringify(item) : item))); if (value.length) block.append(ul); else block.append(el('p', '', '暂无内容')); }
      else block.append(el('p', '', typeof value === 'object' ? JSON.stringify(value, null, 2) : value || '暂无内容'));
      const fieldTranslation = translationForProfile(tool, translated, key);
      if (fieldTranslation !== null) {
        appendTranslation(block, Array.isArray(fieldTranslation) ? fieldTranslation.join('、') : fieldTranslation, Array.isArray(value) ? value.join('、') : value, 'detail-translation profile-field-translation');
      }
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
      await prepareTranslations([tool.tool || tool]);
      if (seq !== state.sequences.tool) return;
      state.selectedTool = tool.tool || tool; renderTool(state.selectedTool, $('profile-detail')); status('profiles-status');
    } catch (error) { if (error.name !== 'AbortError' && seq === state.sequences.tool) status('profiles-status', `工具详情加载失败：${errorMessage(error)}`, 'error'); }
    finally { if (seq === state.sequences.tool) $('profile-detail').removeAttribute('aria-busy'); }
  }
  async function loadTools() {
    if (!state.initialized) return;
    const seq = nextSequence('tools'); nextSequence('tool'); if (state.requests.tool) state.requests.tool.abort(); $('profile-detail').removeAttribute('aria-busy'); status('profiles-status', '正在加载工具目录…', 'busy');
    try {
      const query = $('profile-search').value.trim();
      const data = await api('/api/tools', undefined, 'tools');
      if (seq !== state.sequences.tools) return;
      await prepareTranslations(data.tools || []);
      if (seq !== state.sequences.tools) return;
      state.tools = (data.tools || []).filter(tool => catalogMatches(tool, query)); $('profile-list').replaceChildren(); $('profile-result-count').textContent = `${state.tools.length} 项`;
      state.tools.forEach(tool => {
        const button = el('button', 'profile-item'); button.type = 'button'; button.dataset.toolId = tool.id;
        const active = state.selectedTool && state.selectedTool.id === tool.id; button.classList.toggle('active', Boolean(active)); button.setAttribute('aria-pressed', String(Boolean(active)));
        button.append(el('strong', '', tool.name || tool.id)); const translated = translationForTool(tool); if (translated) appendTranslation(button, translated.name, tool.name, 'profile-name-translation'); button.title = tool.category ? `${categoryLabel(tool.category)}${categoryLabel(tool.category) !== tool.category ? `（${tool.category}）` : ''}` : tool.id; button.addEventListener('click', () => selectTool(tool.id)); $('profile-list').append(button);
      });
      status('profiles-status');
      if (!state.tools.length) { $('profile-list').append(el('div', 'empty-state', '没有找到匹配工具')); state.selectedTool = null; $('profile-detail').replaceChildren(el('div', 'empty-state', '请修改关键词或清空筛选条件')); $('profile-detail').removeAttribute('aria-busy'); }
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
    $('dialog-content').dataset.toolId = id;
    const seq = nextSequence('dialog'); const title = el('h2', 'type-title', '正在加载工具详情…'); title.id = 'dialog-title'; $('dialog-content').replaceChildren(title); showDialog();
    try { const data = await api(`/api/tool?id=${encodeURIComponent(id)}`, undefined, 'dialog'); if (seq !== state.sequences.dialog) return; await prepareTranslations([data.tool || data]); if (seq === state.sequences.dialog) renderTool(data.tool || data, $('dialog-content'), true); }
    catch (error) { if (error.name !== 'AbortError' && seq === state.sequences.dialog) { title.textContent = '工具详情加载失败'; $('dialog-content').append(el('p', 'detail-description', errorMessage(error))); } }
  }
  $('dataset-info').addEventListener('click', () => {
    if (!state.meta) return;
    if (state.requests.dialog) state.requests.dialog.abort(); nextSequence('dialog');
    delete $('dialog-content').dataset.toolId;
    const dataset = state.meta.dataset || {};
    const section = el('section', 'dataset-detail'); const title = el('h2', 'type-title', '数据来源'); title.id = 'dialog-title'; section.append(title);
    const overview = el('section', 'source-section'); overview.append(el('h3', 'type-heading', '数据概况'));
    const overviewList = el('dl', 'source-overview');
    [['数据集', datasetLabel(dataset)], ['数据规模', `${dataset.tool_count} 个工具，${dataset.query_count} 条已标注查询`], ['数据语言', dataset.language ? ({ en: '英语（en）', zh: '中文（zh）' }[dataset.language] || dataset.language) : null]].forEach(([label, value]) => appendSourceEntry(overviewList, label, value));
    overview.append(overviewList);
    const provenance = el('details', 'source-disclosure source-provenance'); provenance.append(el('summary', 'type-control', '来源与校验信息'));
    const list = el('dl');
    const rows = [['数据标识', dataset.id], ['来源', dataset.source], ['上游提交', dataset.upstream_commit], ['版本', dataset.version], ['数据指纹（SHA-256）', dataset.fingerprint]];
    rows.forEach(([label, value]) => appendSourceEntry(list, label, value)); provenance.append(list);
    overview.append(provenance); section.append(overview);

    const usage = el('section', 'source-section source-import-guide'); usage.append(el('h3', 'type-heading', '导入与使用'));
    usage.append(el('p', '', '官方数据导入为可选步骤，固定包含 262 个工具和 36 条查询。教学样例无需联网或安装第三方运行依赖。'));
    usage.append(el('p', '', '首次导入需要联网。请在项目根目录运行以下命令，并始终使用同一个 Python 环境。'));
    const steps = el('ol', 'source-steps');
    for (const [description, command] of [
      ['安装读取官方数据所需的 pyarrow。', 'python3 -m pip install pyarrow==25.0.1'],
      ['下载并导入官方数据。导入器会保留本地缓存，已缓存的文件无需重复下载。', 'python3 data/import_official.py'],
      ['尚未启动服务时，运行以下命令。', 'python3 app.py']
    ]) { const step = el('li'); step.append(el('p', '', description), el('pre', 'source-command type-code', command)); steps.append(step); }
    usage.append(steps, el('p', '', '不指定 --dataset 时，应用优先使用完整且兼容的官方数据，否则使用教学样例。导入完成后的检索与评估可离线运行。')); section.append(usage);

    const faq = el('section', 'source-section source-faq'); faq.append(el('h3', 'type-heading', '常见问题'));
    const refresh = el('details', 'source-disclosure source-refresh-help'); refresh.append(el('summary', 'type-control', '导入后如何使用官方数据？'));
    refresh.append(el('p', '', '服务已运行时，无需再次启动。导入完成后刷新页面，再从“当前数据”中选择“官方 Tool-REX”。'));
    refresh.append(el('p', '', '如果重新导入了正在使用的官方数据，请先切换到“原创教学样例”，再切回“官方 Tool-REX”，以重新读取数据。切换会清空上一轮检索和评估结果。'));
    const certificates = el('details', 'source-disclosure source-certificate-help'); certificates.append(el('summary', 'type-control', 'macOS 出现 CERTIFICATE_VERIFY_FAILED'));
    certificates.append(el('p', '', '仅在出现此证书校验错误时，先检查运行导入命令的 Python 路径和版本。'));
    certificates.append(el('pre', 'source-command type-code', 'python3 -c "import sys; print(sys.executable); print(sys.version)"'));
    certificates.append(el('p', '', '如果解释器来自 python.org 安装包，请在“应用程序”中打开对应版本的 Python 文件夹，双击 Install Certificates.command。将下方路径中的 X.Y 替换为实际主次版本号；不要使用其他版本的脚本。'));
    certificates.append(el('pre', 'source-command source-script-path type-code', '/Applications/Python X.Y/Install Certificates.command'));
    const documentation = el('p'); const link = el('a', '', 'Python 官方 macOS 安装说明'); link.href = 'https://docs.python.org/3/using/mac.html#installation-steps'; link.target = '_blank'; link.rel = 'noopener noreferrer'; documentation.append(link); certificates.append(documentation);
    certificates.append(el('p', '', '其他 Python 发行版应按各自的安装说明修复证书。修复后重新运行导入命令，并保留 HTTPS 证书校验；不要通过关闭 SSL 验证绕过错误。'));
    faq.append(refresh, certificates); section.append(faq);
    $('dialog-content').replaceChildren(section); showDialog();
  });
  $('methodology-toggle').addEventListener('click', () => { const expanded = $('methodology-toggle').getAttribute('aria-expanded') === 'true'; $('methodology-toggle').setAttribute('aria-expanded', String(!expanded)); $('methodology-content').hidden = expanded; document.querySelector('.disclosure-plus').textContent = expanded ? '+' : '−'; });

  function download(content, filename, type) {
    const blob = new Blob([content], { type }); const url = URL.createObjectURL(blob); const anchor = el('a'); anchor.href = url; anchor.download = filename; document.body.append(anchor); anchor.click(); anchor.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function timestamp() { return new Date().toISOString().replace(/[:.]/g, '-'); }
  $('export-search').addEventListener('click', () => { if (state.search) download(JSON.stringify({ exported_at: new Date().toISOString(), dataset: state.search.dataset, result: state.search }, null, 2), `tool-rex-search-${timestamp()}.json`, 'application/json;charset=utf-8'); });
  $('export-evaluation-json').addEventListener('click', () => { if (state.evaluation) download(JSON.stringify({ exported_at: new Date().toISOString(), ...state.evaluation }, null, 2), `tool-rex-evaluation-${timestamp()}.json`, 'application/json;charset=utf-8'); });
  function csvCell(value) {
    let text = value === undefined || value === null ? '' : String(value);
    // Keep spreadsheet applications from treating dataset strings as executable formulas.
    if (/^[=+@\-\t\r]/.test(text) && typeof value !== 'number') text = `'${text}`;
    return `"${text.replace(/"/g, '""')}"`;
  }
  $('export-evaluation-csv').addEventListener('click', () => {
    const data = state.evaluation; if (!data) return;
    const keys = batchKeys(data);
    const rows = [['record_type', 'id', 'query_or_label', 'k', 'fields',
      ...keys.flatMap(key => [`raw_${key}`, `expanded_${key}`, `delta_${key}`])]];
    rows.push(['macro', '', 'macro average', data.k, data.fields.join('|'), ...keys.flatMap(key => [data.raw[key], data.expanded[key], data.delta[key]])]);
    (data.per_query || []).forEach(query => {
      const raw = query.raw.metrics || query.raw; const expanded = query.expanded.metrics || query.expanded; const changes = query.delta.metrics || query.delta;
      // A single query has no pair-level rate. Its group columns stay empty.
      rows.push(['query', query.id, query.text, data.k, data.fields.join('|'), ...keys.flatMap(key => [raw[key], expanded[key], changes[key]])]);
    });
    (data.ablations || []).forEach(ablation => rows.push(['ablation', '', ablation.label, data.k, (ablation.fields || []).join('|'), ...keys.flatMap(key => [data.raw[key], ablation.metrics[key], ablation.delta ? ablation.delta[key] : ''])]));
    rows[0].push('dataset_id', 'dataset_fingerprint');
    rows.slice(1).forEach(row => row.push(data.dataset.id, data.dataset.fingerprint));
    download('\uFEFF' + rows.map(row => row.map(csvCell).join(',')).join('\r\n'), `tool-rex-evaluation-${timestamp()}.csv`, 'text/csv;charset=utf-8');
  });

  $('show-translations').addEventListener('change', () => {
    state.showTranslations = $('show-translations').checked;
    renderQueryOptions(); updateQueryStatus();
    if (state.search) { renderRankFlow(state.search); renderResults(state.search.raw, $('raw-results'), state.search, false); renderResults(state.search.expanded, $('expanded-results'), state.search, true); }
    if (state.evaluation) renderEvaluation(state.evaluation);
    if (state.selectedTool) renderTool(state.selectedTool, $('profile-detail'));
    if (state.tools.length) loadTools();
    if ($('detail-dialog').open && $('dialog-content').dataset.toolId) openToolDialog($('dialog-content').dataset.toolId);
  });

  function resetDatasetView() {
    state.initialized = false;
    for (const controller of Object.values(state.requests)) controller.abort();
    for (const key of ['search', 'evaluation', 'tools', 'tool', 'dialog', 'meta', 'queries', 'datasets']) nextSequence(key);
    clearTimeout(profileTimer);
    state.meta = null; state.search = null; state.evaluation = null; state.tools = []; state.selectedTool = null;
    state.queries = []; state.fields = []; state.sourceHashes = new Map();
    if ($('detail-dialog').open) $('detail-dialog').close();
    delete $('dialog-content').dataset.toolId; $('dialog-content').replaceChildren();
    for (const id of ['example-select', 'query-presets', 'field-options', 'profile-list', 'profile-detail', 'search-summary', 'rank-flow', 'evaluation-metrics', 'per-query-body', 'ablation-chart']) $(id).replaceChildren();
    for (const id of ['raw-results', 'expanded-results']) { $(id).replaceChildren(el('div', 'empty-state', '等待数据加载')); $(id).removeAttribute('aria-busy'); }
    for (const id of ['profile-detail', 'evaluation-content']) $(id).removeAttribute('aria-busy');
    $('evaluation-content').hidden = true; $('evaluation-empty').hidden = false;
    $('search-summary').hidden = true; $('rank-flow-section').hidden = true;
    $('export-search').disabled = true;
    $('export-evaluation-json').disabled = true; $('export-evaluation-csv').disabled = true;
    $('example-select').disabled = true; $('profile-search').disabled = true;
    $('profile-search').value = ''; $('profile-result-count').textContent = '0 项';
    $('tool-count').textContent = '—'; $('query-count').textContent = '—';
    busy('search-button', true, '检索', '正在加载…'); busy('evaluate-button', true, '运行评估', '正在加载…');
    for (const id of ['search-status', 'evaluate-status', 'profiles-status']) status(id);
    updateQueryStatus();
  }
  function renderDatasetOptions(catalog) {
    $('dataset-select').replaceChildren();
    for (const item of catalog.datasets || []) {
      const option = el('option', '', item.available ? item.label : (item.error || `${item.label}不可用`));
      option.value = item.key; option.disabled = !item.available; $('dataset-select').append(option);
    }
    $('dataset-select').value = state.datasetKey || catalog.default_dataset;
    const official = (catalog.datasets || []).find(item => item.key === 'official');
    $('dataset-availability').textContent = official && !official.available ? official.error || '官方数据集未导入' : '';
  }
  $('dataset-select').addEventListener('change', () => initialize($('dataset-select').value));

  async function initialize(datasetKey = state.datasetKey) {
    const seq = nextSequence('dataset'); state.datasetKey = datasetKey;
    resetDatasetView(); status('global-status', '正在加载数据…', 'busy');
    try {
      const [meta, queryData, translationMaps, catalog] = await Promise.all([api('/api/meta', undefined, 'meta'), api('/api/queries', undefined, 'queries'), Promise.all(['/static/translations-demo.json', '/static/translations-official.json'].map(path => api(path).catch(() => null))), api('/api/datasets', undefined, 'datasets')]);
      if (seq !== state.sequences.dataset) return;
      if (queryData._datasetFingerprint && queryData._datasetFingerprint !== meta.dataset.fingerprint) throw new Error('数据文件已更新，请重新选择当前数据集');
      state.translations = translationMaps.filter(map => map && map.locale === 'zh-CN');
      state.meta = meta; state.queries = queryData.queries || []; state.fields = meta.fields || [];
      await Promise.all([prepareTranslations(state.queries, 'queries'), prepareTranslations(state.queries.flatMap(query => query.relevant_tools || []))]);
      if (seq !== state.sequences.dataset) return;
      renderDatasetOptions(catalog);
      $('tool-count').textContent = meta.dataset.tool_count;
      $('query-count').textContent = meta.dataset.query_count;
      $('top-k').replaceChildren(); (meta.k_values || [1, 3, 5, 10, 20]).forEach(value => { const option = el('option', '', `Top ${value}`); option.value = value; option.selected = value === 5; $('top-k').append(option); });
      $('field-options').replaceChildren(); state.fields.forEach(field => {
        const label = el('label', 'field-option'); label.title = { function: '工具功能及输入、输出说明', tags: '主题关键词与相关术语', when_to_use: '适用任务与使用条件', limitation: '能力边界与限制条件' }[field.key] || field.description || field.label;
        const input = el('input'); input.type = 'checkbox'; input.value = field.key; input.checked = (meta.default_fields || []).includes(field.key); input.addEventListener('change', updateFields);
        const text = el('span', '', fieldLabel(field.key)); label.append(input, text); $('field-options').append(label);
      }); updateFields();
      renderQueryOptions();
      const byLength = [...state.queries].sort((a, b) => a.text.length - b.text.length || a.id.localeCompare(b.id));
      const poolSize = Math.min(byLength.length, Math.max(2, Math.ceil(byLength.length / 3)));
      const presets = [['multi', '多工具查询', state.queries.filter(query => query.relevant_ids.length > 1)], ['short', '较短查询', byLength.slice(0, poolSize)], ['long', '较长查询', byLength.slice(-poolSize)]];
      $('query-presets').replaceChildren();
      presets.forEach(([key, label, pool]) => {
        if (!pool.length) return;
        let cursor = -1; const button = el('button', 'query-preset', label + ' ↗'); button.type = 'button'; button.dataset.preset = key;
        button.title = key === 'multi' ? '切换包含多个相关工具的示例' : '连续点击可切换同类示例';
        button.addEventListener('click', () => {
          const currentId = $('example-select').value;
          for (let attempt = 0; attempt < pool.length; attempt++) { cursor = (cursor + 1) % pool.length; if (pool[cursor].id !== currentId) break; }
          $('example-select').value = pool[cursor].id; updateQueryStatus(); runSearch();
        });
        $('query-presets').append(button);
      });
      $('metric-definitions').replaceChildren();
      const selector = $('ablation-metric');
      for (const option of selector.querySelectorAll('[data-paired]')) option.remove();
      if (!selector.value) selector.value = 'ndcg';
      const fallbackDefinitions = { recall: '衡量前 K 个结果对相关工具的覆盖程度。取值 0～1，1 表示该查询全部已标注相关工具均被检出；批量评估取查询等权平均。', ndcg: 'NDCG（归一化折损累积增益）衡量 Top-K 中相关工具的排序质量。相关程度越高的工具越靠前，得分越高；与理想排序比较后归一化为 0～1，1 表示达到理想排序。界面显示小数，数值不是概率或置信度。DCG / IDCG；线性增益为相关性等级，位置折扣为 log₂(rank + 1)。', completeness: '衡量单条查询是否完整覆盖相关工具。全部已标注相关工具均进入 Top-K 时为 1，否则为 0；批量评估取查询等权平均，表示完整覆盖查询的比例。' };
      metricKeys.forEach(key => { const block = el('div', 'metric-definition'); const definition = (meta.metrics || {})[key]; block.append(el('h3', '', `${key === 'ndcg' ? '排序质量' : metricNames[key]}（${metricTerms[key]}@k）`), el('p', '', typeof definition === 'string' ? definition : definition && definition.description ? definition.description : fallbackDefinitions[key])); $('metric-definitions').append(block); });
      if (meta.dataset.kind === 'contrast_pairs') {
        pairKeys.forEach(key => {
          const option = el('option', '', metricNames[key]);
          option.value = key; option.dataset.paired = 'true';
          if (meta.metrics?.[key]) selector.append(option);
          const block = el('div', 'metric-definition');
          block.append(el('h3', '', metricNames[key]), el('p', '', metricDescriptions[key]));
          $('metric-definitions').append(block);
        });
      }
      const retriever = meta.retriever || {};
      $('bm25-parameter-values').textContent = `本次实现使用 k₁ = ${retriever.k1 ?? 1.5}、b = ${retriever.b ?? 0.75}。k₁ 控制词频贡献的饱和速度，值越大，饱和越慢；b 控制长度归一化程度，0 表示不按文档长度调整，1 表示完整应用该长度归一化项。这里的 k₁ 与返回结果数量 Top-K 是不同参数。`;
      state.initialized = true; status('global-status'); busy('search-button', false, '检索', '正在加载…'); busy('evaluate-button', false, '运行评估', '正在加载…'); $('profile-search').disabled = false;
      updateQueryStatus(); if (state.queries.length) runSearch(); if (state.tab === 'profiles') loadTools();
    } catch (error) {
      if (error.name === 'AbortError' || seq !== state.sequences.dataset) return;
      status('global-status', `数据加载失败：${errorMessage(error)}。可选择其他数据集。`, 'error');
    }
  }
  initialize();
})();
