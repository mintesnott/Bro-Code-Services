package com.brocode.listener

import android.content.Context
import android.util.Log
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

class SyncWorker(context: Context, params: WorkerParameters) :
    CoroutineWorker(context, params) {

    companion object {
        private const val TAG = "BroCodeSms"
    }

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        Log.i(TAG, "SYNC WORKER STARTED. Attempt=${runAttemptCount + 1}")

        val baseUrl = Config.serverUrl(applicationContext).trim().trimEnd('/')
        val key = SecretStore.load(applicationContext)

        Log.i(TAG, "Server URL configured: ${baseUrl.isNotEmpty()}")
        Log.i(TAG, "Device key available: ${!key.isNullOrEmpty()}")

        if (baseUrl.isEmpty() || key.isNullOrEmpty()) {
            val error = "Server address or device key is not set"
            Log.e(TAG, error)
            Config.setLastError(applicationContext, error)
            return@withContext Result.failure()
        }

        val queue = SmsQueue.get(applicationContext)
        queue.purgeOld()

        val initialCounts = queue.counts()
        Log.i(TAG, "Queue before sync: pending=${initialCounts.pending}, sent=${initialCounts.sent}, failed=${initialCounts.failed}")

        while (true) {
            val batch = queue.pending(20)
            if (batch.isEmpty()) {
                Log.i(TAG, "No pending SMS messages. Sync finished.")
                break
            }

            for (item in batch) {
                Log.i(TAG, "Uploading queued SMS. Queue item ID=${item.id}")

                when (val outcome = Api.postSms(baseUrl, key, item)) {
                    Outcome.Sent -> {
                        queue.markSent(item.id)
                        Log.i(TAG, "UPLOAD SUCCESS. Queue item ID=${item.id}")
                    }

                    is Outcome.Permanent -> {
                        queue.markFailed(item.id, outcome.message)
                        Log.e(TAG, "PERMANENT UPLOAD FAILURE. ID=${item.id}: ${outcome.message}")
                    }

                    is Outcome.Retry -> {
                        queue.recordAttempt(item.id, outcome.message)
                        Config.setLastError(applicationContext, outcome.message)
                        Log.e(TAG, "RETRYABLE UPLOAD FAILURE. ID=${item.id}: ${outcome.message}")
                        return@withContext Result.retry()
                    }

                    is Outcome.Auth -> {
                        Config.setLastError(applicationContext, outcome.message)
                        Log.e(TAG, "AUTHENTICATION FAILURE: ${outcome.message}")
                        return@withContext Result.failure()
                    }
                }
            }
        }

        Config.markSyncSuccess(applicationContext)

        val finalCounts = queue.counts()
        Log.i(TAG, "SYNC WORKER FINISHED. pending=${finalCounts.pending}, sent=${finalCounts.sent}, failed=${finalCounts.failed}")

        Result.success()
    }
}

object SyncScheduler {
    private const val TAG = "BroCodeSms"

    // New name avoids inheriting the old, enormous APPEND chain.
    private const val UNIQUE_NAME = "sms-sync-v2"

    // Name used by the previous implementation.
    private const val OLD_UNIQUE_NAME = "sms-sync"

    private const val PERIODIC_NAME = "sms-sync-periodic"

    private val needsNetwork: Constraints =
        Constraints.Builder()
            .setRequiredNetworkType(NetworkType.CONNECTED)
            .build()

    fun syncSoon(context: Context) {
        val workManager = WorkManager.getInstance(context.applicationContext)

        Log.i(TAG, "Requesting immediate SMS synchronization")

        // Cancel the old chain. This does not cancel the new v2 work.
        workManager.cancelUniqueWork(OLD_UNIQUE_NAME)

        val request = OneTimeWorkRequestBuilder<SyncWorker>()
            .setConstraints(needsNetwork)
            .setBackoffCriteria(
                BackoffPolicy.LINEAR,
                20,
                TimeUnit.SECONDS
            )
            .build()

        // KEEP prevents every new SMS from creating another queued worker.
        workManager.enqueueUniqueWork(
            UNIQUE_NAME,
            ExistingWorkPolicy.KEEP,
            request
        )
    }

    fun ensurePeriodic(context: Context) {
        val request = PeriodicWorkRequestBuilder<SyncWorker>(
            15,
            TimeUnit.MINUTES
        )
            .setConstraints(needsNetwork)
            .build()

        WorkManager.getInstance(context.applicationContext)
            .enqueueUniquePeriodicWork(
                PERIODIC_NAME,
                ExistingPeriodicWorkPolicy.KEEP,
                request
            )
    }
}