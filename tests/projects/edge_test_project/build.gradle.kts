plugins {
    id("com.android.application")
}

android {
    namespace = "com.edge.app"

    defaultConfig {
        buildConfigField("String", "API_URL", "\"https://api.example.com\"")
    }

    buildFeatures {
        dataBinding = true
    }
}
