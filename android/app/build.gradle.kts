import java.io.File
import java.util.Properties

plugins {
    id("com.chaquo.python")
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

fun loadReleaseSigningProps(): Properties? {
    val envPath = System.getenv("LUMINOXE_KEYSTORE_PATH")?.trim().orEmpty()
    val envStorePw = System.getenv("LUMINOXE_KEYSTORE_PASSWORD")?.trim().orEmpty()
    val envAlias = System.getenv("LUMINOXE_KEY_ALIAS")?.trim().orEmpty()
    val envKeyPw = System.getenv("LUMINOXE_KEY_PASSWORD")?.trim().orEmpty()
    if (envPath.isNotEmpty() && envStorePw.isNotEmpty() && envAlias.isNotEmpty() && envKeyPw.isNotEmpty()) {
        val f = File(envPath)
        if (f.isFile) {
            return Properties().apply {
                setProperty("storeFile", f.absolutePath)
                setProperty("storePassword", envStorePw)
                setProperty("keyAlias", envAlias)
                setProperty("keyPassword", envKeyPw)
            }
        }
    }
    val candidates = listOf(
        rootProject.file("keystore.properties"),
        File(System.getProperty("user.home"), ".luminoxe-signing/keystore.properties"),
    )
    for (propFile in candidates) {
        if (!propFile.isFile) continue
        val props = Properties()
        propFile.inputStream().use { props.load(it) }
        val sf = props.getProperty("storeFile")?.trim().orEmpty()
        val f = if (File(sf).isAbsolute) File(sf) else propFile.parentFile.resolve(sf)
        if (f.isFile &&
            !props.getProperty("storePassword").isNullOrBlank() &&
            !props.getProperty("keyAlias").isNullOrBlank() &&
            !props.getProperty("keyPassword").isNullOrBlank()
        ) {
            props.setProperty("storeFile", f.absolutePath)
            return props
        }
    }
    return null
}

val releaseSigningProps = loadReleaseSigningProps()

android {
    namespace = "com.luminoxe.mobile"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.luminoxe.mobile"
        minSdk = 26
        targetSdk = 35
        versionCode = 7
        versionName = "1.1.0"
        ndk { abiFilters += "arm64-v8a" }
    }

    buildFeatures {
        buildConfig = true
    }

    sourceSets.getByName("main").assets.srcDir("../../client/assets/web_overlay")
    sourceSets.getByName("main").assets.srcDir("src/directLicenses")
    ndkVersion = "27.2.12479018"
    packaging { jniLibs.useLegacyPackaging = true }

    flavorDimensions += "mode"
    productFlavors {
        create("lite") {
            dimension = "mode"
            applicationIdSuffix = ".direct"
            versionNameSuffix = "-direct"
            buildConfigField("Boolean", "ENABLE_HUB", "false")
            buildConfigField("Boolean", "ENABLE_DIRECT", "true")
            buildConfigField("String", "DEFAULT_APP_MODE", "\"direct\"")
        }
        create("full") {
            dimension = "mode"
            buildConfigField("Boolean", "ENABLE_HUB", "true")
            buildConfigField("Boolean", "ENABLE_DIRECT", "true")
            buildConfigField("String", "DEFAULT_APP_MODE", "\"hub\"")
        }
    }

    signingConfigs {
        if (releaseSigningProps != null) {
            create("release") {
                storeFile = File(releaseSigningProps.getProperty("storeFile"))
                storePassword = releaseSigningProps.getProperty("storePassword")
                keyAlias = releaseSigningProps.getProperty("keyAlias")
                keyPassword = releaseSigningProps.getProperty("keyPassword")
                enableV1Signing = true
                enableV2Signing = true
                enableV3Signing = true
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
            val relCfg = signingConfigs.findByName("release")
            if (relCfg != null) {
                signingConfig = relCfg
            } else {
                logger.warn("Release keystore not found; falling back to debug signingConfig.")
                signingConfig = signingConfigs.getByName("debug")
            }
        }
        debug {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.core:core:1.13.1")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
}

chaquopy {
    defaultConfig {
        version = "3.11"
        System.getenv("DIRECT_PYTHON")?.let { buildPython(it) }
        pip {
            install("cryptography==42.0.8")
            install("dnslib==0.9.26")
        }
    }
    sourceSets.getByName("main") {
        srcDir("../../client")
        include("src/__init__.py", "src/net_traversal.py", "src/direct/*.py")
        exclude("src/direct/desktop.py")
    }
}
