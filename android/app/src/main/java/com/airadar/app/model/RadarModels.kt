package com.airadar.app.model

import kotlinx.serialization.Serializable

@Serializable
data class DailyDigest(
    val date: String = "",
    val updatedAt: String = "",
    val dailyBrief: String = "",
    val totalCount: Int = 0,
    val items: List<RadarItem> = emptyList()
)

@Serializable
data class RadarItem(
    val id: String,
    val source: String = "other",
    val sourceName: String = "",
    val originalTitle: String = "",
    val originalSummary: String = "",
    val titleZh: String = "",
    val summaryZh: String = "",
    val useCaseZh: String = "",
    val insightZh: String = "",
    val url: String = "",
    val discussionUrl: String = "",
    val metrics: String = "",
    val importance: Int = 3,
    val tags: List<String> = emptyList()
)

@Serializable
data class DigestIndex(
    val latestDate: String = "",
    val updatedAt: String = "",
    val dates: List<String> = emptyList()
)

enum class SourceFilter(val key: String, val label: String) {
    ALL("all", "全部"),
    GITHUB("github", "GitHub"),
    HACKER_NEWS("hackernews", "Hacker News"),
    BLOG("blog", "深度博客"),
    PAPER("paper", "前沿论文"),
    REDDIT("reddit", "Reddit"),
    BOOKMARKS("bookmarks", "我的收藏")
}
