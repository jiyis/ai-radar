package com.airadar.app.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.airadar.app.model.RadarItem

fun sourceColor(source: String): Color = when (source) {
    "github" -> Color(0xFF6366F1)
    "hackernews" -> Color(0xFFF97316)
    "official" -> Color(0xFF0EA5E9)
    "blog" -> Color(0xFF10B981)
    "paper" -> Color(0xFFEC4899)
    "model" -> Color(0xFFF59E0B)
    "release" -> Color(0xFF8B5CF6)
    "cn" -> Color(0xFFEF4444)
    else -> Color(0xFF64748B)
}

@Composable
fun Pill(text: String, color: Color, modifier: Modifier = Modifier, bold: Boolean = false) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(6.dp))
            .background(color.copy(alpha = 0.14f))
            .padding(horizontal = 7.dp, vertical = 3.dp)
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.labelSmall,
            fontWeight = if (bold) FontWeight.Bold else FontWeight.SemiBold,
            color = color
        )
    }
}

@Composable
fun ImportancePill(importance: Int) {
    when {
        importance >= 5 -> Pill("🔥 必看", Color(0xFFD97706), bold = true)
        importance == 4 -> Pill("★ 推荐", Color(0xFFD97706), bold = true)
    }
}

@Composable
fun AiNativePill(item: RadarItem) {
    when {
        item.teamPick -> Pill("🧪 团队可试", Color(0xFF059669), bold = true)
        item.aiNative -> Pill("AI 原生", Color(0xFF7C3AED), bold = true)
    }
}

fun openExternalUrl(context: Context, url: String) {
    if (url.isBlank()) return
    runCatching {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    }
}

fun shareItem(context: Context, item: RadarItem) {
    val shareText = buildString {
        appendLine("【AI 前沿雷达】${item.displayTitle}")
        if (item.oneLiner.isNotBlank()) appendLine(item.oneLiner)
        if (item.summaryZh.isNotBlank()) appendLine("是什么：${item.summaryZh}")
        item.deepDive?.howItWorks?.takeIf { it.isNotBlank() }?.let { appendLine("核心思路：$it") }
        if (item.insightZh.isNotBlank()) appendLine("启发：${item.insightZh}")
        item.deepDive?.teamPilot?.let { p ->
            appendLine()
            appendLine("🧪 团队试点建议")
            if (p.scenario.isNotBlank()) appendLine("先试：${p.scenario}")
            p.steps.forEachIndexed { i, s -> appendLine("${i + 1}. $s") }
            if (p.cost.isNotBlank()) appendLine("投入：${p.cost}")
            if (p.risks.isNotBlank()) appendLine("风险：${p.risks}")
            if (p.successMetric.isNotBlank()) appendLine("衡量：${p.successMetric}")
            appendLine()
        }
        append(item.url)
    }
    val intent = Intent(Intent.ACTION_SEND).apply {
        type = "text/plain"
        putExtra(Intent.EXTRA_TEXT, shareText)
    }
    context.startActivity(Intent.createChooser(intent, "分享前沿 AI 资讯"))
}
