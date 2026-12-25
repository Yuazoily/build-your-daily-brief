# Build Your Daily Brief

**每天早上自动刷新、零服务器账单、10 分钟用任意 AI 改成你专属版本的「每日学习 + 双语资讯 PWA」。**

简体中文 | [English](./README.en.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Stack: Zero-Build PWA](https://img.shields.io/badge/Frontend-Zero--Build%20ES6-111318.svg)](#开箱即用的真功能)
[![Hosting: Free Tier](https://img.shields.io/badge/Cost-Free--Tier%20Friendly-15803d.svg)](./DEPLOY_GUIDE.md)
[![GitHub Stars](https://img.shields.io/github/stars/Yuazoily/build-your-daily-brief?style=flat&color=1d4ed8)](https://github.com/Yuazoily/build-your-daily-brief/stargazers)
[![Last Commit](https://img.shields.io/github/last-commit/Yuazoily/build-your-daily-brief?color=15803d)](https://github.com/Yuazoily/build-your-daily-brief/commits/main)
[![CI](https://github.com/Yuazoily/build-your-daily-brief/actions/workflows/ci.yml/badge.svg)](https://github.com/Yuazoily/build-your-daily-brief/actions/workflows/ci.yml)

**🚀 [在线交互演示（Live Demo）](https://yuazoily.github.io/build-your-daily-brief/) · 🎛️ [可视化定制向导（无需手改 JSON）](https://yuazoily.github.io/build-your-daily-brief/wizard/)**

> **隐私声明**：本模板仓库不包含任何作者个人域名、账号信息、API Key、云数据库 ID、本地缓存或私人学习记录，所有密钥均为安全空占位符，请放心复制使用。
>
> **适用范围说明**：本模板内置的全部出题规范、防幻觉校验、静态兜底题库与语音合成流程，均仅针对 **英语（托福 / 雅思 / 考研 / 四六级等）+ 日语（JLPT N5–N4，含 N3 轻预留）+ 中英日双语资讯** 经过长期实测打磨；其他语种未做过教研验证，如让 AI 强行改造成其他语种属于实验性尝试。

---

## 界面预览

| 今日打卡 · Today | 英语精练 · English |
| :---: | :---: |
| ![桌面端今日打卡界面](./docs/screenshots/desktop-today.png) | ![桌面端英语精练界面](./docs/screenshots/desktop-english.png) |
| **日语特训 · Japanese** | **双语资讯 · News** |
| ![桌面端日语特训界面](./docs/screenshots/desktop-japanese.png) | ![桌面端双语资讯界面](./docs/screenshots/desktop-news.png) |

<p align="center">
  <img src="./docs/screenshots/mobile-view.png" alt="移动端固定底栏与练习界面" width="280" />
  <br />
  <sub>移动端固定底栏 · 支持添加到主屏幕像 App 一样打开</sub>
</p>

---

## 工作原理

```mermaid
flowchart LR
  A["GitHub Actions<br/>每天 07:00 自动触发"] --> B["AI 出题 + 免费语音<br/>+ 17 源双语新闻去重"]
  B --> C["Cloudflare Pages<br/>零费用全球静态托管"]
  C --> D["桌面 / 手机 PWA<br/>+ 可选 D1 云同步"]
```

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

## 谁最适合用它？一键对号入座

这套模板不只适合某一种人，只要你想把“每天学点什么 / 看点什么”变成**早上自动摆好、零广告、完全属于自己**的习惯，都可以直接改出你的版本：

| 你的身份 | 推荐用法 | 每天耗时 |
| :--- | :--- | :--- |
| **英 / 日备考党**（托福 / 雅思 / 考研英语 / 四六级 / JLPT N5–N4，含 N3 轻预留） | 听读拼写完整闭环 + 真人语音 + 艾宾浩斯错题复习 + 严苛防虚高批改，彻底告别弹窗广告 | 20–45 分钟 |
| **职场人 / 程序员 / 产品经理** | 「AI 工程 / 商业经济双语简报 + 关键术语 + 轻量英语听读」保语感、跟前沿，不刷杂乱信息流 | 10–15 分钟 |
| **日语自学者**（JLPT N5–N4 入门与进阶，含 N3 轻预留） | 碎片时间每天 1 段盲听 + 1 篇短读 + 助词/拼句练手 + 2 句造句，手机主屏点开即学 | 15–25 分钟 |
| **只想看纯净「每日早报」的人（零刷题）** | 让 AI 关掉学习页签，只留 3–4 个你关心的板块，每天早 7 点自动去重翻译 + 3 分钟要点 + “为什么值得看” | 3–5 分钟 |
| **想用 AI 做第一个真实上线产品的人** | 零服务器费、零打包编译、全套免费云端流水线，改配色 / 题型 / 源就能拥有一个每天自动运行的个人站 | 自由发挥 |

---

## 3 步复刻属于你自己的版本

### 第 1 步：一键复制成你自己的私有仓库

点击本仓库右上角 **[`Use this template` → `Create a new repository`](https://github.com/Yuazoily/build-your-daily-brief/generate)**（或直接 clone 到本地）。

建议选 **`Private`（私有）**，方便你安心存放个人学习记录、新闻偏好与定时任务配置。

### 第 2 步：填 6 行大白话卡片，丢给任意 AI 帮你改

> **推荐**：直接打开 **[可视化定制向导](https://yuazoily.github.io/build-your-daily-brief/wizard/)**（勾选模块、订阅源、配色与时区，实时预览并一键复制 AI 定制指令或下载 `config.json`）。

如果你正好想练「进阶英语 + 日语 N5 + 4 类综合新闻」，**这一步可以直接跳过**！

如果想改成你自己的英语考试（雅思 / 考研 / CET-6）、调整日语 JLPT 阶段、换新闻领域或改配色风格，复制下面这段话，填完括号里的内容发给任意 AI（Cursor / Claude Code / Codex / DeepSeek Harness / Antigravity / Trae 等）：

```text
请先完整阅读仓库里的 CUSTOMIZE_WITH_AI.md，再按我的个人需求直接在这个真实项目里做原地定制（不要删掉现有防翻车校验，也不要新增多余框架）：

1. 我想学什么：[例如：考研英语 + 每天 20 分钟；或 英语 + 日语 N4；或 只保留新闻]
2. 当前水平与目标：[例如：四级刚过，想半年冲雅思 7.0]
3. 每天想看的新闻方向（最多 4 类）：[例如：AI 工程 / 商业经济 / 设计创意 / 欧洲科技]
4. 喜欢的界面风格与主色调：[例如：暖纸护眼风格 + 墨绿主色 / 保留默认极简风]
5. 常用 AI 服务：[DeepSeek / Gemini / 两者都配]
6. 是否需要多端云同步：[需要（Cloudflare D1 免费版） / 先只要纯静态本地版]

改完后帮我跑通全部自检，并用大白话告诉我改了什么、下一步照 DEPLOY_GUIDE.md 怎么点几下上线。
```

<details>
<summary><strong>懒得想怎么填？直接抄这 3 套现成模板</strong></summary>

**模板 A：考研 / 雅思单语备考版（30 分钟，聚焦英语读写译）**
```text
请先完整阅读仓库里的 CUSTOMIZE_WITH_AI.md，再按我的需求原地定制（保留所有防翻车校验，不要加多余框架）：

1. 我想学什么：仅保留英语备考（关掉日语页签与日语打卡项），每天 30 分钟
2. 当前水平与目标：四级已过，目标雅思 7.0（或考研英语一 75+），侧重阅读长难句、同义替换和写作精批
3. 每天想看的新闻方向（3 类）：全球与经济 / 科学前沿 / AI 与工程（作为泛读与写作素材）
4. 喜欢的界面风格与主色调：暖纸护眼风格 + 深墨绿主色
5. 常用 AI 服务：DeepSeek
6. 是否需要多端云同步：需要（Cloudflare D1 免费版）

改完后帮我跑通全部自检，并用大白话告诉我改了什么、下一步照 DEPLOY_GUIDE.md 怎么点几下上线。
```

**模板 B：程序员 / 职场人通勤双语版（15 分钟轻量听读 + 技术商业简报）**
```text
请先完整阅读仓库里的 CUSTOMIZE_WITH_AI.md，再按我的需求原地定制（保留所有防翻车校验，不要加多余框架）：

1. 我想学什么：轻量英语听读（1 段短新闻精听 + 1 篇短文阅读，关掉繁重写作与日语），每天 15 分钟
2. 当前水平与目标：B1–B2 水平，保持职场与技术阅读语感，重点积累地道表达
3. 每天想看的新闻方向（4 类）：AI 与工程 / 商业与产品 / 开源工具 / 全球动态
4. 喜欢的界面风格与主色调：保留默认极简风
5. 常用 AI 服务：DeepSeek + Gemini 备用
6. 是否需要多端云同步：需要（Cloudflare D1 免费版）

改完后帮我跑通全部自检，并用大白话告诉我改了什么、下一步照 DEPLOY_GUIDE.md 怎么点几下上线。
```

**模板 C：纯双语资讯早报版（零刷题，只看精选新闻）**
```text
请先完整阅读仓库里的 CUSTOMIZE_WITH_AI.md，再按我的需求原地定制（保留所有防翻车校验，不要加多余框架）：

1. 我想学什么：不需要学习与刷题模块，仅保留「今日要点 + 精选双语新闻 + 收藏/未读」
2. 当前水平与目标：无考试目标，希望快速扫读高质量中英双语资讯并积累专业术语
3. 每天想看的新闻方向（4 类）：AI 与工程 / 全球与经济 / 科学前沿 / 日本动态
4. 喜欢的界面风格与主色调：清爽浅灰画布 + 钴蓝强调色（类似 Notion/Linear）
5. 常用 AI 服务：Gemini（或 DeepSeek）
6. 是否需要多端云同步：先只要纯静态本地版（收藏存浏览器即可）

改完后帮我跑通全部自检，并用大白话告诉我改了什么、下一步照 DEPLOY_GUIDE.md 怎么点几下上线。
```

</details>

### 第 3 步：照着 5 分钟免费上线指南发布

- **想每天早上 7 点自动更新、手机随时打开**：照着 [**DEPLOY_GUIDE.md**](./DEPLOY_GUIDE.md) 一步步点击即可（全程免费，不需要买服务器，也不需要写代码）。
- **想先在电脑本地试跑**：
  ```bash
  cp .env.example .env   # Windows PowerShell 用：Copy-Item .env.example .env（填入 Key，不填也会用兜底题库）
  python -m pip install -r requirements.txt
  python daily_brief.py refresh --local-only --verbose
  python -m http.server 8090 -d site
  ```
  打开浏览器访问 `http://127.0.0.1:8090` 即可体验。

---

## 文档导航

| 文件 | 给谁看 | 作用 |
| :--- | :--- | :--- |
| [DEPLOY_GUIDE.md](./DEPLOY_GUIDE.md) | 你 | 零基础 5 分钟免费部署（GitHub Actions + Cloudflare Pages + 可选 D1 云同步） |
| [CUSTOMIZE_WITH_AI.md](./CUSTOMIZE_WITH_AI.md) | 你的 AI 助手 | 精确的代码地图、定制改造步骤、踩坑护栏与必跑验收清单 |
| [docs/wizard/](./docs/wizard/) | 你 | 零构建可视化定制向导（实时配色预览 + 导出 `config.json` / AI 指令） |
| [scripts/build_demo.py](./scripts/build_demo.py) | 维护者 | 构建纯静态 GitHub Pages 交互演示版（含演示向导） |
| [SKILL.md](./SKILL.md) | 支持 Skill 的编程助手 | 极薄 Agent Skill 入口，一键引导 AI 按规范改造 |
| [README.en.md](./README.en.md) | 英文读者 | 英文版说明与 6 行定制卡片 |
| [.env.example](./.env.example) | 本地开发 | 空环境变量模板（切勿提交真实 `.env`） |

---

## 提问交流与支持

- **部署卡住 / 提建议 / 反馈问题**：欢迎直接在仓库的 **[Issues](https://github.com/Yuazoily/build-your-daily-brief/issues)** 或 **[Discussions](https://github.com/Yuazoily/build-your-daily-brief/discussions)** 发帖提问（公开解答一次，后面遇到同样问题的朋友也能直接搜到答案）。
- **觉得好用？支持一下**：
  - 点个右上角的 **Star** 就是最大的鼓励！
  - 想请喝杯咖啡的话，可以通过 **[爱发电](https://afdian.com/a/dailybrief)**（支持微信 / 支付宝）进行纯自愿赞赏。

---

## 开源协议

基于 [MIT License](./LICENSE) 开源，欢迎自由复刻、定制与分享。
