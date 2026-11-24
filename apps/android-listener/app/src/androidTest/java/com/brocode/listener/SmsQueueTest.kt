package com.brocode.listener

import android.content.Context
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SmsQueueTest {

    private lateinit var app: Context
    private lateinit var queue: SmsQueue

    @Before
    fun setUp() {
        app = InstrumentationRegistry.getInstrumentation().targetContext

        // Isolate each test using a fresh SQLite database.
        SmsQueue.get(app).close()
        app.deleteDatabase("sms_queue.db")
        queue = SmsQueue.get(app)
    }

    @After
    fun tearDown() {
        queue.close()
        app.deleteDatabase("sms_queue.db")
    }

    @Test
    fun insertAndRetrieveMessage() {
        val inserted = queue.insert("CBE", "Payment received", 1000L)

        assertTrue(inserted)

        val messages = queue.pending()

        assertEquals(1, messages.size)
        assertEquals("CBE", messages[0].sender)
        assertEquals("Payment received", messages[0].body)
        assertEquals(1000L, messages[0].receivedAtMs)
        assertEquals(0, messages[0].attempts)
    }

    @Test
    fun duplicateMessageIsRejected() {
        assertTrue(queue.insert("CBE", "Payment received", 1000L))
        assertFalse(queue.insert("CBE", "Payment received", 1000L))

        assertEquals(1, queue.pending().size)
    }

    @Test
    fun differentMessagesAreAccepted() {
        assertTrue(queue.insert("CBE", "Payment one", 1000L))
        assertTrue(queue.insert("CBE", "Payment two", 2000L))

        assertEquals(2, queue.pending().size)
    }

    @Test
    fun pendingRespectsLimitAndReturnsOldestFirst() {
        queue.insert("CBE", "First", 1000L)
        queue.insert("CBE", "Second", 2000L)
        queue.insert("CBE", "Third", 3000L)

        val messages = queue.pending(2)

        assertEquals(2, messages.size)
        assertEquals("First", messages[0].body)
        assertEquals("Second", messages[1].body)
    }

    @Test
    fun successfulDeliveryClearsBodyAndUpdatesCounts() {
        queue.insert("CBE", "Payment received", 1000L)
        val item = queue.pending().single()

        queue.markSent(item.id)

        assertTrue(queue.pending().isEmpty())
        assertEquals(1, queue.counts().sent)
        assertEquals(0, queue.counts().pending)

        val cursor = queue.readableDatabase.rawQuery(
            "SELECT body, status FROM pending_sms WHERE id = ?",
            arrayOf(item.id.toString())
        )

        cursor.use {
            assertTrue(it.moveToFirst())
            assertEquals("", it.getString(0))
            assertEquals("sent", it.getString(1))
        }
    }

    @Test
    fun failedMessageCanBeRetried() {
        queue.insert("CBE", "Payment received", 1000L)
        val item = queue.pending().single()

        queue.recordAttempt(item.id, "Temporary error")
        queue.markFailed(item.id, "Sender not accepted")

        assertTrue(queue.pending().isEmpty())
        assertEquals(1, queue.counts().failed)

        queue.retryFailed()

        val retried = queue.pending().single()
        assertEquals(item.id, retried.id)
        assertEquals("Payment received", retried.body)
        assertEquals(0, retried.attempts)
        assertEquals(1, queue.counts().pending)
        assertEquals(0, queue.counts().failed)
    }

    @Test
    fun purgeOldRemovesCompletedRecordsButKeepsPendingMessages() {
        queue.insert("CBE", "Delivered", 1000L)
        queue.insert("CBE", "Failed", 2000L)
        queue.insert("CBE", "Still pending", 3000L)

        val items = queue.pending()
        queue.markSent(items[0].id)
        queue.markFailed(items[1].id, "Rejected")

        // Simulate old records without waiting 14 days.
        queue.writableDatabase.execSQL(
            "UPDATE pending_sms SET created_at_ms = 0"
        )

        queue.purgeOld()

        assertEquals(1, queue.pending().size)
        assertEquals("Still pending", queue.pending().single().body)
        assertEquals(0, queue.counts().sent)
        assertEquals(0, queue.counts().failed)
        assertEquals(1, queue.counts().pending)
    }
}
