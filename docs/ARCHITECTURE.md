# 项目架构与接口

## 数据流

浏览器将数据集、查询、返回数量 K 和画像字段提交给本地服务。服务校验输入，构建或复用 BM25 索引，再用同一查询分别检索原文和扩展文档。检索完成后，系统按对应查询的相关性标注计算指标，返回排名、匹配词项与实验配置。

## 运行时数据集选择

服务端登记 `demo`（`data/`）、`pairs`（成对查询实验）和 `official`（`data/official/`）。默认情况下，`pairs` 直接在内存中组合教学工具与 `data/contrast_pairs.json`。如果启动时指定了已导出的成对数据集，服务从该目录读取 `pairs`。其他自定义目录使用 `custom`。

网页服务与命令行评估未显式指定目录时，优先使用有效的官方数据，否则选择教学样例。

显式选择数据集的请求会检测 `manifest.json`、`tools.json`、`queries.json` 的文件变化。由教学数据生成 `pairs` 时还会检查 `contrast_pairs.json`。文件变化后，服务重新加载数据，正在执行的请求继续使用各自的数据快照。

## BM25

独立实现的 Okapi BM25，k1=1.5，b=0.75。IDF 使用 `ln(1 + (N-df+0.5)/(df+0.5))`。查询重复词只计一次。

相同分数按工具 ID 升序确定排名。排名流图使用 `rank_positions` 的真实完整排名，只可视化任一侧进入 Top-K 的工具，其他位置表示在 Top-K 之外。

## 指标

1. qrels relevance > 0 视为相关。所有正相关 ID 必须存在于候选集。
2. Recall 分母是该查询全部正相关工具数。
3. DCG 使用线性相关性增益和 log₂(rank+1) 折扣。IDCG 将全部正相关标注按等级降序排列后取前 K 项计算。
4. Completeness 为全部正相关工具进入 Top-K 的指示变量，与上游 Comprehensiveness 相同。
5. 三项常规指标按查询等权平均。成对数据另行汇总成对查询完整覆盖率与成对查询排序正确率，两项均按查询对等权计算。

字段消融每次从全部文档中移除一个当前选中的字段，然后重新评估全部查询。单个画像影响检验每次只将一个候选的文档还原为原文，使用 `python3 diagnose.py --official` 运行。实验设计和输出见[实验说明](DIAGNOSTICS.md)。

## 模块

| 模块 | 职责 |
| --- | --- |
| [dataset.py](../toolrex/dataset.py) | 加载数据，校验 ID、字段、相关性标注与配对关系，计算文件指纹 |
| [retrieval.py](../toolrex/retrieval.py) | 组合文档、分词、构建倒排表并按 BM25 排序 |
| [metrics.py](../toolrex/metrics.py) | 计算单条查询的指标、宏平均及变化量 |
| [diagnostics.py](../toolrex/diagnostics.py) | 生成成对查询，汇总每对结果，计算单个画像与词项的影响 |
| [engine.py](../toolrex/engine.py) | 缓存索引，匹配查询和标注，处理批量评估与字段消融 |
| [server.py](../toolrex/server.py) | 提供本地 HTTP 服务，管理数据集与静态资源 |
| [app.js](../static/app.js) | 呈现查询、排名、成对统计与消融结果，管理数据切换和导出 |

## API

所有输出为 JSON。POST 需要 `Content-Type: application/json`。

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
上表其余数据接口接受 URL 查询参数 `dataset=demo`、`dataset=pairs` 或 `dataset=official`。服务登记了自定义数据时也接受 `dataset=custom`。
`/api/meta` 额外返回 `dataset_key`。数据接口通过 `X-Dataset-Fingerprint` 响应头标识本次数据快照，前端据此拒绝与当前元信息不一致的查询或详情响应，避免重新导入时混用不同版本。

`POST /api/evaluate?dataset=pairs` 返回成对查询的评估结果。汇总与字段消融记录中的 `pair_coverage` 为成对查询完整覆盖率，`pair_order` 为成对查询排序正确率。逐查询记录只包含三项常规指标。

`pair_diagnostics` 中的 `pairs` 为查询对数，`raw` 和 `expanded` 分别记录原文和扩展条件的结果。`both_complete` 与 `both_preferred` 分别列出完整覆盖和排序正确的组号。`ties` 列出同分查询编号。排序比较使用完整候选集中的 BM25 得分，两次查询中的目标工具得分均须严格高于对照工具。

`/api/queries` 的每条查询包含 `relevant_tools: [{id, name, description}]`，按 `relevant_ids` 顺序列出全部正相关工具。`description` 用于校验中文名称译文，参考名称只用于页面展示。

未知、空值或重复的数据集选择参数返回 400，未导入、文件缺失或格式无效的数据集返回 503。K 限制为 1–100，查询长度最多 20,000 字符，请求体最多 1 MiB。请求体中的未知参数/字段返回 400，非 JSON POST 返回 415。

## 开发者数据格式与兼容接口

- `manifest.json` 记录 id、label、kind、来源说明、fields 数组和 default_fields。
- `tools.json` 中每个工具包含 id、name、description，可附带 raw_text 和 profile 对象。
- `queries.json` 中每条查询包含 id、text 与 `labels: [{id, relevance}]`。成对查询还包含组号 `pair`、共用工具 `shared`、目标工具 `target` 和对照工具 `alternative`。

每个字段必须由 manifest 声明，每个正相关工具必须在候选库。使用外部真实数据时应记录许可、版本、选择方法、标注来源与已知缺失。
