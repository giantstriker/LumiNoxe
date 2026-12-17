# Full R8 Obfuscation & Repackaging (zero runtime cost on streaming media)
-repackageclasses 'o'
-allowaccessmodification
-overloadaggressively
-optimizations !code/allocation/variable
-keepattributes SourceFile,LineNumberTable
-renamesourcefileattribute LumiNoxe

# Preserve WebView @JavascriptInterface bridge methods called from JS
-keepattributes *Annotation*,JavascriptInterface
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
-keep class com.luminoxe.mobile.MainActivity$AndroidJsBridge { *; }

# Preserve Chaquopy runtime & Python-to-Java bridge classes
-keep class com.chaquo.python.** { *; }
-dontwarn com.chaquo.python.**
-keep class com.luminoxe.mobile.direct.DirectSessionManager$HostCallbacks { *; }

# Preserve ZXing QR scanner activities/resources
-keep class com.journeyapps.barcodescanner.** { *; }
-keep class com.google.zxing.** { *; }
-dontwarn com.google.zxing.**
-dontwarn com.journeyapps.barcodescanner.**

# Strip verbose debug/verbose logging in Release builds
-assumenosideeffects class android.util.Log {
    public static boolean isLoggable(java.lang.String, int);
    public static int v(...);
    public static int d(...);
}
