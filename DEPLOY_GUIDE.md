# 两档全自动云端上线指南（零本地折腾）

两种方案都是 **100% 云端每天自动更新**，完全不用每天开电脑跑脚本。区别只在要不要接入进阶的多端同步和网页内 AI 实时批改：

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

## 方案一：3 分钟纯 GitHub 云端自动上线（推荐先用这个）

1. **创建你自己的仓库副本**
   - 在模板仓库右上角点击 **`Use this template` → `Create a new repository`**，建议选 **`Private`（私有）**。
   - （注意：GitHub 免费账号下私有仓库若需 GitHub Pages 托管，可在仓库 Settings 里确认 Pages 可用性，或按需设为 Public / 直接跳到方案二用 Cloudflare Pages 私有部署。）

2. **（可选）用你的专属 `brief.config.yaml` 覆盖默认配置**
   - 打开在线演示站的「配置向导（Studio）」，勾选你想要的科目、考试预设、主题皮肤和新闻分类，下载生成的 `brief.config.yaml` 覆盖仓库根目录同名文件。

3. **填入 1 个 AI 密钥（只需填你用的那一家）**
   - 打开你的仓库 → **`Settings` → `Secrets and variables` → `Actions` → `Secrets`**：
     - 用 DeepSeek：添加 `DEEPSEEK_API_KEY`
     - 用 OpenAI / OpenRouter / 硅基流动 / 兼容中转：添加 `OPENAI_API_KEY`（并在 **`Variables`** 中可选添加 `LLM_PROVIDER=openai_compatible`、`LLM_BASE_URL`、`LLM_MODEL`）
     - 用 Gemini：添加 `GEMINI_API_KEY`

4. **开启 GitHub Pages**
   - 仓库 **`Settings` → `Pages` → `Build and deployment` → `Source`** 选择 **`GitHub Actions`**。

5. **手动跑通第一期**
   - 顶部 **`Actions`** → 左侧选 **`Daily Brief Refresh`** → 点击 **`Run workflow`**。
   - 约 2–4 分钟变绿后，打开 Pages 地址就能在手机上纯点击开刷！以后每天早上 **07:00（北京时间）** 自动刷新。

---

## 方案二（进阶完整体）：叠加 Cloudflare 解锁多端云同步 + 网页内 AI 实时批改

如果你已经在用方案一，随时可以无缝升级到方案二，只要补上下面 3 步：

1. **新建 Cloudflare Pages 空项目与 Token**
   - 登录 [Cloudflare Dashboard](https://dash.cloudflare.com/) → **`Workers & Pages` → `Create` → `Pages`**，建一个空项目（记下项目名）。
   - 右上角头像 → **`My Profile` → `API Tokens` → `Create Custom Token`**，给 **`Account` → `Cloudflare Pages` → `Edit`** 权限，复制 Token 和右侧栏的 **`Account ID`**。
   - 回到你的 GitHub 仓库 → **`Settings` → `Secrets and variables` → `Actions`**：
     - Secrets 添加：`CLOUDFLARE_API_TOKEN`、`CLOUDFLARE_ACCOUNT_ID`
     - Variables 添加：`CLOUDFLARE_PAGES_PROJECT`（填刚建的项目名）
   - 配好后，GitHub Actions 会自动改推到 Cloudflare Pages（并自动挂载仓库根目录的 `functions/` 接口）。

2. **创建免费 D1 云数据库（多端同步）**
   - Cloudflare 控制台 → **`Storage & Databases` → `D1 SQL Database` → `Create`**。
   - 点进 **`Console`**，复制仓库根目录 `schema.sql` 全部内容执行一次。
   - 回到你的 Pages 项目 → **`Settings` → `Bindings` → `Add` → `D1 database`**：变量名严格填 **`DB`**。

3. **配置在线批改与语音评测密钥**
   - Pages 项目 → **`Settings` → `Variables and Secrets` → `Add`**，添加你在用的 AI Key：`DEEPSEEK_API_KEY` / `OPENAI_API_KEY`（+可选 `LLM_BASE_URL`、`LLM_MODEL`）/ `GEMINI_API_KEY`。
   - 若要自定义跨域来源，添加 `ALLOWED_ORIGINS`（英文逗号分隔）。
   - 若要给口语启用免费 Whisper 语音转写兜底，在 `Bindings` 添加 **Workers AI**，变量名严格填 **`AI`**。

> **重要避坑**：
> - **绝对不要**在仓库里创建 `wrangler.toml`，以免覆盖你在 Cloudflare 后台手动绑定的 D1 和密钥。
> - 想给站点加私密访问锁，推荐用 Cloudflare 自带免费的 **Zero Trust → Access**（邮箱验证码登录）。
