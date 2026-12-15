package com.airadar.app.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.OpenInNew
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.BookmarkBorder
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.airadar.app.model.RadarItem
import com.airadar.app.model.TeamPilot

@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun ItemDetailScreen(
    item: RadarItem,
    isBookmarked: Boolean,
    onBack: () -> Unit,
    onToggleBookmark: () -> Unit
) {
    val context = LocalContext.current
    BackHandler(onBack = onBack)
    val deep = item.deepDive

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(item.sourceName.ifBlank { "详情" }, style = MaterialTheme.typography.titleMedium) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "返回")
                    }
                },
                actions = {
                    IconButton(onClick = { shareItem(context, item) }) {
                        Icon(Icons.Default.Share, contentDescription = "分享")
                    }
                    IconButton(onClick = onToggleBookmark) {
                        Icon(
                            if (isBookmarked) Icons.Default.Bookmark else Icons.Default.BookmarkBorder,
                            contentDescription = "收藏",
                            tint = if (isBookmarked) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurface
                        )
                    }
                }
            )
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 8.dp)
        ) {
            FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                AiNativePill(item)
                ImportancePill(item.importance)
                if (item.category.isNotBlank()) Pill(item.category, MaterialTheme.colorScheme.secondary)
                if (item.metrics.isNotBlank()) Pill(item.metrics, sourceColor(item.source))
            }
            Spacer(Modifier.height(12.dp))
            SelectionContainer {
                Text(item.displayTitle, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            }
            if (item.originalTitle.isNotBlank() && item.originalTitle != item.titleZh) {
                Spacer(Modifier.height(4.dp))
                Text(item.originalTitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (item.oneLiner.isNotBlank()) {
                Spacer(Modifier.height(14.dp))
                Text(
                    text = item.oneLiner,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(MaterialTheme.colorScheme.primaryContainer)
                        .padding(12.dp),
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onPrimaryContainer
                )
            }

            deep?.teamPilot?.let { TeamPilotCard(it, item.teamFit) }

            SelectionContainer {
                Column {
                    Section("这是什么", item.summaryZh)
                    Section("解决什么痛点", deep?.problem.orEmpty())
                    Section("核心思路", deep?.howItWorks.orEmpty())
                    deep?.quickStart?.takeIf { it.isNotBlank() }?.let { CodeSection("上手实战", it) }
                    Section("适合谁 / 什么场景", item.useCaseZh)
                    Section("同类对比", deep?.comparison.orEmpty())
                    if (!deep?.concepts.isNullOrEmpty()) {
                        SectionTitle("前置概念")
                        deep!!.concepts.forEach { c ->
                            Row(modifier = Modifier.padding(vertical = 3.dp)) {
                                Text("${c.term}：", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold)
                                Text(c.explain, style = MaterialTheme.typography.bodyMedium, lineHeight = 22.sp)
                            }
                        }
                    }
                    Section("启发与思考", item.insightZh)
                    Section("值不值得花时间", deep?.verdict.orEmpty())
                }
            }

            if (item.relatedLinks.isNotEmpty()) {
                SectionTitle("其他来源的报道")
                item.relatedLinks.forEach { link ->
                    Text(
                        text = "· ${link.sourceName}：${link.title}",
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { openExternalUrl(context, link.url) }
                            .padding(vertical = 6.dp),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.primary
                    )
                }
            }

            Spacer(Modifier.height(20.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(onClick = { openExternalUrl(context, item.url) }) {
                    Icon(Icons.AutoMirrored.Filled.OpenInNew, contentDescription = null)
                    Spacer(Modifier.padding(start = 6.dp))
                    Text("查看原文")
                }
                if (item.discussionUrl.isNotBlank() && item.discussionUrl != item.url) {
                    OutlinedButton(onClick = { openExternalUrl(context, item.discussionUrl) }) {
                        Text("HN 评论区")
                    }
                }
            }
            Spacer(Modifier.height(32.dp))
        }
    }
}

@Composable
private fun TeamPilotCard(pilot: TeamPilot, teamFit: Int) {
    val green = Color(0xFF059669)
    Spacer(Modifier.height(14.dp))
    SelectionContainer {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(green.copy(alpha = 0.10f))
                .padding(14.dp)
        ) {
            Row {
                Text("🧪 团队试点建议", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold, color = green)
                Spacer(Modifier.weight(1f))
                Text("试点价值 ${"★".repeat(teamFit.coerceIn(1, 5))}", style = MaterialTheme.typography.labelMedium, color = green)
            }
            PilotLine("先试什么", pilot.scenario)
            if (pilot.steps.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))
                Text("试点步骤", style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
                pilot.steps.forEachIndexed { i, step ->
                    Text("${i + 1}. $step", style = MaterialTheme.typography.bodyMedium, lineHeight = 22.sp, modifier = Modifier.padding(top = 2.dp))
                }
            }
            PilotLine("投入", pilot.cost)
            PilotLine("风险与前提", pilot.risks)
            PilotLine("怎么判断有效", pilot.successMetric)
        }
    }
}

@Composable
private fun PilotLine(label: String, body: String) {
    if (body.isBlank()) return
    Spacer(Modifier.height(8.dp))
    Text(label, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.Bold)
    Text(body, style = MaterialTheme.typography.bodyMedium, lineHeight = 22.sp)
}

@Composable
private fun SectionTitle(title: String) {
    Spacer(Modifier.height(18.dp))
    Text(title, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
    Spacer(Modifier.height(6.dp))
}

@Composable
private fun Section(title: String, body: String) {
    if (body.isBlank()) return
    SectionTitle(title)
    Text(body, style = MaterialTheme.typography.bodyMedium, lineHeight = 24.sp, color = MaterialTheme.colorScheme.onSurface)
}

@Composable
private fun CodeSection(title: String, body: String) {
    SectionTitle(title)
    Text(
        text = body,
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(10.dp))
            .background(MaterialTheme.colorScheme.surfaceVariant)
            .padding(12.dp),
        style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
        lineHeight = 20.sp,
        color = MaterialTheme.colorScheme.onSurface
    )
}
