# 离线测试

在项目根目录运行 `python -m unittest discover -s tests -v`。
测试仅使用 Python 标准库，覆盖指标定义、确定性 BM25、相关性标注匹配、字段消融、
数据集校验和本地 HTTP 接口。官方导入器的离线模拟测试命令为
`python data/test_import_official.py`。

当前回归检查包括 Python 测试、4 项导入器测试，以及教学数据和官方子集的前端 DOM 检查；具体测试数量以运行输出为准。

## 可选的前端 DOM 集成测试

以下依赖仅供开发验证，应用运行不需要 Node 或 jsdom。DOM 测试不等同于浏览器排版测试。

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
验证异步界面流程、图表、安全文本插入和导出。jsdom 中的对话框、下载和滚动等浏览器平台 API
使用模拟实现，因此测试通过不代表这些功能已在真实浏览器中验证。

`TOOLREX_DATASET` 用于指定数据集路径；未设置时使用应用的默认数据集。
检查范围包括横向导航、规范中文术语、可选的精确指标定义，以及从评估结果重新打开查询时恢复原评估配置。
同时覆盖按需展开的分析区域、双语展示开关、提交原始查询、译文源文本校验、仅选择已标注示例，
以及较短/较长查询预设的循环切换。另有检查确认“工具目录”隐藏指标与方法说明，切回检索或评估页后保留原展开状态。
数据集切换检查覆盖教学与官方数据的往返切换、元信息与查询更新、旧评估清空、
JSON/CSV 数据指纹、进行中的检索/评估/详情请求取消、快速切换的乱序响应，以及官方数据不可用时的恢复路径。
查询与来源展示回归关注以下边界：

- 参考工具名称来自全部正相关标注，顺序与 `relevant_ids` 一致，描述文本仅用于中文名称的来源校验
- 中文开关、无匹配译文及源文本不一致时正确保留原名；参考名单不改变查询、索引或检索结果
- 数据切换或无可用查询时清除旧名单；所选数据集名称不重复显示，官方不可用提示保留
- 来源弹窗保留概况、导入说明与 ID/来源/上游提交/版本/指纹，隐藏已删减字段和来源文件校验列表

上述检查均不验证浏览器布局；多工具名称的窄屏换行仍需真实浏览器检查。

`test_dataset_switching.py` 另有 20 项 Python 检查，覆盖按请求隔离数据集、并发请求、
未知或重复选择参数拒绝、文件缺失与格式错误、服务运行期间新导入/重新导入、
文件变化后缓存更新，不带选择参数的旧接口仍使用启动数据快照，以及官方实际范围校验、默认启动回退和显式选择拒绝。

## 终端回归测试

终端检查覆盖中文显示列对齐、仅在交互终端对标题使用强调色、
`NO_COLOR` 和重定向输出行为，以及终端隐藏数据指纹而 JSON 溯源信息保持不变。
