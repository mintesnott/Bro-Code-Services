package com.brocode.listener

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.util.concurrent.TimeUnit

/** Sends queued SMS to the backend. WorkManager retries it (20s, 40s, 60s...) and survives restarts. */
class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        val baseUrl = Config.serverUrl(applicationContext).trim().trimEnd('/')
        val key = SecretStore.load(applicationContext)
        if (baseUrl.isEmpty() || key.isNullOrEmpty()) {
            Config.setLastError(applicationContext, "Server address or device key is not set")
            return@withContext Result.failure()
        }

        val queue = SmsQueue.get(applicationContext)
        queue.purgeOld()

        while (true) {
            val batch = queue.pending(20)
            if (batch.isEmpty()) break

            for (item in batch) {
                when (val outcome = Api.postSms(baseUrl, key, item)) {
                    Outcome.Sent -> queue.markSent(item.id)
                    is Outcome.Permanent -> queue.markFailed(item.id, outcome.message)
                    is Outcome.Retry -> {
                        queue.recordAttempt(item.id, outcome.message)
                        Config.setLastError(applicationContext, outcome.message)
                        return@withContext Result.retry()
                    }
                    is Outcome.Auth -> {
                        Config.setLastError(applicationContext, outcome.message)
                        return@withContext Result.failure()
                    }
                }
            }
        }

        Config.markSyncSuccess(applicationContext)
        Result.success()
    }
}

object SyncScheduler {
    private const val UNIQUE_NAME = "sms-sync"
    private const val PERIODIC_NAME = "sms-sync-periodic"

    private val needsNetwork: Constraints =
        Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

    /** Called right after a new SMS is queued, and by the "Sync now" button. */
    fun syncSoon(context: Context) {
        val request = OneTimeWorkRequestBuilder<SyncWorker>()
            .setConstraints(needsNetwork)
            .setBackoffCriteria(BackoffPolicy.LINEAR, 20, TimeUnit.SECONDS)
            .build()
        WorkManager.getInstance(context.applicationContext)
            .enqueueUniqueWork(UNIQUE_NAME, ExistingWorkPolicy.APPEND_OR_REPLACE, request)
    }

    /** Safety net: flushes anything left over every 15 minutes, even if no new SMS arrives. */
    fun ensurePeriodic(context: Context) {
        val request = PeriodicWorkRequestBuilder<SyncWorker>(15, TimeUnit.MINUTES)
            .setConstraints(needsNetwork)
            .build()
        WorkManager.getInstance(context.applicationContext)
            .enqueueUniquePeriodicWork(PERIODIC_NAME, ExistingPeriodicWorkPolicy.KEEP, request)
    }
}
