# -*- coding: utf-8 -*-
"""从 Termux 软件源补齐 FFmpeg 缺少的 Android 共享库（按依赖闭包抓取）。"""
import gzip
import io
import lzma
import os
import posixpath
import tarfile
import urllib.parse
import urllib.request
import zipfile

from elftools.elf.elffile import ELFFile

BASE = "https://packages.termux.dev/apt/termux-main/"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEPS = os.path.join(ROOT, ".cache", "deps")
OUT = os.path.join(ROOT, "app", "src", "main", "assets", "androidlibs")
FFMPEG_ZIP = os.path.join(DEPS, "ffmpeg_arm64", "libffmpeg.zip.so")
FFMPEG_BIN = os.path.join(DEPS, "ffmpeg_arm64", "libffmpeg.so")

PACKAGE_FOR = {
    "libc++_shared.so": "libc++",
    "libandroid-execinfo.so": "libandroid-execinfo",
    "libandroid-support.so": "libandroid-support",
    "libandroid-posix-semaphore.so": "libandroid-posix-semaphore",
    "libandroid-shmem.so": "libandroid-shmem",
    "libcrypto.so.3": "openssl3",
    "libssl.so.3": "openssl3",
    "libexpat.so.1": "libexpat",
    "libjpeg.so.8": "libjpeg-turbo",
    "libcairo.so.2": "libcairo",
    "libunbound.so": "libunbound",
    "libpixman-1.so.0": "libpixman",
    "liblzo2.so.2": "liblzo",
    "libx11.so.6": "libx11",
    "libevent-2.1.so.7": "libevent",
    "libnghttp2.so.14": "libnghttp2",
    "libngtcp2.so.16": "libngtcp2",
    "libngtcp2_crypto_ossl.so.0": "libngtcp2",
    "libpcre2-8.so.0": "libpcre2",
    "libffi.so.8": "libffi",
    "libandroid-glob.so": "libandroid-glob",
    "libxcb.so.1": "libxcb",
}
SYSTEM_PREFIXES = (
    "libc.so", "libm.so", "libdl.so", "liblog.so", "libandroid.so",
    "libEGL.so", "libGLESv2.so", "libOpenSLES.so", "libcamera2ndk.so",
    "libmediandk.so", "libaaudio.so", "libvulkan.so", "libz.so",
    "libstdc++.so", "libjnigraphics.so", "libnativewindow.so",
)


def elf_needed(data):
    try:
        elf = ELFFile(io.BytesIO(data))
        return [tag.needed for tag in elf.get_section_by_name(".dynamic").iter_tags()
                if tag.entry.d_tag == "DT_NEEDED"]
    except Exception:
        return []


def unpack_deb(data):
    pos = 8
    members = {}
    while pos + 60 <= len(data):
        header = data[pos:pos + 60]
        name = header[:16].decode("ascii", "ignore").strip().rstrip("/")
        size = int(header[48:58].decode("ascii").strip())
        pos += 60
        members[name] = data[pos:pos + size]
        pos += size + (size % 2)
    raw = members.get("data.tar.xz")
    if raw is None:
        return {}, {}
    tar = tarfile.open(fileobj=io.BytesIO(lzma.decompress(raw)), mode="r:")
    real, links = {}, {}
    for member in tar.getmembers():
        path = member.name.lstrip("./")
        if "/usr/lib/" not in path:
            continue
        name = posixpath.basename(path)
        if not name.startswith("lib"):
            continue
        if member.isfile():
            real[name] = tar.extractfile(member).read()
        elif member.issym():
            links[name] = member.linkname
    return real, links


def resolve(name, real, links):
    seen = set()
    current = name
    while current in links and current not in seen:
        seen.add(current)
        current = posixpath.basename(links[current])
    return real.get(current)


def main():
    os.makedirs(OUT, exist_ok=True)
    for stale in os.listdir(OUT):
        os.remove(os.path.join(OUT, stale))
    packages = {}
    index = os.path.join(DEPS, "termux", "Packages.gz")
    if not os.path.exists(index):
        os.makedirs(os.path.dirname(index), exist_ok=True)
        url = BASE + "dists/stable/main/binary-aarch64/Packages.gz"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        open(index, "wb").write(urllib.request.urlopen(req, timeout=120).read())
    text = gzip.decompress(open(index, "rb").read()).decode("utf-8", "ignore")
    for block in text.split("\n\n"):
        entry = {}
        for line in block.splitlines():
            if ": " in line:
                key, val = line.split(": ", 1)
                entry[key] = val
        if "Package" in entry:
            packages[entry["Package"]] = entry

    z = zipfile.ZipFile(FFMPEG_ZIP)
    provided = {posixpath.basename(n) for n in z.namelist() if n.startswith("usr/lib/")}
    queue = []
    known_missing = [
        "libc++_shared.so", "libandroid-execinfo.so", "libcrypto.so.3",
        "libandroid-support.so", "libcairo.so.2", "libjpeg.so.8",
        "libexpat.so.1", "libandroid-posix-semaphore.so", "libunbound.so",
    ]

    def need(dep):
        if dep in provided or dep in SYSTEM_PREFIXES:
            return False
        if any(dep.startswith(prefix) for prefix in SYSTEM_PREFIXES):
            return False
        return True

    for dep in known_missing:
        if need(dep) and dep not in queue:
            queue.append(dep)

    deb_cache = os.path.join(DEPS, "termux", "debs")
    os.makedirs(deb_cache, exist_ok=True)
    pkg_cache = {}
    unresolved = []
    added = []
    while queue:
        dep = queue.pop(0)
        if not need(dep) or os.path.exists(os.path.join(OUT, dep)):
            continue
        pkg = PACKAGE_FOR.get(dep)
        if pkg is None:
            unresolved.append(dep)
            continue
        info = packages.get(pkg)
        if not info:
            unresolved.append(f"{dep} ({pkg} 不存在)")
            continue
        if pkg not in pkg_cache:
            deb_path = os.path.join(deb_cache, os.path.basename(info["Filename"]))
            if not os.path.exists(deb_path):
                url = BASE + urllib.parse.quote(info["Filename"], safe="/:")
                print("下载", pkg, info["Version"], flush=True)
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                data = urllib.request.urlopen(req, timeout=120).read()
                open(deb_path, "wb").write(data)
            pkg_cache[pkg] = unpack_deb(open(deb_path, "rb").read())
        real, links = pkg_cache[pkg]
        data = resolve(dep, real, links)
        if data is None:
            unresolved.append(f"{dep}（{pkg} 中没有）")
            continue
        open(os.path.join(OUT, dep), "wb").write(data)
        provided.add(dep)
        added.append((dep, pkg, len(data)))
        print(f"  + {dep}  <- {pkg}  {len(data)/1024:.0f} KB", flush=True)
        for child in elf_needed(data):
            if need(child) and child not in queue and child not in provided:
                queue.append(child)

    print("\n新增", len(added), "个库：")
    for row in added:
        print("  ", row[0], "<-", row[1], f"{row[2]/1024:.0f}KB")
    print("尚未解决：", unresolved)


if __name__ == "__main__":
    main()
