package com.airadar.app.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.airadar.app.data.RadarRepository
import com.airadar.app.model.DailyDigest
import com.airadar.app.model.DigestMode
import com.airadar.app.model.PeriodRef
import com.airadar.app.model.QuickFilter
import com.airadar.app.model.RadarItem
import com.airadar.app.notify.DigestWorker
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class RadarUiState(
    val mode: DigestMode = DigestMode.DAILY,
    val digests: Map<DigestMode, DailyDigest> = emptyMap(),
    val availableDates: List<String> = emptyList(),
    val availableWeeks: List<PeriodRef> = emptyList(),
    val availableMonths: List<PeriodRef> = emptyList(),
    /** 每种模式下选中的周期（日期 / 周 id / 月 id），null 表示最新一期 */
    val selected: Map<DigestMode, String> = emptyMap(),
    val quickFilter: QuickFilter = QuickFilter.ALL,
    val selectedCategory: String? = null,
    val searchQuery: String = "",
    val bookmarks: List<RadarItem> = emptyList(),
    val readIds: Set<String> = emptySet(),
    val openedItem: RadarItem? = null,
    val isLoading: Boolean = false,
    val statusMessage: String? = null,
    val configuredRepo: String = "",
    val useCdn: Boolean = true,
    val darkModeOverride: Boolean? = null,
    val notifyEnabled: Boolean = true
) {
    val digest: DailyDigest?
        get() = digests[mode]

    val selectedPeriod: String?
        get() = selected[mode]

    /** 历史菜单里的选项：(id, 显示文本) */
    val periodOptions: List<Pair<String, String>>
        get() = when (mode) {
            DigestMode.DAILY -> availableDates.map { it to it }
            DigestMode.WEEKLY -> availableWeeks.map { it.id to "${it.label}（${it.id.substringAfter("-")}）" }
            DigestMode.MONTHLY -> availableMonths.map { it.id to it.label }
        }

    val bookmarkedIds: Set<String>
        get() = bookmarks.map { it.id }.toSet()

    val categories: List<String>
        get() = digest?.items.orEmpty().map { it.category }.filter { it.isNotBlank() }.distinct()

    val unreadCount: Int
        get() = digest?.items.orEmpty().count { it.id !in readIds }

    val unreadFeaturedCount: Int
        get() = digest?.items.orEmpty().count { it.importance >= 4 && it.id !in readIds }

    val visibleItems: List<RadarItem>
        get() {
            val all = digest?.items.orEmpty()
            val base = when (quickFilter) {
                QuickFilter.ALL -> all
                QuickFilter.AI_NATIVE -> all.filter { it.aiNative || it.teamPick }
                    .sortedWith(compareByDescending<RadarItem> { it.teamPick }.thenByDescending { it.teamFit })
                QuickFilter.FEATURED -> all.filter { it.importance >= 4 }
                QuickFilter.UNREAD -> all.filter { it.id !in readIds }
                QuickFilter.BOOKMARKS -> bookmarks
            }
            val byCategory = selectedCategory?.let { c -> base.filter { it.category == c } } ?: base
            val q = searchQuery.trim().lowercase()
            if (q.isEmpty()) return byCategory
            return byCategory.filter { item ->
                listOf(item.titleZh, item.originalTitle, item.oneLiner, item.summaryZh, item.useCaseZh, item.insightZh, item.category)
                    .any { it.lowercase().contains(q) } ||
                    item.tags.any { it.lowercase().contains(q) }
            }
        }
}

class RadarViewModel(application: Application) : AndroidViewModel(application) {

    private val repository = RadarRepository(application)

    private val _uiState = MutableStateFlow(
        RadarUiState(
            digests = mapOf(DigestMode.DAILY to (repository.loadCachedDigest() ?: repository.getBuiltinSampleDigest())),
            bookmarks = repository.getBookmarks(),
            readIds = repository.getReadIds(),
            configuredRepo = repository.getConfiguredRepo(),
            useCdn = repository.getUseCdn(),
            darkModeOverride = repository.getDarkModeOverride(),
            notifyEnabled = repository.getNotifyEnabled()
        )
    )
    val uiState: StateFlow<RadarUiState> = _uiState.asStateFlow()

    init {
        if (repository.getConfiguredRepo().isNotBlank()) {
            refresh(loadIndex = true)
        }
    }

    fun refresh(loadIndex: Boolean = true) {
        if (repository.getConfiguredRepo().isBlank()) {
            _uiState.update {
                it.copy(
                    isLoading = false,
                    mode = DigestMode.DAILY,
                    digests = mapOf(DigestMode.DAILY to repository.getBuiltinSampleDigest()),
                    statusMessage = "当前为内置示例数据，请在右上角设置中填入你的 GitHub 仓库名"
                )
            }
            return
        }

        viewModelScope.launch {
            _uiState.update { it.copy(isLoading = true, statusMessage = null) }
            val mode = _uiState.value.mode

            val needIndex = loadIndex || (mode == DigestMode.WEEKLY && _uiState.value.availableWeeks.isEmpty()) ||
                (mode == DigestMode.MONTHLY && _uiState.value.availableMonths.isEmpty())
            if (needIndex) {
                repository.fetchIndex().onSuccess { idx ->
                    _uiState.update { it.copy(availableDates = idx.dates, availableWeeks = idx.weeks, availableMonths = idx.months) }
                }
            }

            val state = _uiState.value
            val target = state.selected[mode]
            val result = when (mode) {
                DigestMode.DAILY ->
                    if (target.isNullOrBlank()) repository.fetchLatestDigest() else repository.fetchDigestByDate(target)
                DigestMode.WEEKLY, DigestMode.MONTHLY -> {
                    val list = if (mode == DigestMode.WEEKLY) state.availableWeeks else state.availableMonths
                    val id = target ?: list.firstOrNull()?.id
                    if (id == null) {
                        Result.failure(IllegalStateException("还没有${mode.label}，下一次日报生成后会自动出现"))
                    } else {
                        repository.fetchPeriodDigest(mode, id)
                    }
                }
            }

            result.onSuccess { fresh ->
                _uiState.update {
                    val keepCategory = it.selectedCategory?.takeIf { c -> fresh.items.any { item -> item.category == c } }
                    it.copy(digests = it.digests + (mode to fresh), selectedCategory = keepCategory, isLoading = false)
                }
            }.onFailure { err ->
                _uiState.update {
                    it.copy(isLoading = false, statusMessage = err.message ?: "同步失败，请检查网络或仓库名")
                }
            }
        }
    }

    fun selectMode(mode: DigestMode) {
        if (_uiState.value.mode == mode) return
        _uiState.update { it.copy(mode = mode, selectedCategory = null, statusMessage = null) }
        if (_uiState.value.digests[mode] == null) refresh(loadIndex = false)
    }

    fun selectPeriod(id: String?) {
        _uiState.update {
            val mode = it.mode
            it.copy(selected = if (id == null) it.selected - mode else it.selected + (mode to id))
        }
        refresh(loadIndex = false)
    }

    fun selectQuickFilter(filter: QuickFilter) {
        _uiState.update { it.copy(quickFilter = filter) }
    }

    fun selectCategory(category: String?) {
        _uiState.update { it.copy(selectedCategory = if (it.selectedCategory == category) null else category) }
    }

    fun updateSearchQuery(query: String) {
        _uiState.update { it.copy(searchQuery = query) }
    }

    fun openItem(item: RadarItem) {
        val read = repository.markRead(item.id)
        _uiState.update { it.copy(openedItem = item, readIds = read) }
    }

    fun openItemById(id: String) {
        _uiState.value.digest?.items?.firstOrNull { it.id == id }?.let(::openItem)
    }

    fun closeItem() {
        _uiState.update { it.copy(openedItem = null) }
    }

    fun toggleBookmark(item: RadarItem) {
        val updated = repository.toggleBookmark(item)
        _uiState.update { it.copy(bookmarks = updated) }
    }

    fun updateSettings(repoOrUrl: String, useCdn: Boolean, darkModeOverride: Boolean?, notifyEnabled: Boolean) {
        repository.saveConfiguredRepo(repoOrUrl)
        repository.saveUseCdn(useCdn)
        repository.saveDarkModeOverride(darkModeOverride)
        repository.saveNotifyEnabled(notifyEnabled)
        DigestWorker.schedule(getApplication(), notifyEnabled)
        _uiState.update {
            it.copy(
                configuredRepo = repoOrUrl.trim(),
                useCdn = useCdn,
                darkModeOverride = darkModeOverride,
                notifyEnabled = notifyEnabled,
                selected = emptyMap(),
                digests = it.digests.filterKeys { k -> k == DigestMode.DAILY }
            )
        }
        refresh(loadIndex = true)
    }
}
