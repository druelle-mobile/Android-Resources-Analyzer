package com.edge.app.data

import android.app.Service
import android.content.Intent
import com.edge.app.R

class SyncWorker : Service() {
    override fun onBind(intent: Intent?) = null
    private val retries get() = resources.getInteger(R.integer.retry_count)
    private val enabled get() = resources.getBoolean(R.bool.feature_enabled)
}
