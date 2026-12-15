package com.airadar.app.model

import kotlinx.serialization.Serializable

@Serializable
data class DailyDigest(
    val date: String = "",
    val updatedAt: String = "",
    val dailyBrief: String = "",
    val takeaways: List<String> = emptyList(),
    val totalCount: Int = 0,
    val sourceStats: Map<String, Int> = emptyMap(),
    val failedSources: List<String> = emptyList(),
    val items: List<RadarItem> = emptyList(),
    // 以下字段只在周报 / 月报中出现
    val periodType: String = "",
    val rangeLabel: String = "",
    val themes: List<Theme> = emptyList(),
    val dayCount: Int = 0,
    val sourceItemCount: Int = 0
)

@Serializable
data class Theme(
    val title: String = "",
    val summary: String = "",
    val itemIds: List<String> = emptyList()
)

@Serializable
data class PeriodRef(
    val id: String = "",
    val label: String = ""
)

enum class DigestMode(val label: String, val dir: String) {
    DAILY("日报", "archive"),
    WEEKLY("周报", "weekly"),
    MONTHLY("月报", "monthly")
}

@Serializable
data class RadarItem(
    val id: String,
    val source: String = "other",
    val sourceName: String = "",
    val originalTitle: String = "",
    val originalSummary: String = "",
    val titleZh: String = "",
    val oneLiner: String = "",
    val summaryZh: String = "",
    val useCaseZh: String = "",
    val insightZh: String = "",
    val category: String = "",
    val url: String = "",
    val discussionUrl: String = "",
    val metrics: String = "",
    val publishedAt: String = "",
    val importance: Int = 3,
    val tags: List<String> = emptyList(),
    val deepDive: DeepDive? = null,
    val relatedLinks: List<RelatedLink> = emptyList(),
    val digestDate: String = "",
    /** AI 原生工具/工作流（以 Agent 为核心重新设计的工具或做法） */
    val aiNative: Boolean = false,
    /** 团队试点价值 1-5 */
    val teamFit: Int = 1,
    /** 主编挑选的「团队可试」 */
    val teamPick: Boolean = false
) {
    val displayTitle: String get() = titleZh.ifBlank { originalTitle }
    val headline: String get() = oneLiner.ifBlank { summaryZh }
}

@Serializable
data class DeepDive(
    val problem: String = "",
    val howItWorks: String = "",
    val quickStart: String = "",
    val comparison: String = "",
    val concepts: List<Concept> = emptyList(),
    val verdict: String = "",
    val teamPilot: TeamPilot? = null
)

@Serializable
data class TeamPilot(
    val scenario: String = "",
    val steps: List<String> = emptyList(),
    val cost: String = "",
    val risks: String = "",
    val successMetric: String = ""
)

@Serializable
data class Concept(
    val term: String = "",
    val explain: String = ""
)

@Serializable
data class RelatedLink(
    val sourceName: String = "",
    val title: String = "",
    val url: String = ""
)

@Serializable
data class DigestIndex(
    val latestDate: String = "",
    val updatedAt: String = "",
    val dates: List<String> = emptyList(),
    val weeks: List<PeriodRef> = emptyList(),
    val months: List<PeriodRef> = emptyList()
)

enum class QuickFilter(val label: String) {
    ALL("全部"),
    AI_NATIVE("AI 原生"),
    FEATURED("精选"),
    UNREAD("未读"),
    BOOKMARKS("收藏")
}
