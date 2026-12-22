package com.edge.app.data

object NetworkHelper {
    fun get(path: String) = BuildConfig.API_URL + path
}

class DeadCodeHelper {
    fun nothing() = Unit
}
