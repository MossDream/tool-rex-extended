# 项目架构与接口

## 数据流

浏览器选择数据集、查询、K、画像字段 → POST 本地 JSON API → 校验输入 → 构建/复用对应字段的 BM25 索引 → 使用同一查询独立检索两套文档 → 根据精确匹配查询的 qrels 计算指标 → 返回排名、词项证据与实验配置。

## 运行时数据集选择

服务端预先登记 `demo`（`data/`）和 `official`（`data/official/`）。若启动参数 `--dataset` 指向其他目录，则额外登记 `custom`。

网页服务与命令行评估未显式指定目录时，优先使用有效的官方数据，否则选择教学样例。

显式选择数据集的请求会检测 `manifest.json`、`tools.json`、`queries.json` 的文件变化，必要时重新加载并替换缓存。正在执行的请求继续使用自己的数据快照。

## BM25

独立实现的 Okapi BM25，k1=1.5，b=0.75。IDF 使用 `ln(1 + (N-df+0.5)/(df+0.5))`。查询重复词只计一次。

相同分数按工具 ID 升序确定排名。排名流图使用 `rank_positions` 的真实完整排名，只可视化任一侧进入 Top-K 的工具，其他位置表示在 Top-K 之外。

## 指标

1. qrels relevance > 0 视为相关。所有正相关 ID 必须存在于候选集。
2. Recall 分母是该查询全部正相关工具数。
3. DCG 使用线性 relevance 和 log₂(rank+1) 折扣；IDCG 对全部正相关标注 排序后取 K。
4. Completeness 为全部正相关工具进入 Top-K 的指示变量，与上游 Comprehensiveness 相同。
5. 每个查询等权平均。

消融每次移除一个当前选中的字段，并重新计算全部查询，其余参数和候选集合不变。

## 模块

- `dataset.py`：JSON 读取、ID/字段/标注验证、文件 SHA-256 指纹
- `retrieval.py`：文本组合、分词、倒排表、BM25 与确定性排序
- `metrics.py`：单查询指标、宏平均、增量
- `engine.py`：索引缓存、查询标注匹配、批量和消融服务
- `server.py`：本机 HTTP 服务、静态页面、输入/路径防护
- `static/app.js`：状态、异步请求、排名和消融可视化、对话框与导出

## API

所有输出为 JSON；POST 需要 `Content-Type: application/json`。

| 方法 | 路径               | 用途                                     |
| ---- | ------------------ | ---------------------------------------- |
| GET  | `/api/datasets`    | 数据集键、显示名称、可用状态与启动默认键 |
| GET  | `/api/health`      | 存活状态与实际数据集信息                 |
| GET  | `/api/meta`        | 字段、默认配置、指标说明、数据来源       |
| GET  | `/api/queries`     | 已标注问题及参考工具展示信息             |
| GET  | `/api/tools?q=...` | 工具浏览与文本过滤                       |
| GET  | `/api/tool?id=...` | 完整原始文本与画像                       |
| POST | `/api/search`      | `{query, query_id?, k, fields}`          |
| POST | `/api/evaluate`    | `{k, fields, ablation}`                  |

`GET /api/datasets` 返回 `{default_dataset, datasets:[{key, label, available, error?}]}`。
上表其余数据接口均接受 URL 查询参数 `dataset=demo` 或 `dataset=official`；
只有启动目录为其他路径时才接受 `dataset=custom`。
例如，使用 `GET /api/queries?dataset=official` 读取官方查询，
使用 `POST /api/evaluate?dataset=demo` 评估教学数据，请求体结构保持不变。
`/api/meta` 额外返回 `dataset_key`。数据接口通过 `X-Dataset-Fingerprint` 响应头标识本次数据快照，前端据此拒绝与当前元信息不一致的查询或详情响应，避免重新导入时混用不同版本。

`/api/queries` 的每条查询包含 `relevant_tools: [{id, name, description}]`，按 `relevant_ids` 顺序列出全部正相关工具。`description` 用于校验中文名称译文；参考名称仅在页面展示，不加入查询或索引。

未知、空值或重复的数据集选择参数返回 400，未导入、文件缺失或格式无效的数据集返回 503。K 限制为 1–100，查询长度最多 20,000 字符，请求体最多 1 MiB。请求体中的未知参数/字段返回 400，非 JSON POST 返回 415。

## 开发者数据格式与兼容接口

- manifest.json：id、label、kind、来源说明、fields 数组和 default_fields
- tools.json：数组，元素包含字符串 id/name/description、可选 raw_text、profile 对象
- queries.json：数组，元素包含 id/text 与 labels:[{id,relevance}]

每个字段必须由 manifest 声明，每个正相关工具必须在候选库。使用外部真实数据时应记录许可、版本、选择方法、标注来源与已知缺失。
