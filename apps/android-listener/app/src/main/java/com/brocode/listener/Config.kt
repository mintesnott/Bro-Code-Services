package com.brocode.listener

import android.content.Context

/** Settings and the sender allowlist. No secrets live here: the device key is in SecretStore. */
object Config {
    const val TAG = "BroCodeSms"
    const val PREFS = "bc5g_settings"
    const val KEY_SERVER_URL = "server_url"
    const val KEY_LAST_ERROR = "last_error"
    const val KEY_LAST_SUCCESS_MS = "last_success_ms"

    // With `adb reverse tcp:8000 tcp:8000` the phone reaches the laptop backend at 127.0.0.1.
    // In production use your https:// address (and remove the cleartext exception in
    // res/xml/network_security_config.xml).
    const val DEFAULT_SERVER_URL = "http://127.0.0.1:8000"

    // Keep in sync with SMS_ALLOWED_SENDERS in the backend .env.
    // REMOVE the two test phone numbers when testing is finished.
    private val allowedSenderList = listOf(
        "CBE",
        "CBEBirr",
        "127",
        "+251948113237",
        "+251704586260",
    )

    // "+251948113237", "251948113237" and "0948113237" are the same Ethiopian number.
    fun normalizeAddress(address: String): String {
        val cleaned = address.replace(" ", "").replace("-", "").lowercase()
        return when {
            cleaned.startsWith("+251") -> "0" + cleaned.removePrefix("+251")
            cleaned.startsWith("251") && cleaned.length == 12 -> "0" + cleaned.removePrefix("251")
            else -> cleaned
        }
    }

    private val allowedSenders: Set<String> = allowedSenderList.map { normalizeAddress(it) }.toSet()

    fun isAllowedSender(address: String?): Boolean =
        address != null && normalizeAddress(address) in allowedSenders

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun serverUrl(context: Context): String =
        prefs(context).getString(KEY_SERVER_URL, DEFAULT_SERVER_URL) ?: DEFAULT_SERVER_URL

    fun setServerUrl(context: Context, url: String) {
        prefs(context).edit().putString(KEY_SERVER_URL, url).apply()
    }

    fun setLastError(context: Context, message: String?) {
        prefs(context).edit().putString(KEY_LAST_ERROR, message).apply()
    }

    fun lastError(context: Context): String? = prefs(context).getString(KEY_LAST_ERROR, null)

    fun markSyncSuccess(context: Context) {
        prefs(context).edit()
            .putLong(KEY_LAST_SUCCESS_MS, System.currentTimeMillis())
            .remove(KEY_LAST_ERROR)
            .apply()
    }

    fun lastSuccessMs(context: Context): Long = prefs(context).getLong(KEY_LAST_SUCCESS_MS, 0L)
}
