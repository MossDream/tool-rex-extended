# 数据来源与导入

## 本项目设计的教学数据

[工具文档](tools.json)、[查询及相关性标注](queries.json)和[数据清单](manifest.json)共同构成教学样例。[生成脚本](../scripts/build_demo_data.py)列出 8 类共 48 个工具的说明与画像，以及 24 条查询的目标工具。3 条查询需要 1 个工具，17 条需要 2 个，4 条需要 3 个，共 49 个正例。

[成对查询](contrast_pairs.json) 使用相同的工具文档和画像。每对的 `stem` 是共同的任务描述，`shared` 是两次查询共用的工具。`a` 和 `b` 分别给出当前需求的工具 ID 和查询后半句。程序将每对展开为两条查询，分别标注共用工具和当前目标工具。16 对查询共生成 32 条记录、64 个正例。

两组数据均可离线使用。网页直接读取数据并在内存中生成成对查询。需要独立的数据目录时，在项目根目录运行 `python3 diagnose.py`，然后用 `python3 evaluate.py --dataset outputs/pairs --k 5` 复核结果。成对查询完整覆盖率和成对查询排序正确率的计算方法见[成对查询评估说明](../docs/DIAGNOSTICS.md)。

## 导入官方子集

首次导入需要联网访问 Hugging Face，并安装用于读取 Parquet 的 `pyarrow`。在仓库根目录使用同一个 Python 环境执行以下命令。

```bash
python3 -m pip install pyarrow==25.0.1
python3 data/import_official.py
```

在 Windows 上可将 `python3` 改为 `py`。[导入器](import_official.py) 从 `appbench`、`t-eval-step` 和 `craft-tabmwp` 三个任务各取按源文件顺序排列的前 12 条查询，并保留这些任务的全部工具，合计 262 个工具、36 条查询。可选参数 `--output` 和 `--cache` 分别指定输出目录与下载缓存目录。网页和 `python3 diagnose.py --official` 均从默认的 `data/official/` 读取数据。

导入器按 ID 配对 ToolRet 原文与 Tool-REX 扩展文档。原始索引使用 `raw_text`，扩展索引在原文后追加所选的 `tool_profile` 字段。在固定子集中，`function` 和 `tags` 各有 261 份非空记录，`when_to_use` 有 215 份，`limitation` 有 183 份。`craft_Tabmwp_tool_143` 的画像解析失败，该候选保留原始文档。来源文件、版本和解析记录保存在 `data/official/manifest.json` 中。

## 启动与切换数据

运行 `python3 app.py` 时，程序优先使用有效的官方子集，其余情况默认进入教学样例。`python3 app.py --dataset data` 可直接进入教学样例。`python3 app.py --dataset data/official` 会严格校验指定的官方子集，校验失败时显示错误。

页面顶部的“当前数据”可切换“原创教学样例”“成对查询实验”和已导入的“官方 Tool-REX”。首次导入后刷新页面，重新导入时可先切换到另一组数据再切回。切换会清空当前检索、评估和导出状态，如需留存结果，请在切换前导出。

## 上游来源

- [Tool-REX 代码](https://github.com/EIT-NLP/Tool-REX/tree/7ac8eac8215efc4d743e0b0247a3b94577d02d28)，Apache-2.0
- [Tool-REX 扩展工具](https://huggingface.co/datasets/Lux1997/Tool-REX-Tools/tree/89a6d1eb463976a12febbbda0c4df6377d1bc067)
- [Tool-REX 查询与相关性标注](https://huggingface.co/datasets/Lux1997/Tool-REX-Queries/tree/199fc50f6423ce24958a34e78a90ae5f9e80ccdf)
- [原始 ToolRet 工具](https://huggingface.co/datasets/mangopy/ToolRet-Tools/tree/e06c38c75612b6536bd959e08cdd345894aba6a7)

## macOS 导入时出现证书校验错误

如果下载报错 `urllib.error.URLError` 且包含 `CERTIFICATE_VERIFY_FAILED`，请在运行导入命令的同一终端环境中确认 Python 的来源和证书路径。

```bash
python3 -c 'import sys; print(sys.executable); print(sys.version)'
python3 -c 'import ssl; print(ssl.get_default_verify_paths())'
```

若导入器使用的是 `python`、虚拟环境解释器或其他完整路径，上述检查也应使用同一个解释器。

- 使用 **python.org 安装包**时，按[Python 官方安装说明](https://docs.python.org/3/using/mac.html#installation-steps)运行对应版本的 `/Applications/Python X.Y/Install Certificates.command`，将 `X.Y` 替换为解释器的主次版本号。
- 使用 **Homebrew** 时，先运行 `brew list --versions ca-certificates` 和 `brew info ca-certificates` 检查 CA 证书包，再核对证书路径是否指向有效文件。若确认缺失，可按 [Homebrew 的 ca-certificates 说明](https://formulae.brew.sh/formula/ca-certificates)运行 `brew install ca-certificates`。
- 使用其他发行版时，按其证书配置说明排查。若网络采用组织签发的证书，请向管理员获取经确认的证书与配置方法。

处理后，使用同一解释器重新运行 `data/import_official.py`，以实际下载成功作为验证结果。
排查期间可运行 `python3 app.py --dataset data`，继续使用原创教学样例与成对查询。
