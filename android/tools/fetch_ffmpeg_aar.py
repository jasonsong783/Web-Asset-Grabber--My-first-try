# -*- coding: utf-8 -*-
"""下载 youtubedl-android 的 FFmpeg AAR，并取出 Android arm64 运行库。"""
import os
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEPS = os.path.join(ROOT, ".cache", "deps")
AAR_URL = ("https://repo1.maven.org/maven2/io/github/junkfood02/"
           "youtubedl-android/ffmpeg/0.18.1/ffmpeg-0.18.1.aar")


def main():
    os.makedirs(DEPS, exist_ok=True)
    aar = os.path.join(DEPS, "ffmpeg-0.18.1.aar")
    if not os.path.exists(aar) or os.path.getsize(aar) < 10 * 1024 * 1024:
        req = urllib.request.Request(AAR_URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=300) as resp, open(aar, "wb") as out:
            while True:
                chunk = resp.read(1048576)
                if not chunk:
                    break
                out.write(chunk)
        print("下载完成:", aar, round(os.path.getsize(aar) / 1048576, 1), "MB")
    target = os.path.join(ROOT, "app", "src", "main", "jniLibs", "arm64-v8a")
    os.makedirs(target, exist_ok=True)
    with zipfile.ZipFile(aar) as z:
        for name in ("libffmpeg.so", "libffmpeg.zip.so", "libffprobe.so"):
            member = "jni/arm64-v8a/" + name
            with z.open(member) as src, open(os.path.join(target, name), "wb") as dst:
                dst.write(src.read())
    # fetch_android_libs.py 会读取解压出的 zip 来计算依赖闭包
    cache = os.path.join(DEPS, "ffmpeg_arm64")
    os.makedirs(cache, exist_ok=True)
    with zipfile.ZipFile(aar) as z, open(os.path.join(cache, "libffmpeg.zip.so"), "wb") as dst:
        dst.write(z.read("jni/arm64-v8a/libffmpeg.zip.so"))
    print("FFmpeg arm64 库已放入:", target)


if __name__ == "__main__":
    main()
