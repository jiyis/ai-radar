package com.airadar.app.ui

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.airadar.app.data.RadarRepository
import com.airadar.app.model.DailyDigest
import com.airadar.app.model.RadarItem
import com.airadar.app.model.SourceFilter
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class RadarUiState(
    val digest: DailyDigest? = null,
    val availableDates: List<String> = emptyList(),
    val selectedDate: String? = null,
    val selectedFilter: SourceFilter = SourceFilter.ALL,
    val searchQuery: String = "",
    val bookmarks: List<RadarItem> = emptyList(),
    val isLoading: Boolean = false,
    val statusMessage: String? = null,
    val configuredRepo: String = "",
    val useCdn: Boolean = true,
    val darkModeOverride: Boolean? = null
) {
    val bookmarkedIds: Set<String>
        get() = bookmarks.map { it.id }.toSet()

    val visibleItems: List<RadarItem>
        get() {
            val baseList = if (selectedFilter == SourceFilter.BOOKMARKS) {
                bookmarks
            } else {
                val all = digest?.items.orEmpty()
                if (selectedFilter == SourceFilter.ALL) all
                else all.filter { it.source == selectedFilter.key }
            }
            val q = searchQuery.trim().lowercase()
            if (q.isEmpty()) return baseList
            return baseList.filter { item ->
                item.titleZh.lowercase().contains(q) ||
                    item.originalTitle.lowercase().contains(q) ||
                    item.summaryZh.lowercase().contains(q) ||
                    item.useCaseZh.lowercase().contains(q) ||
                    item.insightZh.lowercase().contains(q) ||
                    item.tags.any { it.lowercase().contains(q) }
            }
        }
}

class RadarViewModel(application: Application) : AndroidViewModel(application) {

    private val repository = RadarRepository(application)

    private val _uiState = MutableStateFlow(
        RadarUiState(
            digest = repository.loadCachedDigest() ?: repository.getBuiltinSampleDigest(),
            bookmarks = repository.getBookmarks(),
            configuredRepo = repository.getConfiguredRepo(),
            useCdn = repository.getUseCdn(),
            darkModeOverride = repository.getDarkModeOverride()
        )
    )
    val uiState: StateFlow<RadarUiState> = _uiState.asStateFlow()

    init {
        if (repository.getConfiguredRepo().isNotBlank()) {
            refresh(loadIndex = true)
        }
    }

    fun refresh(loadIndex: Boolean = true) {
        val repo = repository.getConfiguredRepo()
        if (repo.isBlank()) {
            _uiState.update {
                it.copy(
                    isLoading = false,
                    digest = repository.getBuiltinSampleDigest(),
                    statusMessage = "当前为内置示例数据，请在右上角设置中填入你的 GitHub 仓库名"
                )
            }
            return
        }

        viewModelScope.launch {
            _uiState.update { it.copy(isLoading = true, statusMessage = null) }

            if (loadIndex) {
                repository.fetchIndex().onSuccess { idx ->
                    _uiState.update { it.copy(availableDates = idx.dates) }
                }
            }

            val targetDate = _uiState.value.selectedDate
            val result = if (targetDate.isNullOrBlank()) {
                repository.fetchLatestDigest()
            } else {
                repository.fetchDigestByDate(targetDate)
            }

            result.onSuccess { freshDigest ->
                _uiState.update {
                    it.copy(
                        digest = freshDigest,
                        isLoading = false,
                        statusMessage = null
                    )
                }
            }.onFailure { err ->
                _uiState.update {
                    it.copy(
                        isLoading = false,
                        statusMessage = "同步失败（已保留本地缓存）：${err.message ?: "请检查网络或仓库名"}"
                    )
                }
            }
        }
    }

    fun selectDate(date: String?) {
        _uiState.update { it.copy(selectedDate = date) }
        refresh(loadIndex = false)
    }

    fun selectFilter(filter: SourceFilter) {
        _uiState.update { it.copy(selectedFilter = filter) }
    }

    fun updateSearchQuery(query: String) {
        _uiState.update { it.copy(searchQuery = query) }
    }

    fun toggleBookmark(item: RadarItem) {
        val updated = repository.toggleBookmark(item)
        _uiState.update { it.copy(bookmarks = updated) }
    }

    fun updateSettings(repoOrUrl: String, useCdn: Boolean, darkModeOverride: Boolean?) {
        repository.saveConfiguredRepo(repoOrUrl)
        repository.saveUseCdn(useCdn)
        repository.saveDarkModeOverride(darkModeOverride)
        _uiState.update {
            it.copy(
                configuredRepo = repoOrUrl.trim(),
                useCdn = useCdn,
                darkModeOverride = darkModeOverride,
                selectedDate = null
            )
        }
        refresh(loadIndex = true)
    }
}
