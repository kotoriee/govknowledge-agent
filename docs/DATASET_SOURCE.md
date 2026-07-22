# Government Open Data Set 来源记录

- 数据集：`www12136/Government_Open_Data_Set`
- 页面：https://www.modelscope.cn/datasets/www12136/Government_Open_Data_Set/
- 获取日期：2026-07-15
- 发布许可：Apache License 2.0
- 原始归档：`open_gov.rar`
- 文件大小：2,338,452,712 bytes
- SHA-256：`2d74134de858c10037917b3b1795596c7a10c67889f6a71da357853d472f0585`

发布方说明数据集包含约 1,900 篇政务公开文档和 10,503 条问答对；大部分数据来自政府门户网站和政务信息公开平台，部分问答由 ChatGPT 3.5 生成并经过人工筛选。

## 本地检查结果

- Windows `bsdtar` 已解出 1,887 个文件：1,498 TXT、362 PDF、10 CSV、7 DOC、5 DOCX、4 JSON 和 1 ZIP。
- 官方问答 CSV 字段主要为 `output`、`instruction`、`input`，共约 3,030 行。
- 地区口语问答 CSV 主要为“问题/回答”两列，当前解出约 5,157 行。
- 4 个 JSON 文件采用 JSONL 形式，而非单个 JSON 数组。
- RAR 内少量文件名采用旧中文编码，Windows `bsdtar` 跳过了约 20 个无法解析的条目；正式转换前需要使用支持该编码的解压工具复核完整性。

原始数据仅作为候选语料。接入 RAG 前必须执行来源分类、去重、时效标记、地区标记和生成数据隔离，不应将 AI 生成问答作为官方事实依据。

## 人工质量覆盖记录

- `091a1dfdde520450`：问题为上海国际经济中心建设，答案实际为疫情防控内容，判定为 `question_answer_mismatch`，已从 grounding 候选和向量库排除。
- `09a8c3aa59dd8edb`：原始答案把职工三级医院住院报销比例写为 `850％`。湖口县人民政府 2023-08-26 发布的同题页面记载为 `85％`，审计管线已加入仅限该 record ID 的来源可追溯修正：https://www.hukou.gov.cn/ztzl/nzt/zcwtjjdwdk/xybj/202308/t20230826_6193552.html

质量覆盖规则位于 `scripts/audit_modelscope_dataset.py`，会写入 `quality_overrides`、`verification_source` 或排除 flag，避免不可审计的全局字符串替换。
