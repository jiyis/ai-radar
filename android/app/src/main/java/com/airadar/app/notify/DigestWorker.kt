package com.airadar.app.notify

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.airadar.app.MainActivity
import com.airadar.app.R
import com.airadar.app.data.RadarRepository
import com.airadar.app.model.DigestMode
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.temporal.IsoFields
import java.util.concurrent.TimeUnit

/**
 * 每隔几小时检查一次是否有新日报；发现新日期时推送一条通知（每期只推一次）。
 * 日报在北京时间 07:30 左右生成，3 小时的周期能保证上午就收到。
 */
class DigestWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result {
        val repository = RadarRepository(applicationContext)
        if (!repository.getNotifyEnabled() || repository.getConfiguredRepo().isBlank()) return Result.success()

        val digest = repository.fetchLatestDigest().getOrElse { return Result.retry() }
        if (digest.items.isNotEmpty() && digest.date != repository.getLastNotifiedDate()) {
            val featured = digest.items.filter { it.importance >= 4 }
            val picks = digest.items.filter { it.teamPick }
            val lines = (picks + featured.filterNot { it.teamPick }).ifEmpty { digest.items.take(3) }.take(5).map { item ->
                val badge = when {
                    item.teamPick -> "🧪 "
                    item.importance >= 5 -> "🔥 "
                    else -> ""
                }
                "$badge${item.displayTitle}"
            }
            showNotification(
                id = NOTIFICATION_ID,
                title = "AI 前沿雷达 · ${digest.date}",
                summary = buildString {
                    append("今日 ${digest.items.size} 条，精选 ${featured.size} 条")
                    if (picks.isNotEmpty()) append("，团队可试 ${picks.size} 个")
                },
                lines = lines,
                brief = digest.dailyBrief
            )
            repository.saveLastNotifiedDate(digest.date)
        }

        notifyPeriodRecap(repository)
        return Result.success()
    }

    /** 新的一周 / 一个月开始后，如果上个周期还有精选没看，提醒一次 */
    private suspend fun notifyPeriodRecap(repository: RadarRepository) {
        val index = repository.fetchIndex().getOrNull() ?: return
        val today = LocalDate.now(ZoneId.of("Asia/Shanghai"))
        val lastWeek = today.minusWeeks(1)
        val prevWeekId = "%d-W%02d".format(lastWeek.get(IsoFields.WEEK_BASED_YEAR), lastWeek.get(IsoFields.WEEK_OF_WEEK_BASED_YEAR))
        val prevMonthId = today.minusMonths(1).format(DateTimeFormatter.ofPattern("yyyy-MM"))
        val readIds = repository.getReadIds()

        listOf(
            Triple(DigestMode.WEEKLY, prevWeekId, index.weeks.firstOrNull { it.id == prevWeekId }),
            Triple(DigestMode.MONTHLY, prevMonthId, index.months.firstOrNull { it.id == prevMonthId })
        ).forEach { (mode, periodId, ref) ->
            if (ref == null || repository.getLastPeriodNotified(mode) == periodId) return@forEach
            val period = repository.fetchPeriodDigest(mode, periodId).getOrNull() ?: return@forEach
            val unread = period.items.filter { it.importance >= 4 && it.id !in readIds }
            if (unread.isNotEmpty()) {
                val span = if (mode == DigestMode.WEEKLY) "上周" else "上月"
                showNotification(
                    id = if (mode == DigestMode.WEEKLY) WEEKLY_NOTIFICATION_ID else MONTHLY_NOTIFICATION_ID,
                    title = "${span}回顾 · ${ref.label}",
                    summary = "还有 ${unread.size} 条精选没看",
                    lines = period.themes.map { "▸ ${it.title}" }.ifEmpty { unread.take(4).map { it.displayTitle } },
                    brief = period.dailyBrief
                )
            }
            repository.saveLastPeriodNotified(mode, periodId)
        }
    }

    private fun showNotification(id: Int, title: String, summary: String, lines: List<String>, brief: String) {
        val ctx = applicationContext
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(ctx, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            return
        }
        val manager = ctx.getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL_ID, "每日 AI 日报", NotificationManager.IMPORTANCE_DEFAULT).apply {
                description = "每天新日报生成后提醒一次"
            }
        )
        val intent = Intent(ctx, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pending = PendingIntent.getActivity(ctx, 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val style = NotificationCompat.InboxStyle().setSummaryText(summary)
        lines.forEach { style.addLine(it) }

        val notification = NotificationCompat.Builder(ctx, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_radar)
            .setContentTitle(title)
            .setContentText(lines.firstOrNull() ?: brief)
            .setStyle(style)
            .setContentIntent(pending)
            .setAutoCancel(true)
            .build()
        NotificationManagerCompat.from(ctx).notify(id, notification)
    }

    companion object {
        private const val CHANNEL_ID = "daily_digest"
        private const val NOTIFICATION_ID = 1001
        private const val WEEKLY_NOTIFICATION_ID = 1002
        private const val MONTHLY_NOTIFICATION_ID = 1003
        private const val WORK_NAME = "daily_digest_check"

        fun schedule(context: Context, enabled: Boolean) {
            val wm = WorkManager.getInstance(context)
            if (!enabled) {
                wm.cancelUniqueWork(WORK_NAME)
                return
            }
            val request = PeriodicWorkRequestBuilder<DigestWorker>(3, TimeUnit.HOURS)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .build()
            wm.enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, request)
        }
    }
}
