package com.brocode.listener

import android.Manifest
import android.app.Activity
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import java.text.DateFormat
import java.util.Date

/** One simple screen: permission, server settings, queue status, and manual actions. */
class MainActivity : Activity() {

    private lateinit var permissionText: TextView
    private lateinit var statusText: TextView
    private lateinit var resultText: TextView
    private lateinit var urlInput: EditText
    private lateinit var keyInput: EditText

    // Refreshes the counters every few seconds while the screen is visible.
    private val handler = Handler(Looper.getMainLooper())
    private val ticker = object : Runnable {
        override fun run() {
            refresh()
            handler.postDelayed(this, 5_000)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(buildUi())
        urlInput.setText(Config.serverUrl(this))
        SyncScheduler.ensurePeriodic(this)
    }

    override fun onResume() {
        super.onResume()
        handler.post(ticker)
    }

    override fun onPause() {
        handler.removeCallbacks(ticker)
        super.onPause()
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refresh()
    }

    // ------------------------------------------------------------------ UI
    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun add(parent: LinearLayout, view: View, topMargin: Int = 12) {
        parent.addView(
            view,
            LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
            ).apply { this.topMargin = dp(topMargin) }
        )
    }

    private fun label(text: String, size: Float = 15f, bold: Boolean = false): TextView =
        TextView(this).apply {
            this.text = text
            textSize = size
            if (bold) setTypeface(typeface, android.graphics.Typeface.BOLD)
        }

    private fun button(text: String, onClick: () -> Unit): Button =
        Button(this).apply {
            this.text = text
            setOnClickListener { onClick() }
        }

    private fun buildUi(): ScrollView {
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(20), dp(40), dp(20), dp(28))
        }

        add(column, label("Bro Code Listener", 22f, bold = true), 0)

        permissionText = label("")
        add(column, permissionText)
        add(column, button("Grant SMS permission") {
            requestPermissions(arrayOf(Manifest.permission.RECEIVE_SMS), REQUEST_SMS)
        })

        add(column, label("Server address", 14f, bold = true), 24)
        urlInput = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            hint = "https://your-server.example"
            setSingleLine()
        }
        add(column, urlInput, 4)

        add(column, label("Device key", 14f, bold = true), 16)
        keyInput = EditText(this).apply {
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            setSingleLine()
        }
        add(column, keyInput, 4)

        add(column, button("Save settings") { saveSettings() }, 16)
        add(column, button("Test connection") { testConnection() })

        add(column, label("Messages", 14f, bold = true), 24)
        statusText = label("")
        add(column, statusText, 4)
        add(column, button("Sync now") {
            SyncScheduler.syncSoon(this)
            Toast.makeText(this, "Sync requested", Toast.LENGTH_SHORT).show()
            refresh()
        })
        add(column, button("Retry failed messages") { retryFailed() })

        resultText = label("")
        add(column, resultText, 20)

        return ScrollView(this).apply {
            fitsSystemWindows = true
            addView(column)
        }
    }

    // ------------------------------------------------------------------ actions
    private fun saveSettings() {
        val url = urlInput.text.toString().trim().trimEnd('/')
        if (!(url.startsWith("http://") || url.startsWith("https://"))) {
            Toast.makeText(this, "The address must start with http:// or https://", Toast.LENGTH_LONG).show()
            return
        }
        Config.setServerUrl(this, url)
        val key = keyInput.text.toString().trim()
        if (key.isNotEmpty()) {
            SecretStore.save(this, key)
            keyInput.setText("")
        }
        Toast.makeText(this, "Saved", Toast.LENGTH_SHORT).show()
        refresh()
    }

    private fun testConnection() {
        val key = SecretStore.load(this)
        if (key.isNullOrEmpty()) {
            resultText.text = "Enter the device key and press Save settings first."
            return
        }
        val url = Config.serverUrl(this)
        resultText.text = "Testing..."
        Thread {
            val message = Api.heartbeat(url, key)
            runOnUiThread { resultText.text = message }
        }.start()
    }

    private fun retryFailed() {
        Thread {
            SmsQueue.get(this).retryFailed()
            SyncScheduler.syncSoon(this)
            runOnUiThread { refresh() }
        }.start()
    }

    // ------------------------------------------------------------------ status
    private fun refresh() {
        val granted = checkSelfPermission(Manifest.permission.RECEIVE_SMS) == PackageManager.PERMISSION_GRANTED
        permissionText.text = if (granted) "SMS permission: granted" else "SMS permission: NOT granted"

        keyInput.hint = if (SecretStore.has(this)) {
            "Key saved (type a new one to replace it)"
        } else {
            "Paste the device key"
        }

        Thread {
            val counts = SmsQueue.get(this).counts()
            runOnUiThread {
                val lastOk = Config.lastSuccessMs(this)
                val lastOkText = if (lastOk == 0L) "never" else DateFormat.getDateTimeInstance().format(Date(lastOk))
                val problem = Config.lastError(this)
                statusText.text = buildString {
                    appendLine("Waiting to send: ${counts.pending}")
                    appendLine("Delivered: ${counts.sent}")
                    appendLine("Failed (not retried): ${counts.failed}")
                    appendLine("Last successful sync: $lastOkText")
                    if (problem != null) append("Last problem: $problem")
                }.trimEnd()
            }
        }.start()
    }

    companion object {
        private const val REQUEST_SMS = 1001
    }
}
