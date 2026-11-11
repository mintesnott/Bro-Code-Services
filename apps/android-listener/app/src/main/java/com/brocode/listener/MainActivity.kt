package com.brocode.listener

import android.Manifest
import android.app.Activity
import android.content.pm.PackageManager
import android.os.Bundle
import android.view.Gravity
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

class MainActivity : Activity() {

    private lateinit var statusText: TextView

    companion object {
        private const val SMS_PERMISSION_REQUEST = 100
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        statusText = TextView(this).apply {
            textSize = 18f
            gravity = Gravity.CENTER
        }

        val permissionButton = Button(this).apply {
            text = "Request SMS Permission"
            setOnClickListener {
                requestSmsPermission()
            }
        }

        val layout = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(32, 32, 32, 32)

            addView(statusText)
            addView(permissionButton)
        }

        setContentView(layout)

        updatePermissionStatus()
    }

    private fun requestSmsPermission() {
        if (checkSelfPermission(Manifest.permission.RECEIVE_SMS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(
                arrayOf(Manifest.permission.RECEIVE_SMS),
                SMS_PERMISSION_REQUEST
            )
        } else {
            updatePermissionStatus()
        }
    }

    private fun updatePermissionStatus() {
        val granted = checkSelfPermission(
            Manifest.permission.RECEIVE_SMS
        ) == PackageManager.PERMISSION_GRANTED

        statusText.text = if (granted) {
            "SMS reception permission: GRANTED"
        } else {
            "SMS reception permission: NOT GRANTED"
        }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(
            requestCode,
            permissions,
            grantResults
        )

        if (requestCode == SMS_PERMISSION_REQUEST) {
            updatePermissionStatus()
        }
    }
}