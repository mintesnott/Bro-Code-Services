package com.brocode.listener

import android.content.Context
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.work.ListenableWorker
import androidx.work.testing.TestListenableWorkerBuilder
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.io.BufferedInputStream
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference

@RunWith(AndroidJUnit4::class)
class SyncWorkerTest {

    private lateinit var context: Context
    private lateinit var queue: SmsQueue

    @Before
    fun setUp() {
        context = InstrumentationRegistry.getInstrumentation().targetContext
        queue = SmsQueue.get(context)

        queue.writableDatabase.delete("pending_sms", null, null)

        context.getSharedPreferences(Config.PREFS, Context.MODE_PRIVATE)
            .edit().clear().apply()

        context.getSharedPreferences("bc5g_secret", Context.MODE_PRIVATE)
            .edit().clear().apply()

        SecretStore.save(context, "worker-test-device-key")
    }

    @After
    fun tearDown() {
        queue.writableDatabase.delete("pending_sms", null, null)

        context.getSharedPreferences(Config.PREFS, Context.MODE_PRIVATE)
            .edit().clear().apply()

        context.getSharedPreferences("bc5g_secret", Context.MODE_PRIVATE)
            .edit().clear().apply()
    }

    private fun addSms(body: String = "Payment received: 1250 ETB") {
        assertTrue(queue.insert("CBE", body, System.currentTimeMillis()))
    }

    private fun runWorker(): ListenableWorker.Result {
        val worker = TestListenableWorkerBuilder<SyncWorker>(context).build()
        return worker.startWork().get(20, TimeUnit.SECONDS)
    }

    private fun withServer(
        statuses: List<Int>,
        test: (String) -> Unit
    ) {
        val server = ServerSocket(0, statuses.size, InetAddress.getByName("127.0.0.1"))
        val serverError = AtomicReference<Throwable?>(null)

        val thread = Thread {
            try {
                for (status in statuses) {
                    server.accept().use { socket ->
                        socket.soTimeout = 7000
                        val input = BufferedInputStream(socket.getInputStream())
                        val headerBytes = ArrayList<Byte>()
                        val delimiter = byteArrayOf(13, 10, 13, 10)
                        var matched = 0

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

                        val headers = headerBytes.toByteArray().toString(Charsets.UTF_8)
                        val contentLength = Regex(
                            "(?im)^Content-Length:\\s*(\\d+)"
                        ).find(headers)?.groupValues?.get(1)?.toInt() ?: 0

                        var remaining = contentLength
                        while (remaining > 0) {
                            val count = input.read()
                            if (count == -1) error("Incomplete request body")
                            remaining--
                        }

                        val reason = when (status) {
                            200 -> "OK"
                            401 -> "Unauthorized"
                            403 -> "Forbidden"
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
                }
            } catch (error: Throwable) {
                serverError.set(error)
            } finally {
                server.close()
            }
        }

        thread.start()

        try {
            test("http://127.0.0.1:${server.localPort}")
        } finally {
            server.close()
            thread.join(12000)
        }

        serverError.get()?.let {
            throw AssertionError("Worker test HTTP server failed", it)
        }
    }

    @Test
    fun successfulSyncMarksSmsSentAndUpdatesSyncTimestamp() {
        addSms()

        withServer(listOf(200)) { url ->
            Config.setServerUrl(context, url)

            val result = runWorker()

            assertTrue(result is ListenableWorker.Result.Success)
        }

        val counts = queue.counts()
        assertEquals(0, counts.pending)
        assertEquals(1, counts.sent)
        assertEquals(0, counts.failed)
        assertTrue(queue.pending().isEmpty())
        assertTrue(Config.lastSuccessMs(context) > 0)
        assertNull(Config.lastError(context))
    }

    @Test
    fun permanentRejectionMarksMessageFailedAndContinues() {
        addSms("Rejected payment message")
        addSms("Valid payment message")

        withServer(listOf(403, 200)) { url ->
            Config.setServerUrl(context, url)

            val result = runWorker()

            assertTrue(result is ListenableWorker.Result.Success)
        }

        val counts = queue.counts()
        assertEquals(0, counts.pending)
        assertEquals(1, counts.sent)
        assertEquals(1, counts.failed)
        assertTrue(Config.lastSuccessMs(context) > 0)
    }

    @Test
    fun serverErrorRecordsAttemptAndRequestsRetry() {
        addSms()

        withServer(listOf(500)) { url ->
            Config.setServerUrl(context, url)

            val result = runWorker()

            assertTrue(result is ListenableWorker.Result.Retry)
        }

        val counts = queue.counts()
        assertEquals(1, counts.pending)
        assertEquals(0, counts.sent)
        assertEquals(0, counts.failed)

        val pending = queue.pending()
        assertEquals(1, pending.size)
        assertEquals(1, pending[0].attempts)
        assertNotNull(Config.lastError(context))
    }

    @Test
    fun authenticationFailureStopsSyncWithoutMarkingMessageSent() {
        addSms()

        withServer(listOf(401)) { url ->
            Config.setServerUrl(context, url)

            val result = runWorker()

            assertTrue(result is ListenableWorker.Result.Failure)
        }

        val counts = queue.counts()
        assertEquals(1, counts.pending)
        assertEquals(0, counts.sent)
        assertEquals(0, counts.failed)
        assertEquals(0, queue.pending()[0].attempts)
        assertNotNull(Config.lastError(context))
        assertEquals(0L, Config.lastSuccessMs(context))
    }

    @Test
    fun missingDeviceKeyFailsBeforeProcessingQueue() {
        addSms()

        context.getSharedPreferences("bc5g_secret", Context.MODE_PRIVATE)
            .edit().clear().commit()

        val result = runWorker()

        assertTrue(result is ListenableWorker.Result.Failure)
        assertEquals(1, queue.counts().pending)
        assertNotNull(Config.lastError(context))
        assertEquals(0L, Config.lastSuccessMs(context))
    }
}
