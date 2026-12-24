# Android 手机版源码

这是“网址媒体下载器”Android 版的完整工程源码（原生 Java 界面 + Chaquopy 内嵌 CPython 3.13 + Android 版 FFmpeg）。

## 目录结构

- `app/src/main/java/`：原生安卓界面、MediaStore 相册保存、应用内登录页、FFmpeg 运行库安装器
- `app/src/main/python/mobile_bridge.py`：Java ↔ Python 桥接
- `app/src/main/python/media_grabber.py`：与电脑版共用的解析/下载/转换核心（与仓库根目录源码保持同步）
- `app/src/main/res/`：极简界面布局与资源
- `tools/fetch_ffmpeg_aar.py`：从 Maven Central 获取 FFmpeg arm64 运行库
- `tools/fetch_android_libs.py`：从 Termux 软件源补齐 FFmpeg 所需的共享库（libc++_shared、OpenSSL 等）

## 构建环境

- JDK 17
- Android SDK 35（`platforms;android-35`、`build-tools;35.0.0`）
- Gradle 8.9
- Python 3.13（Chaquopy 构建时需要同版本 Python）
- `local.properties` 中写入 `sdk.dir=...`

## 准备运行库

```powershell
python -m pip install -r ..\requirements-dev.txt
python .\tools\fetch_ffmpeg_aar.py
python .\tools\fetch_android_libs.py
```

这会生成 `app/src/main/jniLibs/arm64-v8a/` 和 `app/src/main/assets/androidlibs/`。

## 签名与构建

仓库不包含签名私钥，请自行生成并设置环境变量：

```powershell
New-Item -ItemType Directory -Force -Path .\keystore | Out-Null
keytool -genkeypair -v -keystore .\keystore\mgrabber.jks -alias mgrabber `
  -keyalg RSA -keysize 2048 -validity 10000 -storepass 你的密码 -keypass 你的密码

$env:MG_KEYSTORE = "$PWD\keystore\mgrabber.jks"
$env:MG_STORE_PASSWORD = "你的密码"
$env:MG_KEY_PASSWORD = "你的密码"
$env:MG_BUILD_PYTHON = "C:\Path\To\Python313\python.exe"
$env:JAVA_HOME = "C:\Path\To\jdk-17"

gradle assembleRelease
```

输出：`app/build/outputs/apk/release/app-release.apk`。如果未配置 keystore，Gradle 会生成未签名的 release APK，无法直接安装。

`android/app/src/main/python/media_grabber.py` 需要与仓库根目录的 `网址媒体下载器-源码.py` 同步；发布新版本时请一并更新。
