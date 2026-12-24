# 5 分钟零成本免费上线指南

不用买服务器、不用懂运维，按下面步骤点几下，第二天早上 **07:00（北京时间）** 就会自动生成属于你的每日早报并推送到你的专属网址。

---

## 费用速览（几乎完全免费）

| 服务 | 费用 | 用途 |
| :--- | :--- | :--- |
| **GitHub Actions** | 免费 | 每天早上定时抓新闻、出题、生成语音并自动发布 |
| **Cloudflare Pages** | 免费 | 全球加速托管静态网页（自带 HTTPS） |
| **edge-tts** | 免费 | 自动生成英语 / 日语自然人声 MP3 |
| **Cloudflare D1**（可选） | 免费额度极宽裕 | 手机与电脑之间的进度、复习卡、收藏同步 |
| **AI 大模型 API**（二选一或都配） | Gemini 有免费额度；DeepSeek 按量几毛钱能用很久 | 每日出题、新闻精编、写作/口语批改 |

---

## 第一步：把仓库变成你自己的私有副本

1. 在本模板页面右上角点击 **[`Use this template` → `Create a new repository`](https://github.com/Yuazoily/build-your-daily-brief/generate)**。
2. 起一个你喜欢的仓库名（例如 `my-daily-brief`）。
3. 强烈建议勾选 **`Private`（私有）**，然后点击 **`Create repository`**。

---

## 第二步：创建空的 Cloudflare Pages 项目并拿到部署钥匙

1. 注册/登录 [Cloudflare Dashboard](https://dash.cloudflare.com/)。
2. 左侧菜单进入 **`Workers & Pages` → `Create` → `Pages` → `Upload assets`（或先用直接上传占位创建一个空项目）**：
   - 项目名称填一个全网唯一的名字（例如 `my-daily-brief-abc`），**记下这个项目名**。
3. 点击右上角头像 → **`My Profile` → `API Tokens` → `Create Token`**：
   - 选择 **`Create Custom Token`**；
   - 权限选 **`Account` → `Cloudflare Pages` → `Edit`**；
   - 生成后**复制保存这串 Token**（只显示一次）。
4. 回到 **`Workers & Pages`** 右侧栏，复制你的 **`Account ID`**。

---

## 第三步：把钥匙填进 GitHub 仓库（只需填一次）

打开你自己的 GitHub 私有仓库，进入 **`Settings` → `Secrets and variables` → `Actions`**：

### 1）在 `Secrets` 页签添加（私密密钥）
| 名称 | 填入内容 | 是否必填 |
| :--- | :--- | :--- |
| `CLOUDFLARE_API_TOKEN` | 上一步生成的 Cloudflare API Token | **必填**（用于自动上线） |
| `CLOUDFLARE_ACCOUNT_ID` | 上一步复制的 Cloudflare Account ID | **必填** |
| `DEEPSEEK_API_KEY` | 去 [DeepSeek 开放平台](https://platform.deepseek.com/) 申请的 API Key | 推荐填写（或填下面 Gemini） |
| `GEMINI_API_KEY` | 去 [Google AI Studio](https://aistudio.google.com/) 申请的免费 Key | 可选（也可作为备用引擎） |

### 2）在 `Variables` 页签添加（普通配置项）
| 名称 | 填入内容 |
| :--- | :--- |
| `CLOUDFLARE_PAGES_PROJECT` | 你在 Cloudflare 创建的项目名（如 `my-daily-brief-abc`） |
| `LIVE_SITE_URL` | 可选，上线后的访问网址（如 `https://my-daily-brief-abc.pages.dev`），用于读取近 14 天薄弱项 |

---

## 第四步：手动触发第一次上线

1. 打开你的 GitHub 仓库 → 顶部 **`Actions`** → 左侧选 **`Daily Brief Refresh`**。
2. 点击右侧 **`Run workflow` → `Run workflow`**，等待约 2–4 分钟变绿。
3. 打开你的 `https://<你的项目名>.pages.dev`，就能看到第一期专属日报了！之后每天早上 **07:00（北京时间）** 会自动刷新。

---

## 第五步（可选）：开启免费云同步 + AI 写作/口语批改

如果你想在手机和电脑之间同步做题进度、间隔复习卡和新闻收藏，并开启页面里的 AI 批改按钮：

1. 在 Cloudflare 控制台进入 **`Storage & Databases` → `D1 SQL Database` → `Create`**，新建一个数据库（例如 `daily-brief-db`）。
2. 点进新建的数据库 → **`Console`**，把本仓库 `schema.sql` 文件里的内容全部复制粘贴进去执行一次（建好表结构）。
3. 回到你的 **`Workers & Pages` → 你的项目 → `Settings`**：
   - **`Bindings` → `Add` → `D1 database`**：Variable name 严格填 **`DB`**，选择刚才创建的数据库。
   - **`Variables and Secrets` → `Add`**：添加 `DEEPSEEK_API_KEY` 和/或 `GEMINI_API_KEY`（用于写作/口语在线批改）。
   - 如果需要用自定义域名跨域访问接口，可添加 `ALLOWED_ORIGINS`（多个域名用英文逗号分隔，如 `https://example.com,https://www.example.com`；同域名访问无需配置）。
   - 如果你想给英语口语启用免费语音转写兜底，可在 `Bindings` 添加 **Workers AI**，Variable name 严格填 **`AI`**。
4. 在 GitHub 再手动 `Run workflow` 一次（或等下次更新），云同步与批改即刻生效！

> **两个重要避坑提示**：
> - **不要**在仓库里新建 `wrangler.toml`，以免覆盖你在 Cloudflare 网页后台手动绑定好的数据库和密钥。
> - **想给网站加锁防别人看？** 推荐直接用 Cloudflare 自带的 **Zero Trust → Access**（免费版支持邮箱验证码登录）。**暂不要**单独设置 `SITE_ACCESS_TOKEN` 环境变量，因为当前默认网页前端没有内置输入口令的登录框，直接设置会把你自己的浏览器也拦住。

---

## 第六步：添加到手机桌面，像 App 一样打开

- **iPhone (Safari)**：打开你的网址 → 底部「分享」图标 → **`添加到主屏幕`**。
- **Android (Chrome / Edge)**：打开你的网址 → 右上角菜单 → **`添加到主屏幕` / `安装应用`**。

---

## 常见问题

- **为什么我没配 API Key 也能跑出来页面？**
  系统内置了离线兜底题库，哪怕某天 API 挂了或还没填 Key，也不会变白屏。填好 `DEEPSEEK_API_KEY` 或 `GEMINI_API_KEY` 后就会每天生成全新题目和双语新闻。
- **如果我在白天改了配置推送到 GitHub，会重新花钱跑 AI 吗？**
  不会。白天推送默认启用同日快照复用（只重绘网页、不重跑 AI 和语音）；只有在修改了新闻源/级别/配置或每天定时刷新时才会全量重跑。
- **如果想修改考试科目、语言或配色，怎么改最省事？**
  不用自己翻代码！把 [README.md](./README.md) 里的「6 行个人定制卡」填好发给任意 AI，让它先读 [CUSTOMIZE_WITH_AI.md](./CUSTOMIZE_WITH_AI.md) 即可。
