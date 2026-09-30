# 上游源码来源

`tool_rex/` 保留来自
[EIT-NLP/Tool-REX](https://github.com/EIT-NLP/Tool-REX) 的未修改参考文件，
固定至提交 `7ac8eac8215efc4d743e0b0247a3b94577d02d28`（2026-03-02）。

- `tool_rex/eval-BM25.py`（上游路径 `example/eval-BM25.py`）：参考 BM25 评测流程、查询标注转换、指标名称及 Comprehensiveness 定义
- `tool_rex/config.py`（上游路径 `tool_de/config.py`）：任务与类别划分，以及官方模型和数据标识符
- `tool_rex/LICENSE`：完整的上游 Apache-2.0 许可证

上游仓库注明，其部分代码改编自
[mangopy/tool-retrieval-benchmark](https://github.com/mangopy/tool-retrieval-benchmark)。
本扩展项目的运行时不依赖上游的 CUDA/Conda 环境。
参考文件不会被自动导入，也不会触发下载。

此处的 Apache 许可证适用于上游代码，不应被表述为另行托管的基准数据集许可证。
数据来源及本地下载规则见 `data/README.md`。
