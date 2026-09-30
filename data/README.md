# 数据来源与官方数据导入

仓库中的 `tools.json`、`queries.json` 和 `manifest.json` 是原创教学样例，
已明确标注其用途，不属于论文的基准评测数据。

## 导入真实的官方课堂子集

在仓库根目录运行：

```bash
python -m pip install pyarrow
python data/import_official.py
```

`pyarrow` 是可选依赖，仅在导入官方 Parquet 文件时使用。
应用运行仍只需 CPU，可离线使用，无需付费 API。
导入器固定数据集版本，并记录来源 URL、字节大小和 SHA-256 校验和。
它分别下载原始工具文档与扩展工具文档，再按 ID 配对，不编造画像或相关性标注。

默认从 `appbench`、`t-eval-step` 和 `craft-tabmwp` 三个任务中各取按源文件顺序排列的前 12 条查询，
并保留这些任务的全部工具。所有正相关标注（qrels）均须通过候选库一致性校验。
若要使用这三个任务的全部查询，可传入 `--queries-per-task 0`。
添加 `--full-corpus` 可保留全部 44,453 个候选工具，而不仅是所选任务类别下的工具。
这仍未导入全部 35 个查询任务，也不构成完整基准评测复现。
查询选择在计算任何检索分数之前完成。受限候选库的检索难度低于完整候选库，
因此结果必须标注为**本地子集指标**，不能称为论文复现结果。

本项目与上游评测协议有意保留以下差异，使用结果时必须披露：
导入器保留官方可选的 `instruction`，但应用检索只使用查询正文；
上游 BM25 示例默认拼接指令与查询。应用使用自行实现的确定性 Okapi BM25 与分词器，
不删除英文停用词，也不使用 `bm25s`；汇总时对全部查询做等权宏平均，
而不是先对每个任务求平均、再对各任务求宏平均。
即使使用 `--full-corpus`，这些分数也不复现论文的 BM25 或稠密检索模型配置。

实际原始文档以 `raw_text` 参与索引。扩展条件在完全相同的原文后，
追加选中且保持原样的 `tool_profile` 字段。
当前官方字段包括 `function`、`tags`、`when_to_use` 和 `limitation`；
缺失的可选字段不会被补写。官方原始记录保存在本地
`official/source_records.json`，供核对来源使用。
无法解析的扩展 JSON 不会被静默修复：对应原始工具仍予保留，画像留空，
并在清单中记录其 ID 和错误。至少一条已发布的 `craft_Tabmwp` 记录需要这样处理。
处理过程中不会删除任何相关性标注。

## 在网页中切换数据

启动服务后，使用页面顶部的“当前数据”选择“原创教学样例”或“官方 Tool-REX”，无需重启。
两者分别对应服务器登记的 `data/` 与 `data/official/`。
通过 `--dataset` 指定其他目录时，该目录作为第三个“启动时指定的数据”选项保留。
网页只选择已有本地数据，不会自动联网下载或启动导入。

如果启动时尚未导入官方数据，对应选项会禁用并提示“官方数据集未导入”。
导入完成后刷新页面，即可看到可用选项，再选择官方数据。
如果重新导入了正在使用的数据，先切换到另一数据集再切回，以重新加载数据及页面元信息。
文件部分缺失或格式无效时会明确报错，不会把教学结果显示成官方结果。

切换后旧检索、评估和导出状态会清空；重新运行后，结果与导出记录均对应当前数据集。
如需保留上一轮实验，应在切换前导出结果。网页 CSV 附带 `dataset_id` 和 `dataset_fingerprint`，
JSON 保留数据集信息及指纹，便于核对来源。

## 来源

- [Tool-REX 代码](https://github.com/EIT-NLP/Tool-REX/tree/7ac8eac8215efc4d743e0b0247a3b94577d02d28)，Apache-2.0
- [Tool-REX 扩展工具](https://huggingface.co/datasets/Lux1997/Tool-REX-Tools/tree/89a6d1eb463976a12febbbda0c4df6377d1bc067)
- [Tool-REX 查询与相关性标注](https://huggingface.co/datasets/Lux1997/Tool-REX-Queries/tree/199fc50f6423ce24958a34e78a90ae5f9e80ccdf)
- [原始 ToolRet 工具](https://huggingface.co/datasets/mangopy/ToolRet-Tools/tree/e06c38c75612b6536bd959e08cdd345894aba6a7)

2026-09-30 检查这些固定版本的数据集卡片时，未发现明确的数据集许可证。
因此，下载的数据只保留在已忽略的本地 `official/` 和 `.source_cache/` 目录中。
不得宣称这些数据适用 Apache-2.0，也不得以本扩展项目的代码许可证重新分发它们。
导入器使用公开下载地址，无需凭据。

当前完整发布数据包含 44,453 个工具，以及分布在 35 个查询配置中的 7,961 条查询。
这些数量与论文引用的取整数值不同，界面应以实际导入数量为准。

## 上游兼容性说明

当前 Tool-REX 工具数据集只有一个 `default` 配置，包含 `code`、`web`、`customized` 三个分片。
上游代码仍预期旧 Tool-DE 的类别配置及名为 `tools` 的分片。
直接导入固定版本的 Parquet 文件可以避开这一结构差异。
旧版完整依赖文件固定为 Python 3.9，并包含 CUDA/Linux 专用依赖，
但上游 README 推荐 Python 3.10+，两者并不一致。

Tool-Embed-0.6B 属于可选研究扩展，当前 CPU 基线不使用该模型。
其已发布的 BF16 权重文件大小为 1,502,206,696 字节，共 751,085,568 个参数，
池化配置要求使用最后一个词元的表示。
不能假设上游通用加载器回退使用的 BOS 池化适用于该模型。

## macOS 导入时出现证书校验错误

如果下载报错 `urllib.error.URLError`，其中包含 `CERTIFICATE_VERIFY_FAILED`，
先确认运行导入器的 Python 来源和证书路径，不要直接假定是数据源或导入器的问题。
在运行导入命令的同一终端环境中执行：

```bash
python3 -c 'import sys; print(sys.executable); print(sys.version)'
python3 -c 'import ssl; print(ssl.get_default_verify_paths())'
```

若导入器使用的是 `python`、虚拟环境解释器或其他完整路径，上述检查也应使用同一个解释器。

- **python.org 安装包**：确认解释器来自该安装包后，运行对应版本的 `/Applications/Python X.Y/Install Certificates.command`；将 `X.Y` 替换为实际版本，不要套用其他 Python 安装的脚本。[Python 官方安装说明](https://docs.python.org/3/using/mac.html#installation-steps)将此脚本列为安装步骤，用于安装该解释器需要的 SSL 根证书
- **Homebrew 安装**：先运行 `brew list --versions ca-certificates` 和 `brew info ca-certificates` 检查 CA 证书包，再核对上面的证书路径是否指向有效文件。[Homebrew 的 ca-certificates 说明](https://formulae.brew.sh/formula/ca-certificates)提供了官方证书包信息与安装命令；若确认缺失，可运行 `brew install ca-certificates`。不要将 python.org 的证书安装脚本套用于 Homebrew Python
- **其他发行版或组织代理环境**：按对应发行版的证书配置说明排查；如果网络使用组织签发的证书，应向管理员取得经过确认的证书与配置方法，不要信任来源不明的证书

处理后，使用同一解释器重新运行 `data/import_official.py`，以实际下载成功作为验证结果。
不要关闭 TLS 证书校验、使用未验证的 SSL 上下文或通过 `--trusted-host` 绕过验证。
排查期间可运行 `python app.py --dataset data`，继续使用无需下载的原创教学样例。
