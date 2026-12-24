# Build Your Daily Brief

**每天早上自动刷新、零服务器账单、10 分钟用任意 AI 改成你专属版本的「每日学习 + 双语资讯 PWA」。**

简体中文 | [English](./README.en.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Stack: Zero-Build PWA](https://img.shields.io/badge/Frontend-Zero--Build%20ES6-111318.svg)](#开箱即用的真功能)
[![Hosting: Free Tier](https://img.shields.io/badge/Cost-Free--Tier%20Friendly-15803d.svg)](./DEPLOY_GUIDE.md)

> **隐私声明**：本模板仓库不包含任何作者个人域名、账号信息、API Key、云数据库 ID、本地缓存或私人学习记录，所有密钥均为安全空占位符，请放心复制使用。

---

## 开箱即用的真功能

这不是空壳演示站，而是一套已经长期实跑打磨好的完整底座：

- **每日自动 AI 出题 + 防重复轮换**：英语（听/读/词/拼句/写作/口语）+ 日语（N5–N4 循序渐进：拼句 `___ ___ ★ ___`、助词填空、汉字读音、短文/信息检索、即时应答/对话、长促音听辨），带二维主题 × 语法错位轮换、30 天冷却词表和定向补写机制。
- **免费神经网络语音（`edge-tts`）**：零音频账单自动生成英语与日语 MP3，支持重试、备用音色与缓存复用。
- **4 分类免费双语新闻精编**：内置 17 个已筛选的免费无付费墙源（AI 与工程 / 全球与经济 / 科学前沿 / 日本动态），自动跨分类与跨天去重、翻译、提炼要点与关键词。
- **严格防虚高的 AI 写作与口语批改**：内置字数/硬伤硬封顶、假报错过滤、单句与整篇分离口径，避免 AI 乱给高分。
- **艾宾浩斯间隔复习 + 多端云同步**：`[1, 3, 7, 14, 30]` 天复习队列，可选绑定免费 Cloudflare D1 实现手机/电脑双向同步。
- **清爽的双端界面**：桌面吸顶导航 + 手机固定底栏 + 严格安全策略（CSP），可安装到手机主屏像 App 一样打开。

---

## 3 步复刻属于你自己的版本

### 第 1 步：一键复制成你自己的私有仓库

点击本仓库右上角 **`Use this template` → `Create a new repository`**（或直接 clone 到本地）。

建议选 **`Private`（私有）**，方便你安心存放个人学习记录、新闻偏好与定时任务配置。

### 第 2 步：填 6 行大白话卡片，丢给任意 AI 帮你改

如果你正好想练「进阶英语 + 日语 N5 + 4 类综合新闻」，**这一步可以直接跳过**！

如果想改成你自己的考试（雅思 / 考研 / CET-6 / 法语 / 西班牙语 / 韩语）、新闻领域或配色风格，复制下面这段话，填完括号里的内容发给任意 AI（Cursor / Claude Code / Codex / DeepSeek Harness / Antigravity / Trae 等）：

```text
请先完整阅读仓库里的 CUSTOMIZE_WITH_AI.md，再按我的个人需求直接在这个真实项目里做原地定制（不要删掉现有防翻车校验，也不要新增多余框架）：

1. 我想学什么：[例如：考研英语 + 每天 20 分钟；或 雅思 + 韩语入门；或 只保留新闻]
2. 当前水平与目标：[例如：四级刚过，想半年冲雅思 7.0]
3. 每天想看的新闻方向（最多 4 类）：[例如：AI 工程 / 商业经济 / 设计创意 / 欧洲科技]
4. 喜欢的界面风格与主色调：[例如：暖纸护眼风格 + 墨绿主色 / 保留默认极简风]
5. 常用 AI 服务：[DeepSeek / Gemini / 两者都配]
6. 是否需要多端云同步：[需要（Cloudflare D1 免费版） / 先只要纯静态本地版]

改完后帮我跑通全部自检，并用大白话告诉我改了什么、下一步照 DEPLOY_GUIDE.md 怎么点几下上线。
```

### 第 3 步：照着 5 分钟免费上线指南发布

- **想每天早上 7 点自动更新、手机随时打开**：照着 [**DEPLOY_GUIDE.md**](./DEPLOY_GUIDE.md) 一步步点击即可（全程免费，不需要买服务器，也不需要写代码）。
- **想先在电脑本地试跑**：
  ```bash
  cp .env.example .env   # 填入 DEEPSEEK_API_KEY 或 GEMINI_API_KEY（不填也会自动用内置兜底题库）
  python -m pip install edge-tts
  python daily_brief.py refresh --verbose
  python -m http.server 8090 -d site
  ```
  打开浏览器访问 `http://127.0.0.1:8090` 即可体验。

---

## 文档导航

| 文件 | 给谁看 | 作用 |
| :--- | :--- | :--- |
| [DEPLOY_GUIDE.md](./DEPLOY_GUIDE.md) | 你 | 零基础 5 分钟免费部署（GitHub Actions + Cloudflare Pages + 可选 D1 云同步） |
| [CUSTOMIZE_WITH_AI.md](./CUSTOMIZE_WITH_AI.md) | 你的 AI 助手 | 精确的代码地图、定制改造步骤、踩坑护栏与必跑验收清单 |
| [SKILL.md](./SKILL.md) | 支持 Skill 的编程助手 | 极薄 Agent Skill 入口，一键引导 AI 按规范改造 |
| [README.en.md](./README.en.md) | 英文读者 | 英文版说明与 6 行定制卡片 |
| [.env.example](./.env.example) | 本地开发 | 空环境变量模板（切勿提交真实 `.env`） |

---

## 开源协议

基于 [MIT License](./LICENSE) 开源，欢迎自由复刻、定制与分享。
