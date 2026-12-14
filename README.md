# AI 前沿雷达（AI Radar）—— 每日中文 AI 情报安卓 App

把高信噪比的前沿 AI 信息源沉淀为一个**零服务器成本、每天自动抓取并翻译成中文**的原生 Android 应用（Kotlin + Jetpack Compose）。

---

## 核心特性

1. **多源高信噪比自动抓取**（[fetch_and_translate.py](pipeline/fetch_and_translate.py)）：
   * **GitHub Trending**：每日 AI / Agent / 开源工具热门榜
   * **Hacker News**：高赞 `Show HN` 与 AI 讨论（附带直达评论区入口）
   * **深度博客**：Simon Willison's Weblog、Latent Space
   * **一线社区**：Reddit `r/LocalLLaMA`、`r/AI_Agents`
2. **AI 中文翻译与场景提炼**：
   * 兼容所有 **OpenAI 格式 API**（DeepSeek、Gemini 兼容接口、OpenAI、硅基流动等）
   * 自动生成 **今日趋势速览** + 每条资讯的 **中文标题 / 一句话核心摘要 / 适用场景 / 标签**
   * 未配置 API Key 时自动优雅降级保留原文，流程永不中断
3. **原生 Android App（Material 3）**：
   * 零成本消费 GitHub 静态 JSON（优先走 **jsDelivr CDN**，国内流畅访问，失败自动回退 GitHub Raw）
   * 支持 **按来源筛选、关键字搜索、历史 30 天日报切换、本地收藏、一键分享、深/浅色主题**
   * 云端打包时自动注入你的 GitHub 仓库地址，**安装 APK 后开箱即用**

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
2. 在 **Variables** 标签页新增 `Repository variables`（以 DeepSeek 为例，可按需替换）：
   * `LLM_BASE_URL`：`https://api.deepseek.com/v1`（如用 OpenAI 可不填；硅基流动填 `https://api.siliconflow.cn/v1`）
   * `LLM_MODEL`：`deepseek-chat`（如用 OpenAI 可填 `gpt-4o-mini`）

> **说明**：开启 Actions 写入权限（Settings → Actions → General → Workflow permissions → 选择 **Read and write permissions**）。

### 第 3 步：触发首次抓取 & 下载安装 APK

1. 打开仓库的 **Actions** 标签页：
   * 点击 **Daily AI Radar Digest** → **Run workflow**，等待约 30 秒，即可看到 `data/latest.json` 自动更新为今天的中文日报（之后每天北京时间 **07:30** 自动运行）。
   * 点击 **Build Android APK**（首次 push 已自动触发，也可手动点 Run workflow），等待 2～3 分钟编译完成。
2. 在 **Build Android APK** 运行结果页底部的 **Artifacts** 区域，下载 `ai-radar-android-apk`，解压出 `app-debug.apk` 传到安卓手机安装即可！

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
│   └── archive/YYYY-MM-DD.json
└── android/                   # 原生 Kotlin + Jetpack Compose Android 工程
```

---

## 常见问题

* **Q：装好 APK 后打开显示的是“内置示例数据”？**
  * 如果你是通过 GitHub Actions 编译的 APK，会自动绑定你的仓库；如果是本地编译或换了仓库名，点 App 右上角 **设置（齿轮图标）**，填入 `你的用户名/仓库名` 保存即可。
* **Q：想增加自己的 RSS 源（比如某个博客或 Newsletter）？**
  * 直接编辑 `pipeline/fetch_and_translate.py` 中的 `main()`，照着 `fetch_rss_source(...)` 再加一行提交即可，第二天早上自动生效。
