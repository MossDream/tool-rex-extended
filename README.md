# Tool-REX Lab · 工具检索实验平台

一个可以在课堂上实际操作的 Tool-REX 扩展项目：观察同一查询在原始文档与扩展文档上的排名变化，选择扩展字段做消融，计算真实检索指标，检查命中词和工具能力边界。

**CPU 运行 · 默认零依赖 · 无模型下载 · 无 API Key · 无付费调用 · 中文界面**

> 本项目保留了官方参考源码与许可证，并独立实现了可解释的 BM25 教学基线。它不是 Tool-Embed / Tool-Rank，也不宣称复现论文完整结果。内置数据是原创教学样例；官方数据需要单独导入，并始终显示实验范围。

## 1. 一分钟运行

需要 Python 3.10 或更高版本。进入此文件所在目录：

```bash
python app.py --dataset data
```

打开 **http://127.0.0.1:8765**。macOS/Linux 如没有 `python` 命令，可使用 `python3`；Windows 可使用 `py`。默认只监听本机，按 Ctrl+C 停止。

无需执行 `pip install` 或 `npm install`。页面、样例、索引、指标均在本机运行；断网也能使用。

端口冲突时：

```bash
python app.py --dataset data --port 8766
```

不带 `--dataset` 时，如果存在完整的 `data/official/`，会优先使用已导入的官方数据；否则使用内置样例。启动终端和页面都会显示实际数据范围。

## 2. 可以演示什么

- **工具检索**：同一查询、同一候选工具集、同一 BM25 参数，比较原始文档与“原文档 + 所选扩展字段”的真实排名
- **排名变化**：观察工具进入、离开或移动 Top-K 的位置；相关性标记仅来自已标注查询
- **字段消融**：功能、标签、使用场景、限制条件可独立开关；清空字段时两侧必须一致
- **检索评估**：现场计算 Recall@K、NDCG@K、Completeness@K，展示宏平均、逐查询结果和逐字段移除消融
- **工具目录**：检查原始索引文本与扩展字段，区分能力、使用场景和限制，查看词项匹配证据
- **可重复导出**：下载查询对照 JSON、评测 JSON/CSV，保留字段配置、数据指纹和实际结果

扩展不保证提升。例如，限制说明中的否定词也可能匹配查询，使不合适的工具排名升高。BM25 分数受索引词频和文档长度影响，**两套索引的绝对分数不能直接相减解释为质量提升**。

界面使用规范中文术语，排名图、检索记录、词项证据、逐查询结果和字段消融按需展开。页头“中文对照”开关控制工具名称、说明与查询示例的中文辅助阅读；英文原文保留。网页仅支持选择已标注示例，不接受自由输入。多工具、较短和较长查询按钮可连续切换同类示例。示例仍提交原始查询，中文文本不进入索引、不改变数据指纹或指标。长文提供中文摘要；外部或更新数据没有匹配译文时显示原文。

## 3. 真正的官方数据实验

可选准备步骤需要联网和 `pyarrow`；只负责读 Parquet，运行应用仍不需要它。开发验证使用 pyarrow 25.0.1。

```bash
python -m pip install pyarrow==25.0.1
python data/import_official.py
python app.py --dataset data/official
```

默认导入 `appbench`、`t-eval-step`、`craft-tabmwp` 各前 12 条官方查询，配对原始 ToolRet 文档与 Tool-REX 画像，保留这些任务的全部工具和全部正相关标注。得到 **262 工具 / 36 查询**。这些真实数据只留在本机缓存，不包含在源代码发布包中。

更严格的候选集实验：

```bash
python data/import_official.py --full-corpus --output data/official
python evaluate.py --dataset data/official --k 5 --no-ablation --output outputs/full-candidates-k5.json
```

这会保留 **44,453 个候选工具**，但仍只有所选三个任务的 **36 条查询**。不是 35 个任务的全量论文复现。`--queries-per-task 0` 表示所选任务的全部查询。大候选集的建索引与评测会明显更慢，也需要更多内存，建议先用命令行关闭消融验证。

实测 K=5（固定来源版本；数字由代码计算）：

| 候选范围 / 查询范围 | Recall 原始 → 扩展 | NDCG 原始 → 扩展 | Completeness 原始 → 扩展 |
|---|---:|---:|---:|
| 262 工具 / 36 官方查询 | 0.7061 → 0.7223 | 0.6566 → 0.6677 | 0.5556 → 0.5278 |
| 44,453 工具 / 36 官方查询 | 0.3785 → 0.4374 | 0.2967 → 0.3763 | 0.2222 → 0.2778 |

小候选集更容易，并且三个指标不一定同时改善。实验细节、配置差异、数据质量例外与机器可读结果见 [实验记录](docs/EXPERIMENTS.md)。以上是已运行的参考记录；页面上的数值始终来自当前实际运行。

## 4. 批量复现与测试

```bash
python evaluate.py --dataset data --k 5 --output outputs/demo-k5.json --csv outputs/demo-queries.csv
python evaluate.py --dataset data --k 3 --fields function tags
python evaluate.py --dataset data --k 5 --fields
python -m unittest discover -s tests -v
python data/test_import_official.py
```

最后一个带空 `--fields` 的评测命令验证无扩展时指标一致。测试只使用标准库，不会联网，也不要求官方数据。

可选前端语法检查：`node --check static/app.js`。Node 不是运行依赖。

## 5. 指标与实验边界

- **Recall@K**：检出的正相关工具数 / 该查询全部正相关工具数
- **NDCG@K**：DCG/IDCG；线性 gain = relevance，位置折扣 log₂(rank+1)，与上游 `trec_eval` 约定对齐
- **Completeness@K**：全部正相关工具均进入 Top-K 为 1，否则为 0；查询宏平均即完整覆盖比例，对应上游 Comprehensiveness
- 多个查询取等权宏平均；不是按工具数加权，也不是先按任务平均
- 网页仅允许选择数据集中的已标注示例，查询原文只读；API 仍支持自定义查询，但无标注时不计算指标
- 检索文档不包含 qrels、相关性标签或评测答案；去重预测不重复计分，缺失正相关工具的输入会被拒绝
- 原始与扩展都是真实 BM25 检索；不执行任何被检索的工具，不发邮件、不下单、不调用外部 API

详见 [架构与接口](docs/ARCHITECTURE.md)、[课堂演示脚本](docs/CLASSROOM_WALKTHROUGH.md)。

## 6. 文件结构

```text
tool-rex-extended/
├── app.py                       # 本地网页入口
├── evaluate.py                  # CLI 评测与 JSON/CSV 导出
├── toolrex/                     # 数据验证、BM25、指标、服务
├── static/                      # 中文界面与可视化；无构建步骤
├── data/                        # 原创样例、官方导入器、数据来源说明
├── tests/                       # 离线单元与 HTTP 集成测试
├── scripts/                     # 原创样例再生成与发布打包工具
├── docs/                        # 实验记录、架构、演示脚本
├── vendor/tool_rex/              # 固定版本官方参考源码与原许可证
├── LICENSE                      # Apache-2.0
└── NOTICE                       # 上游归属、复用范围与数据许可边界
```

全部代码在同一文件夹内。可直接复制整个文件夹到另一台有 Python 的电脑。

## 7. 复用关系与许可

上游：[EIT-NLP/Tool-REX](https://github.com/EIT-NLP/Tool-REX)，固定提交 `7ac8eac8215efc4d743e0b0247a3b94577d02d28`。保留其 BM25 评测示例、任务配置和 Apache-2.0 许可证作为可检查参考；运行时的检索引擎、HTTP 服务、UI、消融和测试是本项目独立实现。上游代码与本项目新增代码的范围见 [vendor/README.md](vendor/README.md) 和 [NOTICE](NOTICE)。

官方数据集的固定版本卡片未发现明确许可证，因此不把代码许可证套用到数据。发布包只含原创教学数据、导入代码、来源记录及汇总实验数值，不含下载的官方文档、模型权重、用户报告或论文 PDF。详见 [data/README.md](data/README.md)。
