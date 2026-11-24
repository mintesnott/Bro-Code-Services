package com.brocode.listener

import android.content.Context
import android.content.Intent
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import java.util.concurrent.atomic.AtomicInteger

@RunWith(AndroidJUnit4::class)
class SmsReceiverTest {

    private lateinit var context: Context
    private lateinit var queue: SmsQueue

    @Before
    fun setUp() {
        context = InstrumentationRegistry.getInstrumentation().targetContext
        queue = SmsQueue.get(context)
        queue.writableDatabase.delete("pending_sms", null, null)
    }

    @After
    fun tearDown() {
        queue.writableDatabase.delete("pending_sms", null, null)
    }

    @Test
    fun unrelatedBroadcastIsIgnored() {
        SmsReceiver().onReceive(context, Intent("com.example.UNRELATED_ACTION"))

        assertEquals(0, queue.counts().pending)
    }

    @Test
    fun unapprovedSenderIsRejectedWithoutSchedulingSync() {
        val scheduleCount = AtomicInteger(0)

        val queued = queueAllowedSms(
            context = context,
            sender = "UNKNOWN_BANK",
            body = "Payment received",
            receivedAtMs = 1000L,
            scheduleSync = { scheduleCount.incrementAndGet() }
        )

        assertFalse(queued)
        assertEquals(0, queue.counts().pending)
        assertEquals(0, scheduleCount.get())
    }

    @Test
    fun approvedSenderIsQueuedAndSchedulesSync() {
        val scheduleCount = AtomicInteger(0)

        val queued = queueAllowedSms(
            context = context,
            sender = "CBE",
            body = "Payment received: 1250 ETB",
            receivedAtMs = 123456L,
            scheduleSync = { scheduleCount.incrementAndGet() }
        )

        assertTrue(queued)

        val item = queue.pending().single()
        assertEquals("CBE", item.sender)
        assertEquals("Payment received: 1250 ETB", item.body)
        assertEquals(123456L, item.receivedAtMs)
        assertEquals(1, scheduleCount.get())
    }

    @Test
    fun duplicateSmsDoesNotScheduleAnotherSync() {
        val scheduleCount = AtomicInteger(0)
        val scheduler: (Context) -> Unit = { scheduleCount.incrementAndGet() }

        assertTrue(
            queueAllowedSms(context, "CBE", "Payment received", 2000L, scheduler)
        )
        assertFalse(
            queueAllowedSms(context, "CBE", "Payment received", 2000L, scheduler)
        )

        assertEquals(1, queue.counts().pending)
        assertEquals(1, scheduleCount.get())
    }

    @Test
    fun nullSenderIsRejectedWithoutSchedulingSync() {
        val scheduleCount = AtomicInteger(0)

        val queued = queueAllowedSms(
            context = context,
            sender = null,
            body = "Payment received",
            receivedAtMs = 3000L,
            scheduleSync = { scheduleCount.incrementAndGet() }
        )

        assertFalse(queued)
        assertEquals(0, queue.counts().pending)
        assertEquals(0, scheduleCount.get())
    }

    @Test
    fun normalizedAllowedSenderIsAccepted() {
        assertTrue(Config.isAllowedSender("CBE"))
        assertTrue(Config.isAllowedSender("+251 704 586 260"))
        assertTrue(Config.isAllowedSender("251704586260"))
        assertFalse(Config.isAllowedSender("UNLISTED_SENDER"))
        assertFalse(Config.isAllowedSender(null))
    }
}
