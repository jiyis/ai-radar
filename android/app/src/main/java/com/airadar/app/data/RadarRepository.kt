package com.airadar.app.data

import android.content.Context
import com.airadar.app.BuildConfig
import com.airadar.app.model.Concept
import com.airadar.app.model.DailyDigest
import com.airadar.app.model.DeepDive
import com.airadar.app.model.DigestMode
import com.airadar.app.model.TeamPilot
import com.airadar.app.model.DigestIndex
import com.airadar.app.model.RadarItem
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.util.concurrent.TimeUnit

class RadarRepository(context: Context) {

    private val prefs = context.getSharedPreferences("ai_radar_prefs", Context.MODE_PRIVATE)
    private val json = Json {
        ignoreUnknownKeys = true
        coerceInputValues = true
    }

    private val client = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()

    fun getConfiguredRepo(): String {
        val saved = prefs.getString(KEY_REPO, null)
        if (!saved.isNullOrBlank()) return saved.trim()
        return BuildConfig.DEFAULT_REPO.trim()
    }

    fun saveConfiguredRepo(repoOrUrl: String) {
        prefs.edit().putString(KEY_REPO, repoOrUrl.trim()).apply()
    }

    fun getUseCdn(): Boolean = prefs.getBoolean(KEY_USE_CDN, true)

    fun saveUseCdn(useCdn: Boolean) {
        prefs.edit().putBoolean(KEY_USE_CDN, useCdn).apply()
    }

    fun getDarkModeOverride(): Boolean? {
        return when (prefs.getInt(KEY_DARK_MODE, 0)) {
            1 -> true
            2 -> false
            else -> null
        }
    }

    fun saveDarkModeOverride(dark: Boolean?) {
        val code = when (dark) {
            true -> 1
            false -> 2
            null -> 0
        }
        prefs.edit().putInt(KEY_DARK_MODE, code).apply()
    }

    fun getBookmarks(): List<RadarItem> {
        val raw = prefs.getString(KEY_BOOKMARKS, null) ?: return emptyList()
        return runCatching { json.decodeFromString<List<RadarItem>>(raw) }.getOrDefault(emptyList())
    }

    fun toggleBookmark(item: RadarItem): List<RadarItem> {
        val current = getBookmarks().toMutableList()
        val existingIndex = current.indexOfFirst { it.id == item.id }
        if (existingIndex >= 0) {
            current.removeAt(existingIndex)
        } else {
            current.add(0, item)
        }
        prefs.edit().putString(KEY_BOOKMARKS, json.encodeToString(current)).apply()
        return current
    }

    fun getReadIds(): Set<String> = prefs.getStringSet(KEY_READ_IDS, emptySet()).orEmpty().toSet()

    fun markRead(id: String): Set<String> {
        val current = getReadIds()
        if (id in current) return current
        // 只保留最近约 1500 条，避免无限增长；id 本身没有时间信息，超限时整体裁掉一半
        val base = if (current.size > 1500) current.drop(current.size / 2).toSet() else current
        val updated = base + id
        prefs.edit().putStringSet(KEY_READ_IDS, updated).apply()
        return updated
    }

    fun getNotifyEnabled(): Boolean = prefs.getBoolean(KEY_NOTIFY, true)

    fun saveNotifyEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_NOTIFY, enabled).apply()
    }

    fun getLastNotifiedDate(): String = prefs.getString(KEY_LAST_NOTIFIED, "").orEmpty()

    fun saveLastNotifiedDate(date: String) {
        prefs.edit().putString(KEY_LAST_NOTIFIED, date).apply()
    }

    fun loadCachedDigest(): DailyDigest? {
        val raw = prefs.getString(KEY_CACHED_DIGEST, null) ?: return null
        return runCatching { json.decodeFromString<DailyDigest>(raw) }.getOrNull()
    }

    private fun saveCachedDigest(digest: DailyDigest) {
        runCatching {
            prefs.edit().putString(KEY_CACHED_DIGEST, json.encodeToString(digest)).apply()
        }
    }

    private fun buildCandidateBaseUrls(repoOrUrl: String, useCdn: Boolean): List<String> {
        val trimmed = repoOrUrl.trim().trimEnd('/')
        if (trimmed.isEmpty()) return emptyList()
        if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
            return listOf(trimmed)
        }
        val cdn = "https://cdn.jsdelivr.net/gh/$trimmed@main/data"
        val raw = "https://raw.githubusercontent.com/$trimmed/main/data"
        return if (useCdn) listOf(cdn, raw) else listOf(raw, cdn)
    }

    private suspend fun fetchTextWithFallback(pathSuffix: String): String = withContext(Dispatchers.IO) {
        val repo = getConfiguredRepo()
        val bases = buildCandidateBaseUrls(repo, getUseCdn())
        if (bases.isEmpty()) {
            throw IllegalStateException("未配置 GitHub 仓库数据源")
        }
        var lastError: Exception? = null
        for (base in bases) {
            val url = "$base/$pathSuffix?t=${System.currentTimeMillis() / 60000}"
            try {
                val req = Request.Builder()
                    .url(url)
                    .header("User-Agent", "AIRadar-Android/1.0")
                    .build()
                client.newCall(req).execute().use { resp ->
                    if (resp.isSuccessful) {
                        val body = resp.body?.string()
                        if (!body.isNullOrBlank()) return@withContext body
                    }
                    lastError = IOException("HTTP ${resp.code} ($url)")
                }
            } catch (e: Exception) {
                lastError = e
            }
        }
        throw lastError ?: IOException("数据拉取失败")
    }

    suspend fun fetchLatestDigest(): Result<DailyDigest> = runCatching {
        val body = fetchTextWithFallback("latest.json")
        val digest = json.decodeFromString<DailyDigest>(body)
        saveCachedDigest(digest)
        digest
    }

    suspend fun fetchDigestByDate(date: String): Result<DailyDigest> = runCatching {
        val body = fetchTextWithFallback("archive/$date.json")
        json.decodeFromString<DailyDigest>(body)
    }

    suspend fun fetchPeriodDigest(mode: DigestMode, id: String): Result<DailyDigest> = runCatching {
        val body = fetchTextWithFallback("${mode.dir}/$id.json")
        json.decodeFromString<DailyDigest>(body)
    }

    fun getLastPeriodNotified(mode: DigestMode): String = prefs.getString("last_notified_${mode.dir}", "").orEmpty()

    fun saveLastPeriodNotified(mode: DigestMode, id: String) {
        prefs.edit().putString("last_notified_${mode.dir}", id).apply()
    }

    suspend fun fetchIndex(): Result<DigestIndex> = runCatching {
        val body = fetchTextWithFallback("index.json")
        json.decodeFromString<DigestIndex>(body)
    }

    fun getBuiltinSampleDigest(): DailyDigest = DailyDigest(
        date = "示例数据",
        updatedAt = "本地内置预览",
        dailyBrief = "这是内置演示日报。点击右上角「设置」填入你的 GitHub 仓库名（如 yourname/ai-radar），即可每天自动同步最新翻译的前沿 AI 日报。",
        totalCount = 4,
        items = listOf(
            RadarItem(
                id = "demo-orca",
                source = "github",
                sourceName = "GitHub Trending",
                originalTitle = "stablyai/orca",
                titleZh = "stablyai/orca：基于 Git Worktree 隔离的多 Agent 开发工作站",
                summaryZh = "开源桌面端 Agent 开发环境，默认给每个任务分配独立 Git Worktree 与分支，内置终端、Diff 批注和 Chromium 浏览器，彻底解决多 Agent 并行冲突。",
                useCaseZh = "适合单兵高并发开发，同时指挥 3~5 个编程 Agent 并行干活。",
                url = "https://github.com/stablyai/orca",
                metrics = "★ 热门开源 · TypeScript",
                tags = listOf("开源工具", "Agent", "Worktree")
            ),
            RadarItem(
                id = "demo-t3code",
                source = "github",
                sourceName = "GitHub Trending",
                originalTitle = "pingdotgg/t3code",
                titleZh = "pingdotgg/t3code：极简跨端编程 Agent 控制平面",
                summaryZh = "把本地 CLI 编程 Agent 包装成类似收件箱的任务线程，支持中途纠偏、排队追问以及手机端远程审批 Diff。",
                useCaseZh = "适合偏爱极简工作流、离开电脑也想用手机审批代码的开发者。",
                url = "https://github.com/pingdotgg/t3code",
                metrics = "★ 热门开源 · TypeScript",
                tags = listOf("开源工具", "Agent", "跨端")
            ),
            RadarItem(
                id = "demo-multica",
                source = "github",
                sourceName = "GitHub Trending",
                originalTitle = "multica-ai/multica",
                titleZh = "multica-ai/multica：人机协同的团队级 Agent 任务看板",
                oneLiner = "把编程 Agent 当队友放进团队看板",
                summaryZh = "可自托管的团队协作平台，把 Claude Code、Codex 等编程 Agent 接入同一个共享看板，直接给 Agent 指派 Issue、后台跑定时检查，并一起评审 Diff。",
                useCaseZh = "适合多人研发团队把 AI 纳入标准 Issue → PR 工程治理流程。",
                category = "Agent",
                importance = 5,
                aiNative = true,
                teamFit = 5,
                teamPick = true,
                url = "https://github.com/multica-ai/multica",
                metrics = "★ 热门开源 · Go / Next.js",
                tags = listOf("团队协作", "Agent", "自托管"),
                deepDive = DeepDive(
                    problem = "每个人各自在本地开 Agent，任务分配、进度和产出都散落在个人终端里，团队看不到也没法统一评审。",
                    howItWorks = "Go 后端 + PostgreSQL 维护看板和任务状态；每台开发机运行一个 Agent daemon，通过 WebSocket 接收任务，在代码旁边拉起 Claude Code / Codex 等 Agent 执行，结果以 Diff 回到看板。",
                    quickStart = "按 README 的 Quickstart 下载桌面端或自托管部署，然后在本机启动 Agent daemon 并把仓库连接到看板。",
                    comparison = "orca 侧重单人用 Worktree 并行多个 Agent；multica 侧重团队层面的任务分配与协同评审。",
                    concepts = listOf(
                        Concept("Agent daemon", "常驻在开发机上的进程，负责接任务并调用本地编程 Agent"),
                        Concept("自托管", "服务端部署在自己的机器或云上，代码和数据不经过第三方")
                    ),
                    verdict = "适合已经在用编程 Agent 的小团队；个人开发者用 orca 这类单机工具更轻。",
                    teamPilot = TeamPilot(
                        scenario = "先拿团队里重复性高的小需求（文案修改、补单测、依赖升级）派给 Agent，走看板 → Diff 评审流程。",
                        steps = listOf(
                            "自托管部署服务端，或先用桌面端在一个非核心仓库试跑",
                            "2-3 名同学在本机启动 Agent daemon，接入同一个看板",
                            "每人每天派 1-2 个小 Issue 给 Agent，产出统一在看板上评审",
                            "两周后复盘：哪些类型的任务交给 Agent 最划算"
                        ),
                        cost = "部署约半天；需要 Claude Code / Codex 等 Agent 的账号或模型额度；试点约 2 周、2-3 人。",
                        risks = "Agent 在开发机上直接改代码，需要限定仓库和权限；项目迭代快，接口可能变动。",
                        successMetric = "Agent 产出被合入的比例、每周节省的人力小时数、评审返工次数。"
                    )
                )
            ),
            RadarItem(
                id = "demo-simon",
                source = "blog",
                sourceName = "Simon Willison",
                originalTitle = "Simon Willison's Weblog",
                titleZh = "Simon Willison 技术博客：高信噪比 AI 工程实践",
                summaryZh = "持续追踪大模型、MCP、Skill 与开源编程工具的第一手实战评测，帮助开发者过滤噪音、看清工程演进方向。",
                useCaseZh = "适合每周精读，把握 AI 工程领域的核心趋势。",
                url = "https://simonwillison.net/",
                metrics = "深度长文",
                tags = listOf("深度长文", "最佳实践")
            )
        )
    )

    companion object {
        private const val KEY_REPO = "configured_repo"
        private const val KEY_USE_CDN = "use_cdn"
        private const val KEY_DARK_MODE = "dark_mode_override"
        private const val KEY_BOOKMARKS = "bookmarks_json"
        private const val KEY_CACHED_DIGEST = "cached_digest_json"
        private const val KEY_READ_IDS = "read_ids"
        private const val KEY_NOTIFY = "notify_enabled"
        private const val KEY_LAST_NOTIFIED = "last_notified_date"
    }
}
