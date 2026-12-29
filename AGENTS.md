# AGENTS.md — 给 AI 编程助手的项目说明

## 项目是什么

个人账本：大学生个人用的本地记账和月度预算工具。本地使用，不登录、不依赖数据库。
规格见 `docs/spec.md`，以它为准；超出范围或要加功能，先问我。

## 分层（不要越界）

- `ledger.py`：纯 Python 业务逻辑，**禁止 import flask**；金额全部用整数分；时间用注入的 `clock`。
- `app.py`：只做 HTTP 路由与 JSON 编解码，不写业务规则。
- `llm.py`：提示词、模型调用与 JSON 解析；客户端可替换，测试用假模型，不联网。
- `templates/`、`static/`：原生 HTML / CSS / JS；不用 React、Vue，不引入前端构建工具。
- `tests/`：pytest；测试不联网、不依赖真实模型。

## 规则

1. 新功能先写测试，再写实现；修 bug 先写能复现的失败测试。
2. 用户输入和模型输出都是不可信数据：先校验，再使用。
3. 不要修改、跳过或删除已有测试来让测试通过；测试文件有改动，必须在 `docs/ai-log.md` 里写清为什么。
4. 金额只用整数分，不要引入浮点计算。
5. 密钥只从环境变量读取；`.env`、`data/`、日志文件不进 git。
6. 新增第三方依赖前先问我，并确认包在 PyPI 上真实存在。
7. 一次只做一件事，提交信息写“为什么”；不要一次性重写整个项目。
8. 不做 `docs/spec.md` 第 6 节“不做”里的事。

## 常用命令

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
pytest -q
```
