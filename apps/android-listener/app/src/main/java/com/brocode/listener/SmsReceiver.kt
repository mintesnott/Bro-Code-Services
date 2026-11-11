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

        if (!Config.isAllowedSender(sender)) {
            Log.i(Config.TAG, "TEST RESULT: SMS received from an unapproved sender. Ignored.")
            return
        }

        // A long SMS arrives in several parts: join them all, in order. (The text is never logged.)
        val body = parts.joinToString(separator = "") { it.messageBody ?: "" }
        val receivedAtMs = parts.first().timestampMillis

        // Do the database work off the main thread, but keep the broadcast alive until it is done.
        val pending = goAsync()
        val appContext = context.applicationContext
        Thread {
            try {
                val queued = SmsQueue.get(appContext).insert(sender, body, receivedAtMs)
                if (queued) {
                    Log.i(Config.TAG, "TEST RESULT: SMS received from an allowed sender. Queued for sync.")
                    SyncScheduler.syncSoon(appContext)
                } else {
                    Log.i(Config.TAG, "Duplicate SMS broadcast ignored.")
                }
            } catch (e: Exception) {
                Log.e(Config.TAG, "Could not queue SMS: ${e.javaClass.simpleName}")
            } finally {
                pending.finish()
            }
        }.start()
    }
}
