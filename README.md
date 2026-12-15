# AI 前沿雷达（AI Radar）—— 每日中文 AI 情报安卓 App

把高信噪比的前沿 AI 信息源沉淀为一个**零服务器成本、每天自动抓取并翻译成中文**的原生 Android 应用（Kotlin + Jetpack Compose）。

---

## 核心特性

1. **多源高信噪比自动抓取**（[fetch_and_translate.py](pipeline/fetch_and_translate.py)）：
   * **官方一手发布**：OpenAI、Anthropic、Google DeepMind、Google AI、Hugging Face 博客
   * **开源与模型**：GitHub Trending（日榜 + 周榜，只收 AI 相关）、**GitHub 新星**（近 3 周新建、星数涨得快的 Agent / MCP / Skill / 编程助手类仓库，专门捞 multica 这种还没上 Trending 的早期工具）、HF 热门模型（跳过量化/微调衍生版）
   * **关注项目更新**：[watchlist.txt](pipeline/watchlist.txt) 里的项目（如 multica、orca、claude-code）一发正式版就推送，并解读 Release Notes
   * **社区与深度**：Hacker News 高赞（附带热门评论作为社区观点）、Simon Willison、Latent Space、Ahead of AI、Interconnects、Import AI
   * **论文**：HF Daily Papers；**中文**：量子位、宝玉
   * 自动补抓 README（优先保留安装/上手/原理/架构章节）、原文正文，拒绝看标题瞎猜
   * 按来源设置时效窗口 + `data/seen.json` 跨天去重：旧文不进来，同一条不会连推多天
2. **大模型三阶段解读**（兼容所有 **OpenAI 格式 API**）：
   * 阶段 1：每条生成 中文标题 / 一句话 / 是什么 / 适用场景 / 启发 / 主题分类 / 标签
   * 阶段 2：全局取舍，选出「🔥 必看」（≤3）和「★ 推荐」（≤6），合并同一事件的重复报道，生成今日速览和 3 条要点
   * 阶段 3：只对必看/推荐条目生成 **深度解读**：解决什么痛点 / 核心思路 / 上手实战 / 同类对比 / 前置概念 / 值不值得花时间
   * 调用失败自动重试；未配置 API Key 时保留原文，流程不中断；抓取失败的源会显示在 App 速览卡底部
   * **周报 / 月报**（[period_digest.py](pipeline/period_digest.py)）：每天滚动汇总本周、本月的日报，归纳 3-5 条主线趋势（关联具体条目）、选出周期必看，写回顾和要点；候选不变时不重复调用大模型。补生成：`python pipeline/period_digest.py 2026-12-14`
3. **原生 Android App（Material 3）**：
   * 列表按「🧪 团队可试 / 🔥 必看 / ★ 值得一看 / 其他」分组，卡片带「团队可试」「AI 原生」标记，点开详情页最上方就是团队试点建议，分享时一并带上，可直接转发到团队群
   * **已读状态**、AI 原生 / 精选 / 未读 / 收藏快捷筛选、按主题分类筛选、点标签即搜索、历史 30 天日报
   * 点标题切换 **日报 / 周报 / 月报**；周报月报展示主线趋势，并提示「你还有 N 条精选没看」，一点即筛出未读
   * **推送**：新日报生成后通知一次；新的一周 / 一个月开始时，如果上个周期还有精选没看，再提醒一次回顾
   * 零成本消费 GitHub 静态 JSON（优先走 **jsDelivr CDN**，每日生成后自动刷新 CDN 缓存，失败回退 GitHub Raw）
   * 签名固定 + versionCode 自增，新版 APK 可直接覆盖安装，收藏和已读不丢

---

## 3 步部署上线（本地无需安装 Android Studio）

### 第 1 步：把 `ai-radar` 目录推到你的 GitHub 公开仓库

在 GitHub 新建一个 **Public（公开）仓库**（例如 `ai-radar`，公开仓库才能免费使用 jsDelivr CDN 和无限 GitHub Actions 分钟数），然后推送代码：

```bash
cd ai-radar
git init -b main
git add .
git commit -m "feat: init AI Radar Android app and daily digest pipeline"
git remote add origin https://github.com/<你的用户名>/ai-radar.git
git push -u origin main
```

### 第 2 步：配置大模型翻译密钥（Secrets & Variables）

进入你的 GitHub 仓库 → **Settings → Secrets and variables → Actions**：

1. 在 **Secrets** 标签页新增 `Repository secret`：
   * `LLM_API_KEY`：你的大模型 API Key
2. 在 **Variables** 标签页新增 `Repository variables`（不填时默认腾讯云 TokenHub `deepseek/deepseek-v4-pro`）：
   * `LLM_BASE_URL`：如 `https://api.deepseek.com/v1`、`https://api.siliconflow.cn/v1`
   * `LLM_MODEL`：如 `deepseek-chat`
3. （可选）使用私有签名：在 Secrets 新增 `SIGNING_KEYSTORE_BASE64`（`base64 -i your.keystore`）、`SIGNING_STORE_PASSWORD`、`SIGNING_KEY_ALIAS`、`SIGNING_KEY_PASSWORD`。不配置时使用仓库内置的 `android/app/radar-ci.keystore`，签名同样固定，但它是公开的，只适合自用。

> **说明**：开启 Actions 写入权限（Settings → Actions → General → Workflow permissions → 选择 **Read and write permissions**）。

### 第 3 步：触发首次抓取 & 下载安装 APK

1. 打开仓库的 **Actions** 标签页：
   * 点击 **Daily AI Radar Digest** → **Run workflow**，等待约 30 秒，即可看到 `data/latest.json` 自动更新为今天的中文日报（之后每天北京时间 **07:30** 自动运行）。
   * 点击 **Build Android APK**（首次 push 已自动触发，也可手动点 Run workflow），等待 2～3 分钟编译完成。
2. 在 **Build Android APK** 运行结果页底部的 **Artifacts** 区域，下载 `ai-radar-android-apk`，解压出 `ai-radar-<编号>.apk` 传到安卓手机安装即可！推送 `v*` 标签（如 `git tag v3.0.0 && git push --tags`）会自动发布到 GitHub Release。

---

## 目录结构

```text
ai-radar/
├── .github/workflows/
│   ├── daily-digest.yml       # 每天 07:30 CST 自动抓取 + AI 翻译并提交 JSON
│   └── build-apk.yml          # 自动编译 Android APK 并上传 Artifact / Release
├── pipeline/
│   ├── fetch_and_translate.py # 多源抓取 + OpenAI 兼容翻译摘要脚本
│   └── requirements.txt
├── data/
│   ├── latest.json            # 最新一期日报（App 默认读取）
│   ├── index.json             # 历史日期索引（最近 30 天）
│   ├── archive/YYYY-MM-DD.json
│   ├── weekly/YYYY-Www.json   # 周报（每天滚动更新本周）
│   └── monthly/YYYY-MM.json   # 月报
└── android/                   # 原生 Kotlin + Jetpack Compose Android 工程
```

---

## 常见问题

* **Q：装好 APK 后打开显示的是“内置示例数据”？**
  * 如果你是通过 GitHub Actions 编译的 APK，会自动绑定你的仓库；如果是本地编译或换了仓库名，点 App 右上角 **设置（齿轮图标）**，填入 `你的用户名/仓库名` 保存即可。
* **Q：想关注某个开源项目的新版本？**
  * 在 `pipeline/watchlist.txt` 加一行 `owner/repo`，有正式 Release 时会进入当天日报（nightly/alpha/beta/rc 自动跳过）。
* **Q：想增加自己的 RSS 源（比如某个博客或 Newsletter）？**
  * 在 `pipeline/fetch_and_translate.py` 顶部的 `RSS_SOURCES` 里加一项（`max_age_hours` 控制时效窗口），第二天早上自动生效。
* **Q：为什么没有 Reddit？**
  * Reddit 已关闭匿名 RSS（返回 404 / 跳转登录），从 GitHub Actions 也会被 403，已下线。
