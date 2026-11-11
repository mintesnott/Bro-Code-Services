package com.brocode.listener

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import java.security.MessageDigest

/**
 * Local queue of approved SMS waiting to be sent to the backend.
 *
 * Privacy: the message text is erased as soon as it has been delivered, and rows are purged
 * after 14 days. Only messages from approved senders are ever stored.
 */
class SmsQueue private constructor(context: Context) :
    SQLiteOpenHelper(context, "sms_queue.db", null, 1) {

    data class Item(
        val id: Long,
        val sender: String,
        val body: String,
        val receivedAtMs: Long,
        val attempts: Int,
    )

    data class Counts(val pending: Int, val sent: Int, val failed: Int)

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE pending_sms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender TEXT NOT NULL,
                body TEXT NOT NULL,
                received_at_ms INTEGER NOT NULL,
                dedupe_key TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL DEFAULT 'pending',
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                created_at_ms INTEGER NOT NULL
            )
            """.trimIndent()
        )
        db.execSQL("CREATE INDEX idx_pending_sms_status ON pending_sms(status)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        // No schema changes yet.
    }

    /** Returns false if this exact SMS is already queued (duplicate broadcast). */
    fun insert(sender: String, body: String, receivedAtMs: Long): Boolean {
        val values = ContentValues().apply {
            put("sender", sender)
            put("body", body)
            put("received_at_ms", receivedAtMs)
            put("dedupe_key", dedupeKey(sender, body, receivedAtMs))
            put("created_at_ms", System.currentTimeMillis())
        }
        val rowId = writableDatabase.insertWithOnConflict(
            "pending_sms", null, values, SQLiteDatabase.CONFLICT_IGNORE
        )
        return rowId != -1L
    }

    fun pending(limit: Int = 20): List<Item> {
        val items = mutableListOf<Item>()
        readableDatabase.rawQuery(
            "SELECT id, sender, body, received_at_ms, attempts FROM pending_sms " +
                "WHERE status = 'pending' ORDER BY id LIMIT ?",
            arrayOf(limit.toString())
        ).use { cursor ->
            while (cursor.moveToNext()) {
                items.add(
                    Item(
                        id = cursor.getLong(0),
                        sender = cursor.getString(1),
                        body = cursor.getString(2),
                        receivedAtMs = cursor.getLong(3),
                        attempts = cursor.getInt(4),
                    )
                )
            }
        }
        return items
    }

    fun markSent(id: Long) {
        writableDatabase.execSQL(
            "UPDATE pending_sms SET status = 'sent', body = '', last_error = NULL WHERE id = ?",
            arrayOf<Any?>(id)
        )
    }

    fun markFailed(id: Long, error: String) {
        writableDatabase.execSQL(
            "UPDATE pending_sms SET status = 'failed', last_error = ? WHERE id = ?",
            arrayOf<Any?>(error, id)
        )
    }

    fun recordAttempt(id: Long, error: String) {
        writableDatabase.execSQL(
            "UPDATE pending_sms SET attempts = attempts + 1, last_error = ? WHERE id = ?",
            arrayOf<Any?>(error, id)
        )
    }

    /** Puts permanently failed messages back in the queue (e.g. after fixing the server allowlist). */
    fun retryFailed() {
        writableDatabase.execSQL(
            "UPDATE pending_sms SET status = 'pending', attempts = 0 WHERE status = 'failed' AND body != ''"
        )
    }

    fun counts(): Counts {
        var pending = 0
        var sent = 0
        var failed = 0
        readableDatabase.rawQuery(
            "SELECT status, COUNT(*) FROM pending_sms GROUP BY status", null
        ).use { cursor ->
            while (cursor.moveToNext()) {
                when (cursor.getString(0)) {
                    "pending" -> pending = cursor.getInt(1)
                    "sent" -> sent = cursor.getInt(1)
                    "failed" -> failed = cursor.getInt(1)
                }
            }
        }
        return Counts(pending, sent, failed)
    }

    fun purgeOld(days: Int = 14) {
        val cutoff = System.currentTimeMillis() - days * 24L * 60 * 60 * 1000
        writableDatabase.execSQL(
            "DELETE FROM pending_sms WHERE status IN ('sent', 'failed') AND created_at_ms < ?",
            arrayOf<Any?>(cutoff)
        )
    }

    companion object {
        @Volatile
        private var instance: SmsQueue? = null

        fun get(context: Context): SmsQueue =
            instance ?: synchronized(this) {
                instance ?: SmsQueue(context.applicationContext).also { instance = it }
            }

        private fun dedupeKey(sender: String, body: String, receivedAtMs: Long): String {
            val digest = MessageDigest.getInstance("SHA-256")
                .digest("$sender|$receivedAtMs|$body".toByteArray(Charsets.UTF_8))
            return digest.joinToString("") { "%02x".format(it) }
        }
    }
}
