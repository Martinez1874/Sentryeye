plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}
android {
    namespace = "com.centryalert"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.sentryeye.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 11
        versionName = "1.0"
    }
    // La firma de las versiones publicadas (sentryeye.keystore) no está en el repositorio.
    // Si pones tu propio sentryeye.keystore en app/ y SENTRYEYE_KEYSTORE_PASSWORD en el entorno, se firma con él;
    // si no, Android Studio usa su firma de depuración.
    val ks = file("sentryeye.keystore")
    val ksPass = System.getenv("SENTRYEYE_KEYSTORE_PASSWORD")
    if (ks.exists() && ksPass != null) {
        signingConfigs {
            create("sentryeye") {
                storeFile = ks
                storePassword = ksPass
                keyAlias = "sentryeye"
                keyPassword = ksPass
            }
        }
    }
    buildTypes {
        val sign = signingConfigs.findByName("sentryeye")
        getByName("debug") { if (sign != null) signingConfig = sign }
        getByName("release") { signingConfig = sign ?: signingConfigs.getByName("debug"); isMinifyEnabled = false }
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
}
dependencies {
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.10.0")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.work:work-runtime-ktx:2.10.0")
    implementation("androidx.datastore:datastore-preferences:1.1.1")
    debugImplementation("androidx.compose.ui:ui-tooling")
}
