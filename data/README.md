# 数据来源与官方数据导入

仓库中的 `tools.json`、`queries.json` 和 `manifest.json` 是原创教学样例，已明确标注其用途，不属于论文的基准评测数据。

## 导入真实的官方数据集

官方数据是可选项；仅使用原创教学样例时无需导入。首次导入需要联网访问 Hugging Face，并安装仅用于读取 Parquet 的 `pyarrow`。在仓库根目录运行：

```bash
python -m pip install pyarrow==25.0.1
python data/import_official.py
```

macOS 或 Linux 可将上述 `python` 改为 `python3`；安装依赖与运行导入器应使用同一个解释器。已验证的导入依赖版本为 `pyarrow 25.0.1`。


导入范围固定为 262 个工具与 36 条查询：从 `appbench`、`t-eval-step` 和 `craft-tabmwp`
三个任务中各取按源文件顺序排列的前 12 条查询，并保留这些任务的全部工具。


导入器仅提供 `--output` 和 `--cache` 两个可选目录参数，分别指定输出目录与下载缓存目录。
这两个参数不改变工具数、任务和查询选取范围。网页中的官方数据选项固定读取 `data/official/`，因此常规课堂使用直接运行默认导入命令即可。

实际原始文档以 `raw_text` 参与索引。扩展条件在完全相同的原文后，追加选中且保持原样的 `tool_profile` 字段。当前官方字段包括 `function`、`tags`、`when_to_use` 和 `limitation`。

## 启动与切换数据

运行 `python app.py` 时，程序优先使用格式有效且符合固定 262 个工具、36 条查询范围的官方数据。官方数据未导入、损坏或范围不兼容时，自动使用内置教学样例。
显式使用 `--dataset data/official` 时会严格校验，失败后报错，不会自动替换本地文件。
需要始终从教学样例开始时，运行 `python app.py --dataset data`。

启动服务后，使用页面顶部的“当前数据”选择“原创教学样例”或“官方 Tool-REX”，无需重启。两者分别对应服务器登记的 `data/` 与 `data/official/`。


如果启动时尚未导入官方数据，对应选项会禁用并提示“官方数据集未导入”。
导入完成后刷新页面，即可看到可用选项，再选择官方数据。
如果重新导入了正在使用的数据，先切换到另一数据集再切回，以重新加载数据及页面元信息。
文件部分缺失、格式无效或范围不兼容时，该官方选项不可用。

切换后旧检索、评估和导出状态会清空；重新运行后，结果与导出记录均对应当前数据集。
如需保留上一轮实验，应在切换前导出结果。

## 来源

- [Tool-REX 代码](https://github.com/EIT-NLP/Tool-REX/tree/7ac8eac8215efc4d743e0b0247a3b94577d02d28)，Apache-2.0
- [Tool-REX 扩展工具](https://huggingface.co/datasets/Lux1997/Tool-REX-Tools/tree/89a6d1eb463976a12febbbda0c4df6377d1bc067)
- [Tool-REX 查询与相关性标注](https://huggingface.co/datasets/Lux1997/Tool-REX-Queries/tree/199fc50f6423ce24958a34e78a90ae5f9e80ccdf)
- [原始 ToolRet 工具](https://huggingface.co/datasets/mangopy/ToolRet-Tools/tree/e06c38c75612b6536bd959e08cdd345894aba6a7)

## macOS 导入时出现证书校验错误

如果下载报错 `urllib.error.URLError`，其中包含 `CERTIFICATE_VERIFY_FAILED`，
先确认运行导入器的 Python 来源和证书路径。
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
排查期间可运行 `python app.py --dataset data`，继续使用无需下载的原创教学样例。
