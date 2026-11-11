package com.brocode.listener

import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.time.Instant

/** What happened when we tried to deliver one message. */
sealed class Outcome {
    object Sent : Outcome()
    class Permanent(val message: String) : Outcome()  // do not retry this message
    class Retry(val message: String) : Outcome()      // network/server trouble: try again later
    class Auth(val message: String) : Outcome()       // device key rejected: nothing will work until fixed
}

object Api {

    private fun open(url: String, key: String): HttpURLConnection =
        (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 15_000
            readTimeout = 20_000
            setRequestProperty("X-Device-Key", key)
        }

    /**
     * Sends the raw SMS. The phone does NOT interpret it: the backend parses it and decides what
     * it is. The time is sent in UTC so the phone's time zone setting cannot skew matching.
     */
    fun postSms(baseUrl: String, key: String, item: SmsQueue.Item): Outcome {
        val payload = JSONObject()
            .put("sender", item.sender)
            .put("body", item.body)
            .put("received_at", Instant.ofEpochMilli(item.receivedAtMs).toString())

        var connection: HttpURLConnection? = null
        return try {
            connection = open("$baseUrl/api/v1/device/sms", key).apply {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
            connection.outputStream.use { it.write(payload.toString().toByteArray(Charsets.UTF_8)) }

            val code = connection.responseCode
            when {
                code in 200..299 -> Outcome.Sent
                code == 401 -> Outcome.Auth("The server rejected the device key (HTTP 401)")
                code == 403 -> Outcome.Permanent("The server does not accept this sender (HTTP 403)")
                code == 409 || code == 422 -> Outcome.Permanent("The server refused the message (HTTP $code)")
                code == 429 || code >= 500 -> Outcome.Retry("Server problem (HTTP $code)")
                else -> Outcome.Permanent("Unexpected server answer (HTTP $code)")
            }
        } catch (e: IOException) {
            Outcome.Retry("Cannot reach the server (${e.javaClass.simpleName})")
        } finally {
            connection?.disconnect()
        }
    }

    /** Connection test used by the "Test connection" button. Returns a human-readable result. */
    fun heartbeat(baseUrl: String, key: String): String {
        var connection: HttpURLConnection? = null
        return try {
            connection = open("$baseUrl/api/v1/device/heartbeat", key).apply { doOutput = true }
            connection.outputStream.use { }
            when (val code = connection.responseCode) {
                200, 204 -> "Connection OK: the server accepted this device key."
                401 -> "The server is reachable, but the device key was rejected (401)."
                else -> "The server answered HTTP $code."
            }
        } catch (e: IOException) {
            "Cannot reach the server: ${e.javaClass.simpleName}. Check the address (and adb reverse)."
        } finally {
            connection?.disconnect()
        }
    }
}
