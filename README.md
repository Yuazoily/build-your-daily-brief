# Build Your Daily Brief v2

**告别买卷子、到处找听力、来回切 App —— 每天早上云端全自动配好全套听读练测与真人语音，打开网页纯点击即用的开源 AI 语言备考引擎。**

简体中文 | [English](./README.en.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Config: Single YAML](https://img.shields.io/badge/Config-Single%20YAML-0f172a.svg)](./brief.config.yaml)
[![Frontend: React + Vite + TS](https://img.shields.io/badge/Frontend-React%20%2B%20TS%20%2B%20Tailwind-1d4ed8.svg)](#核心架构亮点)
[![Hosting: 2-Tier Free Cloud](https://img.shields.io/badge/Cloud-GitHub%20Pages%20%2F%20Cloudflare-15803d.svg)](./DEPLOY_GUIDE.md)
[![CI](https://github.com/Yuazoily/build-your-daily-brief/actions/workflows/ci.yml/badge.svg)](https://github.com/Yuazoily/build-your-daily-brief/actions/workflows/ci.yml)

**🚀 [在线交互演示（Live Demo · 内置 5 场景秒切 & 配置向导）](https://yuazoily.github.io/build-your-daily-brief/)**

> **隐私声明**：仓库不含任何作者个人域名、账号、API Key、云数据库 ID 或学习记录，所有密钥均为安全空占位符。
>
> **教研范围说明**：内置出题规范、防幻觉校验、兜底题库与神经网络语音均针对 **英语（托福 / 雅思 / 考研 / 六级 / 职场通勤）+ 日语（JLPT N5–N3）+ 双语资讯** 长期实测打磨。

---

## 为什么做这个项目？

过去备考英语或日语，每天都要耗掉一半意志力在“找资料”上：买卷子、找听力音频、切背词 App、翻外刊、自己整理错题……

**Build Your Daily Brief v2** 把整条链路压成一件事：
> **睡醒点开手机主屏网址，当天全新的阅读、听力音频、补全单词、拼句、写作、跟读、日语变形与双语资讯已经全部摆好——纯点击即用，答错自动进 FSRS-5 间隔复习。**

---

## 界面预览

| 今日打卡 · Today | 英语精练 · English |
| :---: | :---: |
| ![桌面端今日打卡界面](./docs/screenshots/desktop-today.png) | ![桌面端英语精练界面](./docs/screenshots/desktop-english.png) |
| **日语特训 · Japanese** | **双语资讯 · News** |
| ![桌面端日语特训界面](./docs/screenshots/desktop-japanese.png) | ![桌面端双语资讯界面](./docs/screenshots/desktop-news.png) |
| **实时配置向导 · Studio** | **移动端固定底栏 · Mobile** |
| ![桌面端可视化配置向导](./docs/screenshots/desktop-studio.png) | <img src="./docs/screenshots/mobile-view.png" alt="移动端固定底栏与练习界面" width="240" /> |

---

## 100% 完整保留的「点击即用」学习闭环

- **英语全套精练**：
  - **分屏阅读 + 补全单词**：学术长文 & 日常多文本轮换、逐字原文定位校验（防 AI 胡编解析）、首字母补全单词、可复用句型积木一键收卡。
  - **真人语音精听**：免费 `edge-tts` 多口音（美/英/澳/加）神经人声 MP3、盲听原文折叠、倍速与回退。
  - **连词成句 + 两阶段写作**：点词块拼句热身、邮件/学术讨论写作、可选防虚高 AI 精批（硬字数/硬伤封顶，过滤假报错）。
  - **口语跟读 / 模拟面试**：一键录音（最长 30–45s）、本地回听、对比原声、可选 AI 发音诊错。
- **日语 JLPT 特训（N5 W1–W4 / N4 / N3）**：
  - **防剧透词汇 & 可控假名读解**：汉字读音题绝不泄露注音；短文阅读独立假名 `<ruby>` 开关。
  - **JLPT `___ ___ ★ ___` 拼句 & 助词填空**：支持可交换语序判定。
  - **动词/形容词变形反射训练 & 2 句场景造句**：连对计数 + 答错自动进 FSRS 复习。
  - **盲听对话 / 即时应答 + 跟读对比 + 长促音辨音**。
- **FSRS-5 智能间隔复习 + Anki 导出**：错题、句型积木和新闻术语自动生成交互式闪卡，4 档评分科学排期，支持 `.tsv` 导出 Anki 与 JSON 备份恢复。
- **自由分类双语资讯**：自带 17 个精选免费无付费墙源，支持自由增删分类、跨天跨类去重、3 分钟今日脉络、中文/双语/原文切换、收藏导出 Markdown。

---

## v2 核心升级

1. **真正「一份配置定乾坤」（[`brief.config.yaml`](./brief.config.yaml)）**
   - 英语 / 日语 / 复习 / 资讯全部支持真开关：关掉哪个模块，导航栏、今日打卡分母、AI 出题与语音合成自动跟着裁剪，零空壳页签。
   - **考试预设包（[`presets/`](./presets/)）**：内置托福 2026、雅思、考研英语、六级、职场通勤英语；日语 N5（W1–W4）、N4、N3。
   - **新闻分类彻底自由**：想建几个板块、叫什么名字、塞什么 RSS 全由配置决定。
2. **数据引擎与现代前端彻底解耦**
   - `engine/`（Python）：纯无界面数据、校验与语音引擎，只吐出标准 JSON 与 MP3。
   - `web/`（React 19 + TypeScript + Vite + Tailwind v4）：干净易二开，内置 **4 套主题皮肤**（纸墨极简 / 暖纸护眼 / 暗夜模式 / 浅樱和风）和 **实时 Studio 配置向导**。
3. **通用大模型通吃**：原生支持 **DeepSeek / 任意 OpenAI 协议接口（OpenAI、OpenRouter、硅基流动、OneAPI 中转、本地模型）/ Google Gemini**，自动重试与主备切换。
4. **两档全自动云端部署（绝不需要每天开电脑跑脚本！）**：

| 档位 | 部署难度 | 云端自动更新 | 费用 | 包含能力 |
| :--- | :--- | :---: | :---: | :--- |
| **方案一：纯 GitHub 版（默认推荐）** | **3 分钟**（只需 1 个 AI Key） | 每天早 7 点自动跑 | 免费 | 全套听读练测 + 免费真人语音 + 本地 FSRS 复习 + 双语资讯 |
| **方案二：叠加 Cloudflare 完整版（可选）** | ~10 分钟 | 每天早 7 点自动跑 | 免费额度极宽裕 | 以上全部 + **手机/电脑 D1 多端实时云同步 + 网页内 AI 精批与口语评测** |

---

## 3 分钟免费上手

1. 点击右上角 **[`Use this template` → `Create a new repository`](https://github.com/Yuazoily/build-your-daily-brief/generate)**（建议选 `Private` 私有仓库）。
2. （可选）打开在线演示里的 **「配置向导（Studio）」**，勾选你想学的科目、考试预设、主题和新闻分类，下载生成的 `brief.config.yaml` 覆盖仓库根目录文件。
3. 照着 [**DEPLOY_GUIDE.md**](./DEPLOY_GUIDE.md)（内含 **GitHub 学生权益包免费域名 + Pro、免费 AI 额度、自定义域名绑定、手机添加桌面 App 与常见问题**）开启 GitHub Pages 并填入 1 个 AI Key，手动点一次运行即可上线！

### 本地预览 / 开发

```bash
Copy-Item .env.example .env   # 或 macOS/Linux: cp .env.example .env
python -m pip install -r requirements.txt
python brief.py validate
python brief.py demo --out web/public --skip-audio
npm --prefix web install
npm --prefix web run dev
```

---

## 文档导航

| 文件 | 作用 |
| :--- | :--- |
| [brief.config.yaml](./brief.config.yaml) | 唯一核心配置文件（模块开关、考试预设、自由分类、AI 服务商、刷新时间） |
| [DEPLOY_GUIDE.md](./DEPLOY_GUIDE.md) | 零成本全自动上线指南（学生权益包 / 免费域名 / AI 额度 / 自定义域名 / 两档部署 / FAQ） |
| [CUSTOMIZE_WITH_AI.md](./CUSTOMIZE_WITH_AI.md) | 给 AI 编程助手看的 v2 架构地图、护栏与必跑验收命令 |
| [presets/](./presets/) | 内置英语考试预设、日语 JLPT 阶段预设与 5 套开箱场景包 |
| [SKILL.md](./SKILL.md) | Agent Skill 极薄入口 |
| [README.en.md](./README.en.md) | English README |

---

## 开源协议

基于 [MIT License](./LICENSE) 开源。旧版零构建存档保留在仓库 `v1-legacy` 标签与分支中。
