package com.airadar.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.MenuBook
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material.icons.filled.Bookmark
import androidx.compose.material.icons.filled.BookmarkBorder
import androidx.compose.material.icons.filled.CalendarMonth
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.airadar.app.model.DailyDigest
import com.airadar.app.model.DigestMode
import com.airadar.app.model.QuickFilter
import com.airadar.app.model.RadarItem

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RadarScreen(viewModel: RadarViewModel) {
    val state by viewModel.uiState.collectAsState()
    val listState = rememberLazyListState()

    var showSearch by remember { mutableStateOf(false) }
    var showDateMenu by remember { mutableStateOf(false) }
    var showModeMenu by remember { mutableStateOf(false) }
    var showSettings by remember { mutableStateOf(false) }

    state.openedItem?.let { opened ->
        ItemDetailScreen(
            item = opened,
            isBookmarked = state.bookmarkedIds.contains(opened.id),
            onBack = viewModel::closeItem,
            onToggleBookmark = { viewModel.toggleBookmark(opened) }
        )
        return
    }

    Scaffold(
        topBar = {
            TopAppBar(
                title = {
                    Box {
                        Column(modifier = Modifier.clickable { showModeMenu = true }) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Text(
                                    text = "AI 前沿雷达 · ${state.mode.label}",
                                    style = MaterialTheme.typography.titleLarge,
                                    fontWeight = FontWeight.Bold,
                                    maxLines = 1,
                                    overflow = TextOverflow.Ellipsis,
                                    modifier = Modifier.weight(1f, fill = false)
                                )
                                Icon(Icons.Default.ArrowDropDown, contentDescription = "切换日报/周报/月报")
                            }
                            val subtitle = state.digest?.let { d ->
                                if (state.mode == DigestMode.DAILY) "${d.date} · ${d.updatedAt}"
                                else "${d.rangeLabel.ifBlank { d.date }} · ${d.dayCount} 期日报汇总"
                            } ?: "每日中文精选"
                            Text(subtitle, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        DropdownMenu(expanded = showModeMenu, onDismissRequest = { showModeMenu = false }) {
                            DigestMode.entries.forEach { mode ->
                                DropdownMenuItem(
                                    text = {
                                        Text(
                                            text = when (mode) {
                                                DigestMode.DAILY -> "日报：每天精选"
                                                DigestMode.WEEKLY -> "周报：本周回顾"
                                                DigestMode.MONTHLY -> "月报：本月回顾"
                                            },
                                            fontWeight = if (mode == state.mode) FontWeight.Bold else FontWeight.Normal
                                        )
                                    },
                                    onClick = {
                                        showModeMenu = false
                                        viewModel.selectMode(mode)
                                    }
                                )
                            }
                        }
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(containerColor = MaterialTheme.colorScheme.surface),
                actions = {
                    IconButton(onClick = {
                        showSearch = !showSearch
                        if (!showSearch) viewModel.updateSearchQuery("")
                    }) {
                        Icon(if (showSearch) Icons.Default.Close else Icons.Default.Search, contentDescription = "搜索")
                    }
                    if (state.periodOptions.isNotEmpty()) {
                        Box {
                            IconButton(onClick = { showDateMenu = true }) {
                                Icon(Icons.Default.CalendarMonth, contentDescription = "历史${state.mode.label}")
                            }
                            DropdownMenu(expanded = showDateMenu, onDismissRequest = { showDateMenu = false }) {
                                DropdownMenuItem(text = { Text("最新一期") }, onClick = {
                                    showDateMenu = false
                                    viewModel.selectPeriod(null)
                                })
                                state.periodOptions.forEach { (id, label) ->
                                    DropdownMenuItem(
                                        text = {
                                            Text(label, fontWeight = if (id == state.selectedPeriod) FontWeight.Bold else FontWeight.Normal)
                                        },
                                        onClick = {
                                            showDateMenu = false
                                            viewModel.selectPeriod(id)
                                        }
                                    )
                                }
                            }
                        }
                    }
                    IconButton(onClick = { viewModel.refresh(loadIndex = true) }) {
                        Icon(Icons.Default.Refresh, contentDescription = "刷新")
                    }
                    IconButton(onClick = { showSettings = true }) {
                        Icon(Icons.Default.Settings, contentDescription = "设置")
                    }
                }
            )
        }
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .background(MaterialTheme.colorScheme.background)
        ) {
            if (state.isLoading) {
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }

            if (showSearch) {
                OutlinedTextField(
                    value = state.searchQuery,
                    onValueChange = viewModel::updateSearchQuery,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                    placeholder = { Text("搜索工具名、关键字、标签（如 MCP / Agent）...") },
                    singleLine = true,
                    shape = RoundedCornerShape(12.dp)
                )
            }

            LazyRow(
                contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                items(QuickFilter.entries) { filter ->
                    val count = when (filter) {
                        QuickFilter.ALL -> state.digest?.items?.size ?: 0
                        QuickFilter.AI_NATIVE -> state.digest?.items.orEmpty().count { it.aiNative || it.teamPick }
                        QuickFilter.FEATURED -> state.digest?.items.orEmpty().count { it.importance >= 4 }
                        QuickFilter.UNREAD -> state.unreadCount
                        QuickFilter.BOOKMARKS -> state.bookmarks.size
                    }
                    FilterChip(
                        selected = state.quickFilter == filter,
                        onClick = { viewModel.selectQuickFilter(filter) },
                        label = { Text("${filter.label} $count") }
                    )
                }
            }

            if (state.categories.isNotEmpty() && state.quickFilter != QuickFilter.BOOKMARKS) {
                LazyRow(
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    items(state.categories) { category ->
                        FilterChip(
                            selected = state.selectedCategory == category,
                            onClick = { viewModel.selectCategory(category) },
                            label = { Text(category, style = MaterialTheme.typography.labelMedium) }
                        )
                    }
                }
            }

            state.statusMessage?.let { msg ->
                Surface(
                    color = MaterialTheme.colorScheme.secondaryContainer,
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 4.dp),
                    shape = RoundedCornerShape(10.dp)
                ) {
                    Text(
                        text = msg,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp)
                    )
                }
            }

            val items = state.visibleItems
            val isDefaultView = state.quickFilter == QuickFilter.ALL && state.selectedCategory == null && state.searchQuery.isBlank()

            LazyColumn(
                state = listState,
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                if (isDefaultView && state.digest != null) {
                    item(key = "brief_${state.mode}") {
                        BriefCard(
                            digest = state.digest!!,
                            mode = state.mode,
                            unreadFeatured = state.unreadFeaturedCount,
                            onOpenItem = viewModel::openItemById,
                            onShowUnread = { viewModel.selectQuickFilter(QuickFilter.UNREAD) }
                        )
                    }
                }

                if (items.isEmpty()) {
                    item(key = "empty_state") {
                        Box(modifier = Modifier.fillMaxWidth().padding(vertical = 48.dp), contentAlignment = Alignment.Center) {
                            Text(
                                text = when (state.quickFilter) {
                                    QuickFilter.BOOKMARKS -> "还没有收藏，点卡片右上角书签即可收藏"
                                    QuickFilter.UNREAD -> "今天的都看完了 🎉"
                                    QuickFilter.AI_NATIVE -> "这一期没有识别到 AI 原生工具"
                                    else -> "当前筛选条件下暂无内容"
                                },
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                style = MaterialTheme.typography.bodyMedium
                            )
                        }
                    }
                } else if (isDefaultView) {
                    val span = when (state.mode) {
                        DigestMode.DAILY -> "今日"
                        DigestMode.WEEKLY -> "本周"
                        DigestMode.MONTHLY -> "本月"
                    }
                    val picks = items.filter { it.teamPick }
                    val rest = items.filterNot { it.teamPick }
                    tierSection("🧪 ${span}团队可试 · AI 原生工具", picks, state, viewModel)
                    tierSection("🔥 ${span}必看", rest.filter { it.importance >= 5 }, state, viewModel)
                    tierSection("★ 值得一看", rest.filter { it.importance == 4 }, state, viewModel)
                    tierSection("其他动态", rest.filter { it.importance <= 3 }, state, viewModel)
                } else {
                    itemCards(items, state, viewModel)
                }

                item { Spacer(modifier = Modifier.height(24.dp)) }
            }
        }
    }

    if (showSettings) {
        SettingsDialog(
            initialRepo = state.configuredRepo,
            initialUseCdn = state.useCdn,
            initialDarkMode = state.darkModeOverride,
            initialNotify = state.notifyEnabled,
            onDismiss = { showSettings = false },
            onSave = { repo, cdn, dark, notify ->
                viewModel.updateSettings(repo, cdn, dark, notify)
                showSettings = false
            }
        )
    }
}

private fun LazyListScope.tierSection(title: String, items: List<RadarItem>, state: RadarUiState, viewModel: RadarViewModel) {
    if (items.isEmpty()) return
    item(key = "header_$title") {
        Text(
            text = "$title · ${items.size}",
            modifier = Modifier.padding(top = 8.dp, bottom = 2.dp),
            style = MaterialTheme.typography.titleSmall,
            fontWeight = FontWeight.Bold,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
    itemCards(items, state, viewModel)
}

private fun LazyListScope.itemCards(items: List<RadarItem>, state: RadarUiState, viewModel: RadarViewModel) {
    items(items, key = { it.id }) { item ->
        RadarItemCard(
            item = item,
            isRead = state.readIds.contains(item.id),
            isBookmarked = state.bookmarkedIds.contains(item.id),
            onOpen = { viewModel.openItem(item) },
            onToggleBookmark = { viewModel.toggleBookmark(item) },
            onTagClick = { tag -> viewModel.updateSearchQuery(tag) }
        )
    }
}

@Composable
private fun BriefCard(
    digest: DailyDigest,
    mode: DigestMode,
    unreadFeatured: Int,
    onOpenItem: (String) -> Unit,
    onShowUnread: () -> Unit
) {
    val onColor = MaterialTheme.colorScheme.onPrimaryContainer
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = when (mode) {
                        DigestMode.DAILY -> "今日 AI 速览"
                        DigestMode.WEEKLY -> "本周回顾 · ${digest.rangeLabel}"
                        DigestMode.MONTHLY -> "本月回顾 · ${digest.rangeLabel}"
                    },
                    modifier = Modifier.weight(1f),
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                    color = onColor
                )
                if (mode != DigestMode.DAILY && digest.sourceItemCount > 0) {
                    Text(
                        text = "${digest.dayCount} 期 · ${digest.sourceItemCount} 条中精选 ${digest.items.size}",
                        style = MaterialTheme.typography.labelSmall,
                        color = onColor.copy(alpha = 0.7f)
                    )
                }
            }
            if (unreadFeatured > 0 && mode != DigestMode.DAILY) {
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = "你还有 $unreadFeatured 条精选没看 →",
                    modifier = Modifier
                        .clip(RoundedCornerShape(8.dp))
                        .clickable(onClick = onShowUnread)
                        .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.15f))
                        .padding(horizontal = 10.dp, vertical = 5.dp),
                    style = MaterialTheme.typography.labelMedium,
                    fontWeight = FontWeight.Bold,
                    color = MaterialTheme.colorScheme.primary
                )
            }
            Spacer(modifier = Modifier.height(8.dp))
            Text(
                text = digest.dailyBrief.ifBlank { "每日自动抓取并解读 GitHub、Hacker News、官方博客、论文与社区精华。" },
                style = MaterialTheme.typography.bodyMedium,
                lineHeight = 22.sp,
                color = MaterialTheme.colorScheme.onPrimaryContainer
            )
            if (digest.takeaways.isNotEmpty()) {
                Spacer(modifier = Modifier.height(10.dp))
                digest.takeaways.forEachIndexed { i, t ->
                    Text(
                        text = "${i + 1}. $t",
                        modifier = Modifier.padding(vertical = 2.dp),
                        style = MaterialTheme.typography.bodySmall,
                        lineHeight = 19.sp,
                        color = MaterialTheme.colorScheme.onPrimaryContainer
                    )
                }
            }
            if (digest.themes.isNotEmpty()) {
                val byId = digest.items.associateBy { it.id }
                Spacer(modifier = Modifier.height(12.dp))
                Text("主线趋势", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold, color = onColor)
                digest.themes.forEach { theme ->
                    Spacer(modifier = Modifier.height(8.dp))
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(10.dp))
                            .background(MaterialTheme.colorScheme.surface.copy(alpha = 0.55f))
                            .padding(10.dp)
                    ) {
                        Text(theme.title, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Bold, color = onColor)
                        if (theme.summary.isNotBlank()) {
                            Spacer(modifier = Modifier.height(3.dp))
                            Text(theme.summary, style = MaterialTheme.typography.bodySmall, lineHeight = 19.sp, color = onColor)
                        }
                        theme.itemIds.mapNotNull { byId[it] }.forEach { related ->
                            Text(
                                text = "· ${related.displayTitle}",
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable { onOpenItem(related.id) }
                                    .padding(top = 5.dp),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.primary,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        }
                    }
                }
            }
            if (digest.failedSources.isNotEmpty()) {
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = "今日抓取失败：${digest.failedSources.joinToString("、")}",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.6f)
                )
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun RadarItemCard(
    item: RadarItem,
    isRead: Boolean,
    isBookmarked: Boolean,
    onOpen: () -> Unit,
    onToggleBookmark: () -> Unit,
    onTagClick: (String) -> Unit
) {
    val dim = if (isRead) 0.55f else 1f
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onOpen),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        elevation = CardDefaults.cardElevation(defaultElevation = if (isRead) 0.dp else 1.dp)
    ) {
        Column(modifier = Modifier.padding(start = 14.dp, end = 4.dp, top = 12.dp, bottom = 12.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                FlowRow(
                    modifier = Modifier.weight(1f),
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Pill(item.sourceName.ifBlank { item.source }, sourceColor(item.source))
                    AiNativePill(item)
                    ImportancePill(item.importance)
                    val meta = listOf(item.digestDate.takeLast(5), item.metrics).filter { it.isNotBlank() }.joinToString(" · ")
                    if (meta.isNotBlank()) {
                        Text(
                            text = meta,
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }
                IconButton(onClick = onToggleBookmark, modifier = Modifier.size(32.dp)) {
                    Icon(
                        imageVector = if (isBookmarked) Icons.Default.Bookmark else Icons.Default.BookmarkBorder,
                        contentDescription = "收藏",
                        modifier = Modifier.size(18.dp),
                        tint = if (isBookmarked) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }

            Column(modifier = Modifier.padding(end = 10.dp)) {
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = item.displayTitle,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = if (isRead) FontWeight.Medium else FontWeight.Bold,
                    lineHeight = 22.sp,
                    color = MaterialTheme.colorScheme.onSurface.copy(alpha = dim)
                )
                if (item.headline.isNotBlank()) {
                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = item.headline,
                        style = MaterialTheme.typography.bodyMedium,
                        lineHeight = 21.sp,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                        color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = dim)
                    )
                }

                Spacer(modifier = Modifier.height(8.dp))
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    if (item.deepDive != null) {
                        Row(
                            modifier = Modifier
                                .clip(RoundedCornerShape(6.dp))
                                .background(MaterialTheme.colorScheme.primary.copy(alpha = 0.12f))
                                .padding(horizontal = 7.dp, vertical = 3.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Icon(
                                Icons.AutoMirrored.Filled.MenuBook,
                                contentDescription = null,
                                modifier = Modifier.size(12.dp),
                                tint = MaterialTheme.colorScheme.primary
                            )
                            Spacer(Modifier.width(3.dp))
                            Text("深度解读", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary)
                        }
                    }
                    item.tags.take(3).forEach { tag ->
                        Text(
                            text = "#$tag",
                            modifier = Modifier
                                .clip(RoundedCornerShape(6.dp))
                                .clickable { onTagClick(tag) }
                                .padding(horizontal = 4.dp, vertical = 3.dp),
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.secondary.copy(alpha = dim)
                        )
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun SettingsDialog(
    initialRepo: String,
    initialUseCdn: Boolean,
    initialDarkMode: Boolean?,
    initialNotify: Boolean,
    onDismiss: () -> Unit,
    onSave: (String, Boolean, Boolean?, Boolean) -> Unit
) {
    var repoText by remember { mutableStateOf(initialRepo) }
    var useCdn by remember { mutableStateOf(initialUseCdn) }
    var darkOverride by remember { mutableStateOf(initialDarkMode) }
    var notify by remember { mutableStateOf(initialNotify) }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("数据源与显示设置") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(
                    text = "填入你的 GitHub 仓库（如 yourname/ai-radar）或完整 JSON 目录 URL：",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                OutlinedTextField(
                    value = repoText,
                    onValueChange = { repoText = it },
                    placeholder = { Text("owner/ai-radar") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                SettingSwitch("优先使用 jsDelivr CDN", "国内网络访问更稳定，失败时自动回退 GitHub Raw", useCdn) { useCdn = it }
                SettingSwitch("每日新日报提醒", "新一期生成后推送一条通知，列出精选标题", notify) { notify = it }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(selected = darkOverride == null, onClick = { darkOverride = null }, label = { Text("跟随系统") })
                    FilterChip(selected = darkOverride == false, onClick = { darkOverride = false }, label = { Text("浅色") })
                    FilterChip(selected = darkOverride == true, onClick = { darkOverride = true }, label = { Text("深色") })
                }
            }
        },
        confirmButton = {
            TextButton(onClick = { onSave(repoText, useCdn, darkOverride, notify) }) { Text("保存并刷新") }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("取消") }
        }
    )
}

@Composable
private fun SettingSwitch(title: String, desc: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(modifier = Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyMedium)
            Text(desc, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Switch(checked = checked, onCheckedChange = onChange)
    }
}
