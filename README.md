# 小账本

给大学生个人用的本地记账和月度预算工具。不用登录，数据只保存在本机；说一句话或填一个表单就能记一笔，月底看清钱花在哪、有没有超预算。

![小账本界面示例](docs/screenshot.png)

需求规格见 [docs/spec.md](docs/spec.md)。

## 现在能做什么

| 编号 | 功能 | 状态 |
|---|---|---|
| F1 | 手工记账（支出 / 收入、分类、日期、备注） | 已完成 |
| F2 | 一句话记账（AI） | 已完成 |
| F3 | 账目列表、筛选与删除 | 已完成 |
| F4 | 月度统计（收入、支出、结余、支出分类） | 已完成 |
| F5 | 月度预算（设置、进度、超支提示） | 已完成 |
| F6 | 本地持久化 | 已完成 |

**没有模型也能用**：F1、F3–F6 不依赖任何外部服务；F2 未配置模型时会禁用并提示，手工表单照常可用。

## 5 分钟跑起来

要求 Python 3.11+（本项目在 Python 3.15 上验证过）。

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

macOS / Linux：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

打开 <http://127.0.0.1:5000>。

运行测试：

```bash
pytest -q
```

## 配置模型（可选）

不配置也能用：AI 输入框会禁用，手工记账、统计、预算全部照常。

用 DeepSeek 等 OpenAI 兼容接口，在启动前设置环境变量：

```powershell
$env:LLM_BASE_URL = "https://api.deepseek.com/v1"
$env:LLM_API_KEY  = "sk-你的密钥"
$env:LLM_MODEL    = "deepseek-chat"
python app.py
```

也可以把 `.env.example` 复制成 `.env` 填好，应用启动时会读取 `.env`；`.env` 不进 git。

本地 Ollama 示例（不需要 API Key）：

```powershell
$env:LLM_BASE_URL = "http://127.0.0.1:11434/v1"
$env:LLM_MODEL    = "qwen3:8b"
python app.py
```

本地模型可能比较慢，默认 10 秒超时；需要时用 `LLM_TIMEOUT_SECONDS` 调大。

## 怎么用

1. **一句话记账**：在输入框里写“昨天午饭 25，坐地铁 4 块”，点“解析”；核对弹出的确认卡（类型、金额、类别、日期、备注都可以改），再点“确认入账”。解析本身不会写账本。
2. **手工记账**：在“记一笔”里选支出 / 收入，填金额、类别、日期、备注，点“保存这一笔”。
3. **看账目**：在“账目”里按类型、类别筛选，单条删除；月份在“月度概览”里切换，“全部时间”按钮可以取消月份筛选。
4. **看统计**：月度概览显示收入、支出、结余和支出类别；点月份可以切换月份。
5. **设预算**：在月度概览里选月份，填“月度预算”并保存；只统计支出。超支时进度条和文字会标红。

数据保存在 `data/ledger.json`，删除这个文件即可清空账本。

## 项目结构

```text
personal-ledger/
├── app.py               # Flask 路由，只做 HTTP 进出
├── ledger.py            # 纯业务逻辑（不 import flask）
├── llm.py               # 提示词、HTTP 调用、模型 JSON 解析
├── templates/
│   └── index.html
├── static/
│   ├── app.js
│   └── style.css
├── tests/
│   ├── conftest.py
│   ├── test_ledger.py
│   ├── test_app.py
│   └── test_ai.py
├── docs/
│   ├── spec.md
│   ├── ai-log.md
│   ├── review.md          # 审查清单 8 问
│   └── verification.md    # 测试记录与验收标准映射
├── .env.example
├── .gitignore
├── AGENTS.md
├── requirements.txt
└── README.md
```

## 几个设计取舍

- **不用数据库**：个人使用、数据量小，一个 JSON 文件足够；少一个部件就少一类 bug。写入用原子替换，避免写一半损坏。
- **金额用整数分**：避免 `25.499999` 这类浮点误差；输入层把元换算成分。
- **预算按月份存**：每个月的预算单独保存，改这个月不会改到上个月。
- **只做支出预算**：收入不算进预算，避免“发了生活费就显示没超支”的误导。
- **不编辑历史账目**：只能删除后重记，减少“改了以后对不上”的复杂状态。
- **不做多账户 / 余额**：先把“花在哪、超没超”这一个问题做清楚。
- **AI 只做抽取**：解析结果一律当不可信数据，必须校验并由用户确认后才入账。
- **不预填未校验的模型字段**：解析失败时保留手工表单，避免把模型幻觉当成默认值。

## 安全与隐私

- 只有“一句话记账”会调用模型；手工记账、统计、预算不调用任何外部服务。
- 数据只在本机，`data/`、`.env` 不进 git；密钥只从环境变量读取。
- 模型输出一律先校验：金额必须在原句中出现、类型和类别必须匹配、日期合法、备注长度合法；通过后只生成草稿，用户确认才入账。
- 应用只把当前句子、今天日期和类别列表发给模型，不发送历史账目；模型没有执行代码、改文件、调用工具的能力。

## 测试

```bash
pytest -q
```

当前测试结果：**74 passed**。覆盖金额、类型/类别、日期、备注、筛选、统计、预算、边界输入、API 错误码，以及用**假模型**验证 AI 抽取的校验/确认流程；不联网、不调用真实模型。
