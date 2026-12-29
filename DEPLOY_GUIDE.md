# 零成本全自动云端上线 & 域名权益完整指南

两种方案都是 **100% 云端每天自动更新**，完全不用每天开电脑跑脚本。下面从 **免费领权益包 / 域名 / AI 额度** 开始，手把手带你配出属于自己的专属网站。

---

## 一、零成本准备清单 & 免费权益包（先领再配，一分不花）

### 1. 在校学生必领：GitHub Student Developer Pack（学生权益包）
- **申请入口**：[https://education.github.com/pack](https://education.github.com/pack)（用学校邮箱或学信网 / 学生证认证，审核通常几分钟到几天）。
- **领完立刻解锁两样核心权益**：
  1. **GitHub Pro 免费**：私有仓库（`Private`）也能直接免费开启 GitHub Pages，不用把自己的学习仓库公开。
  2. **免费个人域名 1 年**：可直接在合作平台免费领 **Namecheap `.me` 域名**（以及 Name.com / `.tech` 等可选域名），省下买域名的钱。
- **提醒**：免费域名第二年按原价续费；如果届时不打算续费，记得在域名商后台提前关掉自动续费（Auto-Renew）。

### 2. 免费 / 极低成本 AI 密钥（三选一即可）
| 服务商 | 特点与适用人群 | 申请入口 |
| :--- | :--- | :--- |
| **Google Gemini** | 提供免费层额度（GitHub Actions 海外服务器可直连，无需代理） | [Google AI Studio](https://aistudio.google.com/) |
| **DeepSeek** | 国内直连、性价比极高（充几块钱能跑大半年） | [DeepSeek 开放平台](https://platform.deepseek.com/) |
| **通用 OpenAI 兼容接口** | 支持 OpenRouter 免费模型、硅基流动赠送额度、OneAPI 中转或本地模型 | 各平台 API 后台 |

### 3. Cloudflare 永久免费层（方案二 & 自定义域名推荐）
- **Cloudflare Pages**：全球静态托管与 HTTPS 证书，永久免费。
- **Cloudflare D1 云数据库**：每天 500 万行读 / 10 万行写免费额度，个人学习用一辈子用不完。
- **Workers AI**：每日免费语音转写额度（口语评测兜底）。
- **Zero Trust Access**：50 人以内免费邮箱验证码访问锁，保护个人私有站。

---

## 二、两档云端全自动方案速览

| 对比 | 方案一：纯 GitHub 版（默认推荐） | 方案二：叠加 Cloudflare 完整版（可选） |
| :--- | :--- | :--- |
| 上手耗时 | **3 分钟** | 约 10 分钟 |
| 每天早 7 点云端自动更新 | 支持（GitHub Actions） | 支持（GitHub Actions） |
| 全套听读练测 + 真人语音 + 资讯 | 完整支持 | 完整支持 |
| 错题自动收卡 + FSRS 复习 + Anki 导出 | 完整支持（本地存储） | 完整支持（多端同步） |
| 手机/电脑进度实时云同步 | 暂不含（可 JSON 导入导出） | **支持（Cloudflare D1）** |
| 网页内 AI 作文精批 / 口语评测 | 暂不含（提供参考范文与录音回听） | **支持（Cloudflare Functions）** |
| 费用 | 免费 | 免费额度极宽裕 |

---

## 三、方案一：3 分钟纯 GitHub 云端自动上线（推荐先用这个）

1. **创建你自己的仓库副本**
   - 在模板仓库右上角点击 **`Use this template` → `Create a new repository`**。
   - **已领 GitHub 学生包 / Pro**：放心选 **`Private`（私有）**。
   - **普通免费账号**：如果打算直接用 GitHub Pages 免费托管，需要选 **`Public`（公开）**（所有 AI 密钥都加密存在仓库 Secrets 里，别人看不到）；如果想保持仓库私有，直接跳到下方「方案二」用 Cloudflare Pages 部署。

2. **（可选）用你的专属 `brief.config.yaml` 覆盖默认配置**
   - 打开在线演示站的「配置向导（Studio）」，勾选你想学的科目、考试预设、主题皮肤和新闻分类，下载生成的 `brief.config.yaml` 覆盖仓库根目录同名文件。

3. **填入 1 个 AI 密钥（只填你用的那一家）**
   - 进入你的仓库 **`Settings` → `Secrets and variables` → `Actions` → `Secrets`**：
     - 用 DeepSeek：添加 `DEEPSEEK_API_KEY`
     - 用 OpenAI / OpenRouter / 硅基流动 / 兼容中转：添加 `OPENAI_API_KEY`（并在 **`Variables`** 中按需添加 `LLM_PROVIDER=openai_compatible`、`LLM_BASE_URL`、`LLM_MODEL`）
     - 用 Gemini：添加 `GEMINI_API_KEY`

4. **开启 GitHub Pages**
   - 进入 **`Settings` → `Pages` → `Build and deployment` → `Source`**，选择 **`GitHub Actions`**。

5. **手动跑通第一期**
   - 顶部 **`Actions`** → 左侧选 **`Daily Brief Refresh`** → 点击 **`Run workflow`**。
   - 约 2–4 分钟变绿后，打开你的 Pages 网址（`https://<你的用户名>.github.io/<仓库名>/`）就能开刷！之后每天早上 **07:00（北京时间）** 自动刷新。

---

## 四、方案二（进阶完整体）：叠加 Cloudflare 解锁私有部署 + 多端云同步 + AI 精批

已在用方案一的用户，随时可以按下面 3 步无缝升级：

1. **新建 Cloudflare Pages 空项目与 Token**
   - 登录 [Cloudflare Dashboard](https://dash.cloudflare.com/) → **`Workers & Pages` → `Create` → `Pages`**，建一个空项目（记下项目名，例如 `my-daily-brief`）。
   - 右上角头像 → **`My Profile` → `API Tokens` → `Create Custom Token`**，给 **`Account` → `Cloudflare Pages` → `Edit`** 权限，复制 Token 和右侧栏的 **`Account ID`**。
   - 回到 GitHub 仓库 **`Settings` → `Secrets and variables` → `Actions`**：
     - `Secrets` 添加：`CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID`
     - `Variables` 添加：`CLOUDFLARE_PAGES_PROJECT`（填刚建的项目名）
   - 配好后，GitHub Actions 会自动改推到 Cloudflare Pages（并自动挂载仓库根目录的 `functions/` 接口）。

2. **创建免费 D1 云数据库（多端同步）**
   - Cloudflare 控制台 → **`Storage & Databases` → `D1 SQL Database` → `Create`**。
   - 点进 **`Console`**，把仓库根目录 `schema.sql` 全部内容复制进去执行一次。
   - 回到你的 Pages 项目 → **`Settings` → `Bindings` → `Add` → `D1 database`**：变量名严格填 **`DB`**。

3. **配置在线批改与语音评测密钥**
   - Pages 项目 → **`Settings` → `Variables and Secrets` → `Add`**，添加你在用的 AI Key：`DEEPSEEK_API_KEY` / `OPENAI_API_KEY`（+可选 `LLM_BASE_URL`、`LLM_MODEL`）/ `GEMINI_API_KEY`。
   - 若要自定义跨域来源，添加 `ALLOWED_ORIGINS`（多个域名用英文逗号分隔）。
   - 若要给口语启用免费 Whisper 语音转写兜底，在 `Bindings` 添加 **Workers AI**，变量名严格填 **`AI`**。

> **重要避坑**：
> - **绝对不要**在仓库里创建 `wrangler.toml`，以免覆盖你在 Cloudflare 后台手动绑定的 D1 和密钥。
> - 想给站点加私密访问锁，推荐用 Cloudflare 自带免费的 **Zero Trust → Access**（邮箱验证码登录）。

---

## 五、绑定你自己的专属域名（Custom Domain，可选）

绑上自己的域名后，不仅网址好记，而且**在国内访问 Cloudflare Pages 的稳定性也会明显提升**。

### 情况 A：你用的是 Cloudflare Pages（最丝滑，强烈推荐）
1. 如果域名是在 Namecheap 等平台通过学生包领的：先把域名免费添加到 Cloudflare（**`Add a site`** → 选 **Free** 计划），按提示把 Cloudflare 给的两条 `Nameservers` 填到域名商后台（通常 10 分钟–2 小时生效）。
2. 进入 Cloudflare **`Workers & Pages` → 你的项目 → `Custom domains` → `Set up a custom domain`**，输入 `brief.example.com` 或 `example.com` 并激活——Cloudflare 会**自动配好 DNS 解析与免费 HTTPS 证书**。
3. 如果你开启了云同步 / 在线 AI 批改，顺手补两处：
   - Cloudflare Pages 的 **`Variables and Secrets`** → 更新 `ALLOWED_ORIGINS`（例如 `https://brief.example.com`）；
   - GitHub Actions 的 **`Variables`** → 更新 `LIVE_SITE_URL`（例如 `https://brief.example.com`）。

### 情况 B：你用的是 GitHub Pages
1. 到你的域名商（如 Namecheap / Cloudflare DNS）添加解析记录：
   - **绑定子域名（推荐，如 `brief.example.com`）**：添加 1 条 **`CNAME`** 记录，主机记录（Host）填 `brief`，目标值（Value）填 `<你的GitHub用户名>.github.io`。
   - **绑定主域名（如 `example.com`）**：添加 GitHub 官方 4 条 **`A`** 记录，值分别为：
     `185.199.108.153`、`185.199.109.153`、`185.199.110.153`、`185.199.111.153`。
2. 回到 GitHub 仓库 **`Settings` → `Pages` → `Custom domain`**，填入你的域名点 Save，等 DNS 检查变绿后勾选 **`Enforce HTTPS`** 即可。

---

## 六、日常使用技巧 & 常见问题

### 1. 添加到手机桌面，像 App 一样打开（PWA）
- **iPhone (Safari)**：打开你的网站 → 底部「分享」图标 → **`添加到主屏幕`**。
- **Android (Chrome / Edge)**：打开你的网站 → 右上角菜单 → **`添加到主屏幕` / `安装应用`**。

### 2. 平时怎么改科目、考试预设或刷新时间？
- **改科目 / 考试预设 / 主题 / 新闻分类**：打开演示站的「配置向导（Studio）」，勾好后下载 `brief.config.yaml` 替换提交到仓库即可。
- **改每天自动刷新时间**：打开 `.github/workflows/daily-refresh.yml`，改其中的 `TZ` 和 `cron`（Studio 里会自动算好对应 UTC `cron` 表达式，直接抄就行）。

### 3. 常见问题速查
1. **没填 AI Key 为什么也能跑出完整网页？**
   系统内置了经过核验的离线兜底题库，哪怕还没填 Key 或某天接口波动也不会变白屏。填好 Key 后就会自动切到每日全新 AI 出题与双语新闻。
2. **白天改配置提交代码，会额外重跑 AI 花钱吗？**
   不会。代码推送触发默认开启同日快照复用（只重绘网页、不重跑 AI 和语音）；只有修改了实质内容配置或每天定时任务触发时才会重新生成。
3. **国内访问 `.pages.dev` 偏慢或打不开怎么办？**
   用 GitHub 学生包领一个免费域名（或自备域名）按第五节绑定到 Cloudflare Pages，访问稳定性会明显提升。
4. **纯 GitHub 版里点“AI 精批”提示未开启正常吗？**
   完全正常。纯静态版保护你的密钥安全，提供完整参考范文自查和本地录音对比；想在网页里直接点 AI 精批，随时按「方案二」叠加 Cloudflare 即可。
5. **不想让别人看到我的个人网站怎么加锁？**
   在 Cloudflare 控制台开启免费的 **Zero Trust → Access**（支持邮箱验证码登录，50 人以内免费）。
