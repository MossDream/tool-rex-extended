# 离线测试

在项目根目录运行 `python -m unittest discover -s tests -v`。
测试仅使用 Python 标准库，覆盖指标定义、确定性 BM25、相关性标注匹配、字段消融、
数据集校验和本地 HTTP 接口。官方导入器的离线模拟测试命令为
`python data/test_import_official.py`。

当前回归检查包括 123 项 Python 测试、4 项导入器测试，以及教学数据和官方子集各 45 组前端 DOM 检查。

## 可选的前端 DOM 集成测试

以下依赖仅供开发验证，应用运行不需要 Node 或 jsdom。

```bash
npm install --prefix /tmp/toolrex-ui-check --cache /tmp/toolrex-npm-cache jsdom@26 --ignore-scripts
NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
TOOLREX_DATASET=data NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
```

已导入官方数据时，可显式指定其目录：

```bash
TOOLREX_DATASET=data/official NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
```

测试程序自行启动并关闭真实 Python HTTP 服务，加载实际静态资源，
验证异步界面流程、图表、安全文本插入和导出。

`TOOLREX_DATASET` 用于指定数据集路径，未设置时使用应用的默认数据集。
新增检查覆盖正相关参考工具名称、中文名称校验、检索输入隔离，以及数据标签与来源弹窗的精简展示。


`test_dataset_switching.py` 另有 20 项 Python 检查，覆盖按请求隔离数据集、并发请求等。

## 终端回归测试

终端检查覆盖中文显示列对齐、在交互终端对标题使用强调色、
`NO_COLOR` 和重定向输出行为。
