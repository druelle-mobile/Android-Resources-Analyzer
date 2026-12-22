package com.edge.app

import android.app.Application
import com.edge.app.di.appModule
import org.koin.core.context.startKoin

class EdgeApp : Application() {
    override fun onCreate() {
        super.onCreate()
        startKoin { modules(appModule) }
    }
}
