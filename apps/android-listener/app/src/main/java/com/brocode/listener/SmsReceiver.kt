package com.brocode.listener

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Telephony
import android.util.Log

class SmsReceiver : BroadcastReceiver() {

    companion object {
        private const val TAG = "BroCodeSms"

        // Keep in sync with SMS_ALLOWED_SENDERS in the backend .env
        private fun normalize(address: String): String =
            address.replace(" ", "").replace("-", "").lowercase()

        private val allowedSenders: Set<String> =
            listOf("CBE", "CBEBirr", "127", "+251948113237",
            "+251704586260").map { normalize(it) }.toSet()
    }

    override fun onReceive(context: Context, intent: Intent) {

        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) {
            return
        }

        val messages = Telephony.Sms.Intents.getMessagesFromIntent(intent)

        if (messages.isEmpty()) {
            Log.w(TAG, "SMS received, but no messages were extracted.")
            return
        }

        val sender = messages.firstOrNull()?.originatingAddress
            ?: return

        val isAllowed = normalize(sender) in allowedSenders

        if (isAllowed) {
            Log.i(TAG, "TEST RESULT: SMS received from an allowed sender.")
        } else {
            Log.i(TAG, "TEST RESULT: SMS received from an unapproved sender. Ignored.")
        }
    }
}