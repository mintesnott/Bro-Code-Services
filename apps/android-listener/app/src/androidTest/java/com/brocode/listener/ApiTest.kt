package com.brocode.listener

import androidx.test.ext.junit.runners.AndroidJUnit4
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.BufferedInputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.time.Instant
import java.util.concurrent.atomic.AtomicReference

@RunWith(AndroidJUnit4::class)
class ApiTest {

    private data class CapturedRequest(
        val headers: String,
        val body: String
    )

    private fun withServer(
        status: Int,
        test: (String, AtomicReference<CapturedRequest?>) -> Unit
    ) {
        val server = ServerSocket(
            0, 1, InetAddress.getByName("127.0.0.1")
        )
        val captured = AtomicReference<CapturedRequest?>(null)
        val serverError = AtomicReference<Throwable?>(null)

        val thread = Thread {
            try {
                server.accept().use { socket ->
                    socket.soTimeout = 5000
                    val input = BufferedInputStream(socket.getInputStream())
                    val headerBytes = ArrayList<Byte>()
                    var matched = 0
                    val delimiter = byteArrayOf(13, 10, 13, 10)

                    while (matched < delimiter.size) {
                        val value = input.read()
                        if (value == -1) error("Request ended before headers")
                        headerBytes.add(value.toByte())
                        matched = if (value.toByte() == delimiter[matched]) {
                            matched + 1
                        } else if (value.toByte() == delimiter[0]) {
                            1
                        } else {
                            0
                        }
                    }

                    val headers = headerBytes.toByteArray()
                        .toString(Charsets.UTF_8)

                    val contentLength = Regex(
                        "(?im)^Content-Length:\\s*(\\d+)"
                    ).find(headers)?.groupValues?.get(1)?.toInt() ?: 0

                    val bodyBytes = ByteArray(contentLength)
                    var offset = 0
                    while (offset < contentLength) {
                        val count = input.read(
                            bodyBytes, offset, contentLength - offset
                        )
                        if (count == -1) error("Incomplete request body")
                        offset += count
                    }

                    captured.set(
                        CapturedRequest(
                            headers = headers,
                            body = bodyBytes.toString(Charsets.UTF_8)
                        )
                    )

                    val reason = when (status) {
                        200 -> "OK"
                        401 -> "Unauthorized"
                        403 -> "Forbidden"
                        404 -> "Not Found"
                        409 -> "Conflict"
                        422 -> "Unprocessable Entity"
                        429 -> "Too Many Requests"
                        500 -> "Internal Server Error"
                        else -> "Test Response"
                    }

                    val response = "HTTP/1.1 $status $reason\r\n" +
                        "Content-Length: 0\r\n" +
                        "Connection: close\r\n\r\n"

                    socket.getOutputStream().apply {
                        write(response.toByteArray(Charsets.UTF_8))
                        flush()
                    }
                }
            } catch (error: Throwable) {
                serverError.set(error)
            } finally {
                server.close()
            }
        }

        thread.start()

        try {
            test("http://127.0.0.1:${server.localPort}", captured)
        } finally {
            server.close()
            thread.join(6000)
        }

        serverError.get()?.let {
            throw AssertionError("Local test server failed", it)
        }
    }

    private fun sampleItem() = SmsQueue.Item(
        id = 1L,
        sender = "CBE",
        body = "Payment received: 1250.00 ETB",
        receivedAtMs = 1_700_000_000_000L,
        attempts = 0
    )

    @Test
    fun http200ReturnsSent() {
        withServer(200) { url, _ ->
            assertSame(Outcome.Sent, Api.postSms(url, "test-key", sampleItem()))
        }
    }

    @Test
    fun http401ReturnsAuth() {
        withServer(401) { url, _ ->
            assertTrue(Api.postSms(url, "bad-key", sampleItem()) is Outcome.Auth)
        }
    }

    @Test
    fun rejectedMessagesReturnPermanent() {
        for (status in listOf(403, 409, 422)) {
            withServer(status) { url, _ ->
                assertTrue(
                    "HTTP $status should be permanent",
                    Api.postSms(url, "test-key", sampleItem()) is Outcome.Permanent
                )
            }
        }
    }

    @Test
    fun rateLimitAndServerErrorsReturnRetry() {
        for (status in listOf(429, 500)) {
            withServer(status) { url, _ ->
                assertTrue(
                    "HTTP $status should be retryable",
                    Api.postSms(url, "test-key", sampleItem()) is Outcome.Retry
                )
            }
        }
    }

    @Test
    fun unexpectedHttpStatusReturnsPermanent() {
        withServer(404) { url, _ ->
            assertTrue(
                Api.postSms(url, "test-key", sampleItem()) is Outcome.Permanent
            )
        }
    }

    @Test
    fun requestContainsDeviceKeyAndRawSmsPayload() {
        withServer(200) { url, captured ->
            val outcome = Api.postSms(url, "device-secret-test", sampleItem())

            assertSame(Outcome.Sent, outcome)

            val request = captured.get()
            assertNotNull("Server should capture the request", request)

            request!!
            assertTrue(
                request.headers.contains("X-Device-Key: device-secret-test", true)
            )
            assertTrue(
                request.headers.contains("Content-Type: application/json", true)
            )

            val expectedTime = Instant.ofEpochMilli(1_700_000_000_000L).toString()
            val json = org.json.JSONObject(request.body)

            assertEquals("CBE", json.getString("sender"))
            assertEquals("Payment received: 1250.00 ETB", json.getString("body"))
            assertEquals(expectedTime, json.getString("received_at"))
        }
    }

    @Test
    fun connectionFailureReturnsRetry() {
        val closedServer = ServerSocket(
            0, 1, InetAddress.getByName("127.0.0.1")
        )
        val unusedPort = closedServer.localPort
        closedServer.close()

        val outcome = Api.postSms(
            "http://127.0.0.1:$unusedPort",
            "test-key",
            sampleItem()
        )

        assertTrue(
            "Connection failure should be retryable",
            outcome is Outcome.Retry
        )
    }
}
