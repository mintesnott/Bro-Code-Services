package com.brocode.listener

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Telephony
import android.util.Log

class SmsReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return

        val parts = Telephony.Sms.Intents.getMessagesFromIntent(intent)
        if (parts.isNullOrEmpty()) {
            Log.w(Config.TAG, "SMS received, but no messages were extracted.")
            return
        }

        val sender = parts.first().originatingAddress ?: return

        // A long SMS arrives in several parts: join them all, in order.
        val body = parts.joinToString(separator = "") { it.messageBody ?: "" }
        val receivedAtMs = parts.first().timestampMillis

        // Keep the broadcast alive until the database operation is complete.
        val pending = goAsync()
        val appContext = context.applicationContext

        Thread {
            try {
                queueAllowedSms(appContext, sender, body, receivedAtMs)
            } catch (e: Exception) {
                Log.e(Config.TAG, "Could not queue SMS: ${e.javaClass.simpleName}")
            } finally {
                pending.finish()
            }
        }.start()
    }
}

/**
 * Filters and queues one parsed SMS.
 *
 * The scheduler callback is injectable so instrumentation tests can verify
 * scheduling behavior without starting real background network work.
 */
internal fun queueAllowedSms(
    context: Context,
    sender: String?,
    body: String,
    receivedAtMs: Long,
    scheduleSync: (Context) -> Unit = SyncScheduler::syncSoon
): Boolean {
    if (!Config.isAllowedSender(sender)) {
        Log.i(Config.TAG, "SMS from an unapproved sender ignored.")
        return false
    }

    val acceptedSender = sender ?: return false
    val queued = SmsQueue.get(context.applicationContext)
        .insert(acceptedSender, body, receivedAtMs)

    if (queued) {
        Log.i(Config.TAG, "Allowed SMS queued for sync.")
        scheduleSync(context.applicationContext)
    } else {
        Log.i(Config.TAG, "Duplicate SMS broadcast ignored.")
    }

    return queued
}
