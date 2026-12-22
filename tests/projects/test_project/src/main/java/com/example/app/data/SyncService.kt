package com.example.app.data

import android.app.Service
import android.content.Intent
import com.example.app.R

class SyncService : Service() {
    override fun onBind(intent: Intent?) = null
    private fun failure() = getString(R.string.error_network)
}
