# Interviewer · 陪你迈出面试第一步

面向第一次参加技术实习面试、只有课程或项目经历的理工科本科生。核心判断：新手缺的不是题库，而是不知道自己该练什么、面试官会追问什么。产品把「下一步该问什么」交给系统，尤其在用户说「不知道」时，先确认卡在哪一步，再调整追问。

- 在线体验：https://changle-interviewer.streamlit.app
- 代码仓库：https://github.com/Changle-X/Interviewer

## 能做什么

1. **新手引导**：只填岗位也能开始，逐步补充专业、项目、岗位描述和剩余天数；可跳过、可从文本或 Word 简历导入。生成准备指南和标注来源的个人考察地图。
2. **模拟面试**：30 分钟倒计时，自我介绍开场，之后按回答动态追问。可选语音或文字；语音模式由浏览器朗读问题、识别普通话回答。教练模式提供答题思路，实时监督可提示跑题或卡壳。
3. **复盘与重练**：结束后可选生成复盘，给出回答摘录、薄弱点、专项练习和回答模板，不打分。可重答原题、练变式题、启动 10 分钟专项模拟，再检查是否改善。错题集和知识库只在当前会话保留。
4. **单题练习**：无简历、无密钥也能用。一道项目题，初答 → 引用原话追问 → 重答 → 两版并排对照。

没有联网配置时，引导和单题练习仍可用本地规则和简版复盘。

联网复盘按原题号和句子编号提取引文。重试会保留此前通过核对的反馈，每题只展示一次，并注明来源。「重点题目复盘」只列出有可靠反馈的题目，完整问答可下载 TXT。用户明确提到的索引选择、缓存排查等困难会进入考察地图和优先学习任务。规则只识别部分表达，判断可在地图中纠正。

## 本地运行

需要 Python 3.13 或 3.14。

```powershell
python -m pip install -r requirements.txt
python run_online.py
```

打开终端显示的地址（通常是 `http://127.0.0.1:8501`）。按 Ctrl+C 停止。

## 联网配置（可选）

面试追问、复盘和专项检查需要 DeepSeek。在仓库根目录新建 `secret.toml`：

```toml
DEEPSEEK_API_KEY = "你的密钥"
```

也从环境变量 `DEEPSEEK_API_KEY` 或 Streamlit Secrets 读取。没有密钥时自动走本地规则，不影响启动。不要把密钥提交到 Git，也不要粘贴到回答框里。

公开演示每分钟最多 12 次、全站累计 120 次模型请求，北京时间 2026 年 12 月 28 日 00:00 起停止新的模型请求，规则练习仍可用。

## 技术栈

- **前端与流程**：Streamlit 1.68.0，会话状态与页面重跑控制
- **后端**：Python 3.13/3.14，Requests 调用 DeepSeek（`deepseek-flash`，JSON 输出）
- **解析与校验**：defusedxml 读取 Word 正文，自写规则校验引文、数字和归因
- **浏览器能力**：Web Speech API 做语音识别与朗读，摄像头仅本地预览
- **部署**：Streamlit Community Cloud，入口 `streamlit_app.py`；SQLite 只记录请求时间做限频

主要模块：`app.py` 入口与单题练习，`preparation.py`/`planning.py`/`exploration.py` 引导与探索，`interview_page.py`/`interview_session.py` 面试，`deepseek_api.py` 模型请求，`fact_checks.py`/`review_support.py` 校验与备用反馈。

## 测试

```powershell
python -m unittest discover -s tests
```

115 个测试，全部用替身模拟 HTTP，无需密钥。覆盖引导、限额、多轮问答、复盘重试、错题收录、重复提交和异常响应。装了 Node.js 22+ 还可以跑 `node --test tests/voice_input.test.mjs`。

## 隐私与限制

- 请先脱敏：不要填真实姓名、联系方式或保密信息。
- 简历在服务器内存中解析，应用不把简历、回答或密钥写入日志或数据库。
- 语音识别可能把音频交给浏览器服务商，请使用 HTTPS 或本机地址。
- 复盘引用需逐字匹配，规则可能漏判或误拒；模型判断不能证明经历属实。
- 刷新或关闭页面后新会话无法恢复当前对话和卡片。

开发约定见 [AGENTS.md](AGENTS.md)，阶段验收与虚构样例见 [TASKS.md](TASKS.md)。应用与测试由 Codex 辅助编写。
