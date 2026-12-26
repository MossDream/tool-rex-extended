# 离线测试

在项目根目录运行以下命令。Python 测试只使用标准库，覆盖 BM25、指标计算、标注匹配、字段消融、数据集校验及本地 HTTP 接口。第二条命令使用模拟数据验证官方导入器。

```bash
python3 -m unittest discover -s tests -v
python3 data/test_import_official.py
```

## 成对查询与单个画像影响检验

可单独运行[实验回归测试](test_diagnostics.py)。

```bash
python3 -m unittest discover -s tests -p 'test_diagnostics.py' -v
```

测试会校验 16 对查询的标注关系、同分处理和导出文件保护，并对照六种文档条件下常规评估器与实验脚本的结果。成对查询完整覆盖率和成对查询排序正确率按 16 组计算，测试还会核对字段消融和网页数据与导出数据的一致性。

单个画像影响检验使用三个虚拟工具，分别检查逐个撤除画像后的名次和固定索引上的词项得分。测试输出写入临时目录，运行时只需仓库自带的教学数据。

使用官方子集复算论文结果的命令和记录格式见[实验说明](../docs/DIAGNOSTICS.md)。

## 可选的前端 DOM 集成测试

前端交互测试使用 Node 和 jsdom。首次安装 jsdom 需要联网。

```bash
npm install --prefix /tmp/toolrex-ui-check --cache /tmp/toolrex-npm-cache jsdom@26 --ignore-scripts
PYTHON=python3 NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
PYTHON=python3 TOOLREX_DATASET=data NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
```

已导入官方数据时，可显式指定其目录。

```bash
PYTHON=python3 TOOLREX_DATASET=data/official NODE_PATH=/tmp/toolrex-ui-check/node_modules node tests/frontend_dom_test.js
```

测试程序自行启动并关闭真实 Python HTTP 服务，加载实际静态资源，
验证异步界面流程、图表、安全文本插入和导出。

`TOOLREX_DATASET` 用于指定数据集路径，省略时使用应用的默认数据集。测试会检查相关工具名称、中文对照、检索输入和来源弹窗。[数据集切换测试](test_dataset_switching.py) 另行检查按请求隔离数据集、重新加载及并发请求。

## 终端回归测试

终端检查覆盖中文显示列对齐、在交互终端对标题使用强调色、
`NO_COLOR` 和重定向输出行为。
