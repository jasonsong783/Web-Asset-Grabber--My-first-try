# 第三方组件与许可声明

本项目的源代码以 MIT License 发布。发布的 Windows 可执行文件和 Android APK 中还包含以下第三方组件，它们分别遵循各自许可证：

| 组件 | 用途 | 来源 / 版本 | 许可证 |
| --- | --- | --- | --- |
| FFmpeg | 音频/视频转码、合并、截图、波形 | Windows 版：gyan.dev essentials build 7.1；Android 版：通过 youtubedl-android 0.18.1 的 `ffmpeg` AAR 获取的 arm64 库 | FFmpeg 为 LGPL/GPL；该可执行文件包含 libx264 等 GPL 组件，按 GPL v3 分发 |
| yt-dlp | 通用站点解析引擎 | PyPI `yt-dlp`（移动版构建时解析为 2026.12.12） | Unlicense |
| requests / urllib3 / certifi | HTTP 请求 | PyPI | Apache-2.0 / MIT / MPL-2.0 |
| BeautifulSoup4 / soupsieve | HTML 解析 | PyPI | MIT |
| lxml | HTML 解析器（桌面版） | PyPI | BSD-3-Clause |
| Pillow | 图片读取、缩略图 | PyPI（Android wheel：Chaquopy 提供） | HPND |
| brotli / mutagen / pycryptodomex | yt-dlp 可选依赖 | PyPI | MIT / GPL-2.0-or-later / BSD-2-Clause |
| PyInstaller | Windows 单文件打包 | PyPI | GPL-2.0-or-later（含 bootloader 例外） |
| Chaquopy | Android 内嵌 CPython | 17.2.0 | MIT |
| CPython | 内嵌 Python 运行时 | 3.13 | PSF License |
| Termux 运行库 | Android 版 FFmpeg 所需共享库（libc++、OpenSSL 等） | Termux packages | 各组件原始许可证（NCSA/MIT、Apache-2.0 等） |
| AndroidX Core | FileProvider | Google Maven | Apache-2.0 |

下载、再分发或商用前，请自行核对并遵守对应组件的许可证，尤其是打包了 GPL 版 FFmpeg 的可执行文件。
