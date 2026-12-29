# 验证记录

## 运行方式与结果

```bash
pytest -q
```

2026-12-30，Python 3.15.2 + Flask 3.1.3 + pytest 9.2.0：

```text
74 passed in 0.31s
```

> AI 代跑后，本人已通过 `1-运行测试.bat` 复跑确认（74 passed）；页面已通过 `2-启动个人账本.bat` 打开，刷新正常。
> 全部测试不联网；模型调用用 `create_app(llm_parse=...)` 注入假模型，HTTP 请求层用 monkeypatch 替换 `urlopen`。

## 验收标准 → 测试

| 规格 | 主要测试 |
|---|---|
| F1 手工记账 | `test_parse_amount_to_cents_ok`、`test_parse_amount_to_cents_rejects`、`test_add_entry_and_view`、`test_entry_validation`、`test_bad_json_body` |
| F2 一句话记账（AI） | `test_ai_parse_returns_draft_without_writing`、`test_ai_parse_income`、`test_ai_hallucinated_amount_returns_422`、`test_ai_not_configured_returns_503`、`test_ai_confirm_writes_ai_entry`、`test_prompt_keeps_untrusted_text_in_user_message` |
| F3 账目列表与删除 | `test_list_entries_sort_and_filters`、`test_delete_entry`、`test_entries_filters`、`test_state_filters_only_entries` |
| F4 月度统计 | `test_summary`、`test_summary_all_time`、`test_state_filters_only_entries` |
| F5 月度预算 | `test_budget`、`test_budget_validation`、`test_budget_api`、`test_core_flow_without_ai` |
| F6 本地持久化 | `test_persistence_roundtrip`、`test_corrupt_data_file`、`test_manual_source_drops_raw_text` |

## 边界与异常输入

- 金额：0、负数、三位小数、超过上限、1 分、千分位逗号、元 → 分换算
- 类型 / 类别：支出配收入类别、收入配支出类别、非法类型
- 日期：未来日期、2 月 30 日、非法格式
- 备注：31 个字符、换行、空
- 列表：月份 / 类型 / 类别筛选、日期倒序、同日创建时间倒序
- 预算：设置、超支、清除、只统计支出、非法月份 / 金额
- AI 输出：非 JSON、代码围栏、幻觉金额、人数 / 年份被误当金额、类别与类型不匹配、未来日期、备注超长
- 降级：未配置模型 503、模型调用失败 502、模型输出校验失败 422；三种情况都不写账本
- 没有模型时手工流程照常可用（`test_core_flow_without_ai`、`test_ai_not_configured_returns_503`）

## 假模型测试在哪里

`tests/test_ai.py` 里的 `make_client` 把 `llm_parse` 换成假函数；测试验证的是“模型给出什么”到“系统怎么校验、怎么显示草稿、确认后才入账”的整条逻辑，不会真的调用任何模型。
