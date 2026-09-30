# 架构、检索协议与接口

## 数据流

浏览器选择查询、K、画像字段 → POST 本地 JSON API → 校验输入 → 构建/复用对应字段的 BM25 索引 → 使用同一查询独立检索两套文档 → 根据精确匹配查询的 qrels 计算指标 → 返回排名、词项证据与实验配置。

原始条件索引 `raw_text`；没有它时使用 `name + description`。扩展条件只在同一原文档后追加所选 `profile` 字段。字段按照 manifest 顺序规范化，重复字段忽略。qrels、query IDs、tool IDs 元数据不被额外追加到索引；官方原文档本来具有的名称或参数保持原样。

## BM25

独立实现的 Okapi BM25，k1=1.5，b=0.75。IDF 使用 `ln(1 + (N-df+0.5)/(df+0.5))`。查询重复词只计一次；不做词干化、停用词过滤或翻译。英文/数字按词切分，CJK 使用字符与相邻双字片段。中文输入可被切分，但如果英文语料没有对应词项，并不具备跨语言语义能力。

相同分数按工具 ID 升序确定排名。即使无匹配，也保留标准 Top-K 排序中的零分候选，并在界面警告“零分不表示相关”。原始与扩展索引有各自的词频和长度分布；BM25 分数不能跨索引直接作为质量增益比较。

匹配证据是查询词与原始文本/各扩展字段的词项交集，**不是语义推理解释，也不是可相加的分数贡献**。排名流图使用 `rank_positions` 的真实完整排名；只可视化任一侧进入 Top-K 的工具，其他位置表示在 Top-K 之外。

## 指标

1. qrels relevance > 0 视为相关。所有正相关 ID 必须存在于候选集；不通过删除缺失标注抬高结果
2. Recall 分母是该查询全部正相关工具数
3. DCG 使用线性 relevance 和 log₂(rank+1) 折扣；IDCG 对全部正相关 judgments 排序后取 K
4. Completeness 为全部正相关工具进入 Top-K 的指示变量，与上游 Comprehensiveness 相同
5. 每个查询等权平均；空的正相关标注不是 0 分，而是非法评测输入
6. 重复预测消耗排名位置，却不重复获得命中或 DCG 增益
7. 自定义问题、编辑过的样例或不匹配的 query_id 都不使用原 qrels

消融每次移除一个当前选中的字段，并重新计算全部查询；其余参数和候选集合不变。导出同时保存相对原始条件的 delta 和相对当前所选完整配置的 delta_from_selected。

## 模块

- `dataset.py`：JSON 读取、ID/字段/标注验证、文件 SHA-256 指纹
- `retrieval.py`：文本组合、分词、倒排表、BM25 与确定性排序
- `metrics.py`：单查询指标、宏平均、增量
- `engine.py`：索引缓存、查询标注匹配、批量和消融服务
- `server.py`：本机 HTTP 服务、静态页面、输入/路径防护
- `static/app.js`：状态、异步请求、排名和消融可视化、对话框与导出

## API

所有输出为 JSON；POST 需要 `Content-Type: application/json`。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/health` | 存活状态与实际数据集信息 |
| GET | `/api/meta` | 字段、默认配置、指标说明、数据来源 |
| GET | `/api/queries` | 可选择的已标注问题 |
| GET | `/api/tools?q=...` | 工具浏览与文本过滤 |
| GET | `/api/tool?id=...` | 完整原始文本与画像 |
| POST | `/api/search` | `{query, query_id?, k, fields}` |
| POST | `/api/evaluate` | `{k, fields, ablation}` |

K 限制为 1–100，查询长度最多 20,000 字符，请求体最多 1 MiB。未知参数/字段返回 400，非 JSON POST 返回 415；静态文件访问限制在 static 目录内。默认只监听 127.0.0.1；这是课堂本机应用，不是多租户生产服务。不要把未知数据集部署在公网服务中。

## 扩展自己的数据

提供同目录下三个 UTF-8 JSON 文件，再使用 `--dataset 路径`：

- manifest.json：id、label、kind、来源说明、fields 数组和 default_fields
- tools.json：数组，元素包含字符串 id/name/description、可选 raw_text、profile 对象
- queries.json：数组，元素包含 id/text 与 labels:[{id,relevance}]

每个字段必须由 manifest 声明，每个正相关工具必须在候选库。使用外部真实数据时应记录许可、版本、选择方法、标注来源与已知缺失，不得将查询答案拼入 profile。
