-keepattributes SourceFile,LineNumberTable
-renamesourcefileattribute SourceFile

# Preserve WebView @JavascriptInterface bridge methods called from JS
-keepattributes *Annotation*,JavascriptInterface
-keepclassmembers class * {
    @android.webkit.JavascriptInterface <methods>;
}
-keep class com.luminoxe.mobile.MainActivity$AndroidJsBridge { *; }
