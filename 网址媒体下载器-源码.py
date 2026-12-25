# -*- coding: utf-8 -*-
"""
网址媒体下载器
==============
输入一个网址 -> 自动找出网页中的图片 / 音频 / 视频 -> 自己勾选需要的文件
-> 一键下载到本机，并统一转换成 .jpg / .mp3 / .mp4，电脑、手机、电视都能正常播放。

纯 Python + Tkinter 编写，不依赖浏览器，可用 PyInstaller 打包成单个 exe 分享使用。
"""

from __future__ import annotations

import ctypes
import hashlib
import html as html_mod
import io
import ipaddress
import json
import os
import queue
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse as up

APP_NAME = "网址媒体下载器"
APP_VER = "2.5"

IMAGE_EXT = {
    "jpg", "jpeg", "jpe", "jfif", "png", "gif", "webp", "bmp", "tif", "tiff",
    "avif", "heic", "heif", "ico",
}
AUDIO_EXT = {
    "mp3", "m4a", "m4b", "aac", "wav", "flac", "ogg", "oga", "opus", "wma",
    "ape", "mka", "amr", "ac3", "aiff", "aif", "weba",
}
VIDEO_EXT = {
    "mp4", "m4v", "mov", "mkv", "webm", "avi", "flv", "wmv", "mpg", "mpeg",
    "3gp", "3g2", "ts", "m2ts", "rmvb", "rm", "ogv", "f4v", "vob",
}
STREAM_EXT = {"m3u8", "mpd"}
ALL_EXT = sorted(IMAGE_EXT | AUDIO_EXT | VIDEO_EXT | STREAM_EXT)

# 这些后缀虽然可能出现在 <img>/<video> 里，但既不是用户要的媒体格式，也无法转换
SKIP_EXT = {
    "svg", "css", "js", "mjs", "json", "html", "htm", "php", "asp", "aspx",
    "jsp", "xml", "rss", "txt", "md", "csv", "woff", "woff2", "ttf", "otf",
    "eot", "map", "pdf", "zip", "rar", "7z", "gz", "exe", "apk", "dmg",
    "swf", "bin", "dat",
}

KIND_NAME = {"image": "图片", "audio": "音频", "video": "视频"}
KIND_ORDER = {"image": 0, "audio": 1, "video": 2}

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

IS_WIN = os.name == "nt"
NO_WINDOW = 0x08000000 if IS_WIN else 0

# 安全与资源边界
MAX_PAGE_BYTES = 8 * 1024 * 1024
MAX_CSS_BYTES = 3 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 4 * 1024 * 1024 * 1024
MAX_MEDIA_ITEMS = 1000
MAX_REDIRECTS = 5
MAX_IMAGE_PIXELS = 100_000_000
ALLOW_PRIVATE_URLS = False

EXT_IN_URL_RE = re.compile(r"\.([A-Za-z0-9]{2,5})(?=$|[?#&])")
CSS_URL_RE = re.compile(r"""url\(\s*(['"]?)(.*?)\1\s*\)""", re.I | re.S)
RAW_URL_RE = re.compile(r"""(?:https?:)?//[^\s"'\\<>()\[\]{}]+""")
REL_URL_RE = re.compile(
    r"""["'(]([^"'\s<>()\[\]{},]+\.(?:%s)(?:\?[^"'\s<>()\[\]{}]*)?)["')]""" % "|".join(ALL_EXT),
    re.I,
)
INVALID_NAME_RE = re.compile(r'[\\/:*?"<>|\r\n\t]+')


class Cancelled(Exception):
    """用户点了停止。"""


def resource_path(name: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def get_desktop() -> str:
    if IS_WIN:
        try:
            buf = ctypes.create_unicode_buffer(300)
            ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)
            if buf.value:
                return buf.value
        except Exception:
            pass
    for cand in (os.path.join(os.path.expanduser("~"), "Desktop"), os.path.expanduser("~")):
        if os.path.isdir(cand):
            return cand
    return os.getcwd()


def enable_dpi_awareness() -> None:
    if not IS_WIN:
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def human_size(num) -> str:
    if not num:
        return ""
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num)
    idx = 0
    while value >= 1024 and idx < len(units) - 1:
        value /= 1024.0
        idx += 1
    return f"{value:.0f} {units[idx]}" if idx == 0 else f"{value:.1f} {units[idx]}"


def short_url(url: str, limit: int = 80) -> str:
    text = re.sub(r"^https?://", "", url)
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- #
# ffmpeg：内置的转换引擎，负责 mp3 / mp4 转换
# --------------------------------------------------------------------------- #
_FFMPEG_CACHE = []
_FFMPEG_CAPS = {}


def find_ffmpeg():
    if _FFMPEG_CACHE:
        return _FFMPEG_CACHE[0]
    candidates = []
    mobile_ffmpeg = os.environ.get("MG_FFMPEG", "").strip()
    if mobile_ffmpeg:
        candidates.append(mobile_ffmpeg)
    exe_dir = os.path.dirname(os.path.abspath(sys.argv[0])) if sys.argv else os.getcwd()
    for name in ("ffmpeg.exe", "ffmpeg"):
        candidates.append(resource_path(name))
        candidates.append(os.path.join(exe_dir, name))
    try:
        import importlib
        candidates.append(importlib.import_module("imageio_ffmpeg").get_ffmpeg_exe())
    except Exception:
        pass
    which = shutil.which("ffmpeg")
    if which:
        candidates.append(which)
    found = None
    for path in candidates:
        if path and os.path.isfile(path):
            found = path
            break
    _FFMPEG_CACHE.append(found)
    if found:
        ensure_ffmpeg_on_path(found)      # 通用解析引擎需要从 PATH 里找它
    return found


def ffmpeg_caps(ffmpeg: str) -> dict:
    if _FFMPEG_CAPS:
        return _FFMPEG_CAPS
    caps = {"x264": False, "lame": False, "aac": False}
    try:
        out = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=NO_WINDOW, timeout=30,
        ).stdout.decode("utf-8", "ignore")
        caps["x264"] = "libx264" in out
        caps["lame"] = "libmp3lame" in out
        caps["aac"] = (" aac " in out) or ("libfdk_aac" in out)
    except Exception:
        pass
    _FFMPEG_CAPS.update(caps)
    return _FFMPEG_CAPS


def run_ffmpeg(ffmpeg: str, args: list, cancel=None, timeout: int = 7200):
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"] + args
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=NO_WINDOW)
    except Exception as exc:
        return False, f"无法启动转换引擎：{exc}"
    deadline = time.time() + timeout
    while True:
        if cancel is not None and cancel.is_set():
            proc.kill()
            proc.communicate()
            return False, "已取消"
        if proc.poll() is not None:
            out, err = proc.communicate()
            break
        if time.time() > deadline:
            proc.kill()
            proc.communicate()
            return False, "转换超时"
        time.sleep(0.2)
    if proc.returncode == 0:
        return True, ""
    text = (err or out).decode("utf-8", "ignore").strip()
    return False, (text.splitlines()[-1] if text else "转换失败")


# --------------------------------------------------------------------------- #
# 网址解析
# --------------------------------------------------------------------------- #
class MediaItem:
    __slots__ = ("url", "kind", "name", "size", "ctype", "note", "page", "sel", "status",
                 "audio_url", "extra_headers", "duration", "thumb_url", "engine", "browser")

    def __init__(self, url: str, kind: str, name: str, note: str = "", page: str = ""):
        self.url = url
        self.kind = kind
        self.name = name
        self.size = None
        self.ctype = ""
        self.note = note
        self.page = page
        self.sel = False          # 扫描后默认不勾选，避免误下载一堆用不上的文件
        self.status = ""
        self.audio_url = ""       # 有些视频（如 B 站）画面和声音是分开的，需要下载后合并
        self.extra_headers = {}   # 某些站点下载时必须带上的专用请求头
        self.duration = 0         # 秒，用于预览显示
        self.thumb_url = ""       # 封面图地址（用于预览）
        self.engine = "http"      # http = 自带下载器；ytdlp = 通用解析引擎
        self.browser = None       # 使用哪个浏览器的登录信息（需用户手动同意）


def url_ext(url: str) -> str:
    path = up.urlparse(url).path
    match = EXT_IN_URL_RE.search(path)
    return match.group(1).lower() if match else ""


def classify_url(url: str, hint=None):
    ext = url_ext(url)
    if ext in SKIP_EXT:
        return None
    if ext in STREAM_EXT or ext in VIDEO_EXT:
        return "video"
    if ext in AUDIO_EXT:
        return "audio"
    if ext in IMAGE_EXT:
        return "image"
    return hint


class UnsafeURL(ValueError):
    """URL 不符合下载器的网络访问策略。"""


def _validate_remote_url(url: str) -> None:
    """仅允许公网 http/https 地址，拒绝内网、回环、元数据地址和 URL 凭据。"""
    parts = up.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise UnsafeURL("只允许 http/https URL")
    if parts.username or parts.password:
        raise UnsafeURL("URL 不允许携带用户名或密码")
    allow_private = ALLOW_PRIVATE_URLS or os.environ.get("MG_ALLOW_PRIVATE_HOSTS") == "1"
    if allow_private:
        return
    host = parts.hostname.rstrip(".").lower()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".localhost"):
        raise UnsafeURL("拒绝访问本机地址")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as exc:
        raise UnsafeURL("URL 端口无效") from exc
    if not 1 <= port <= 65535:
        raise UnsafeURL("URL 端口无效")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise UnsafeURL(f"无法解析目标主机：{host}") from exc
    checked = False
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            continue
        checked = True
        if not address.is_global:
            raise UnsafeURL(f"拒绝访问非公网地址：{address}")
    if not checked:
        raise UnsafeURL(f"目标主机没有可用地址：{host}")


def _url_authority(url: str) -> tuple:
    parts = up.urlsplit(url)
    port = parts.port or (443 if parts.scheme.lower() == "https" else 80)
    return parts.scheme.lower(), (parts.hostname or "").lower(), port


_MULTI_PART_SUFFIXES = {
    "com.cn", "net.cn", "org.cn", "gov.cn", "com.hk", "com.tw", "co.uk",
    "co.jp", "com.au", "co.nz", "com.br", "com.sg", "com.my",
}


def _site_root(host: str) -> str:
    labels = [part for part in (host or "").lower().rstrip(".").split(".") if part]
    if len(labels) <= 2:
        return ".".join(labels)
    suffix = ".".join(labels[-2:])
    if suffix in _MULTI_PART_SUFFIXES and len(labels) >= 3:
        return ".".join(labels[-3:])
    return suffix


def _mobile_cookie_for(url: str) -> str:
    """手机端手填/登录页取得的 Cookie 只发给同一站点根域，不发给第三方 CDN。"""
    header = os.environ.get("MG_COOKIE_HEADER", "").strip()
    origin = os.environ.get("MG_COOKIE_ORIGIN_HOST", "").strip().lower()
    if not header or not origin:
        return ""
    host = (up.urlparse(url).hostname or "").lower()
    return header if _site_root(host) == _site_root(origin) else ""


def scoped_cookie_header(header: str, target_url: str, origin_host: str) -> str:
    """测试与复用：把一段 Cookie 头限制在原站点根域内。"""
    if not header or not origin_host:
        return ""
    host = (up.urlparse(target_url).hostname or "").lower()
    return header if _site_root(host) == _site_root(origin_host) else ""


def normalize_url(raw, base: str):
    if not raw:
        return None
    raw = html_mod.unescape(str(raw)).strip().strip("\"'")
    if not raw:
        return None
    if raw.isdigit():                     # 过滤 <meta content="1200"> 这类尺寸数值
        return None
    low = raw.lower()
    if low.startswith(("data:", "javascript:", "mailto:", "blob:", "about:", "tel:", "#")):
        return None
    if " " in raw:
        raw = raw.split(" ")[0]
    try:
        joined = up.urljoin(base, raw)
        parts = up.urlsplit(joined)
    except Exception:
        return None
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    if parts.username or parts.password:
        return None
    return up.urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


URL_IN_TEXT_RE = re.compile(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+")
DOMAIN_IN_TEXT_RE = re.compile(
    r"(?i)(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?::\d+)?"
    r"(?:/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?"
)


def extract_url_from_text(text: str) -> str:
    """从“标题 + 链接”的整段分享文字中提取真正的网址。"""
    value = str(text or "").strip()
    if not value:
        return ""

    def clean(candidate: str) -> str:
        candidate = candidate.strip()
        while candidate and candidate[-1] in ".,;:!?)]}'\"…":
            candidate = candidate[:-1]
        return candidate

    for match in URL_IN_TEXT_RE.finditer(value):
        candidate = clean(match.group(0))
        rest = candidate.split("://", 1)[-1]
        if rest and ("." in rest or rest.startswith("localhost")):
            return candidate
    for match in DOMAIN_IN_TEXT_RE.finditer(value):
        candidate = clean(match.group(0))
        if "." in candidate:
            return "https://" + candidate
    if " " not in value and "." in value and \
            re.fullmatch(r"[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+", value):
        return "https://" + value
    return ""


def parse_srcset(value) -> list:
    urls = []
    for piece in str(value).split(","):
        piece = piece.strip()
        if piece:
            urls.append(piece.split(" ")[0])
    return urls


def guess_name(url: str, kind: str, index: int) -> str:
    try:
        name = up.unquote(os.path.basename(up.urlparse(url).path))
    except Exception:
        name = ""
    name = INVALID_NAME_RE.sub("_", name).strip(" ._")
    ext = url_ext(url)
    if not name or "." not in name:
        stem = name or f"{KIND_NAME.get(kind, 'media')}_{index:03d}"
        name = f"{stem}.{ext}" if ext and not stem.lower().endswith("." + ext) else stem
    return name[:120]


def make_session():
    import requests
    session = requests.Session()
    session.headers.update({
        "User-Agent": UA,
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Connection": "keep-alive",
    })
    return session


def safe_request(session, method: str, url: str, **kwargs):
    """校验证书与目标地址，手动跟随有限次数重定向，跨站时清除敏感请求头。"""
    kwargs.setdefault("timeout", (12, 40))
    follow = kwargs.pop("allow_redirects", True)
    headers = dict(kwargs.get("headers") or {})
    kwargs["headers"] = headers
    current = url
    origin_authority = _url_authority(url)
    for _ in range(MAX_REDIRECTS + 1):
        _validate_remote_url(current)
        hop_headers = dict(headers)
        cookie = _mobile_cookie_for(current)
        if cookie and not any(k.lower() == "cookie" for k in hop_headers):
            hop_headers["Cookie"] = cookie
        kwargs["headers"] = hop_headers
        response = session.request(method, current, allow_redirects=False, **kwargs)
        if not follow or response.status_code not in {301, 302, 303, 307, 308}:
            return response
        location = response.headers.get("Location")
        if not location:
            return response
        next_url = up.urljoin(current, location)
        next_authority = _url_authority(next_url)
        response.close()
        if next_authority != origin_authority:
            headers = {
                key: value for key, value in headers.items()
                if key.lower() not in {"cookie", "authorization", "referer"}
            }
            origin_authority = next_authority
        current = next_url
    raise UnsafeURL("重定向次数超过限制")


def read_response_bytes(response, limit: int) -> bytes:
    """按上限流式读取响应体；超过上限立即中止并关闭连接。"""
    try:
        declared = int(response.headers.get("Content-Length") or 0)
    except (TypeError, ValueError):
        declared = 0
    if declared and declared > limit:
        response.close()
        raise RuntimeError(f"响应超过大小上限（{human_size(limit)}）")
    data = bytearray()
    try:
        for chunk in response.iter_content(131072):
            if not chunk:
                continue
            if len(data) + len(chunk) > limit:
                raise RuntimeError(f"响应超过大小上限（{human_size(limit)}）")
            data.extend(chunk)
    finally:
        response.close()
    return bytes(data)


BILI_VIDEO_RE = re.compile(r"/video/(BV[0-9A-Za-z]{10}|av\d+)", re.I)


def clean_text(text) -> str:
    """把标题里的非法文件名字符换成下划线。"""
    text = INVALID_NAME_RE.sub("_", str(text or ""))
    return text.strip(" ._")[:80]


def _json_get(session, url, headers):
    resp = safe_request(session, "GET", url, headers=headers, timeout=(10, 30))
    return resp.json()


def _warm_bilibili_session(session, log):
    """先访问 B 站首页取得 buvid 等基础 Cookie，避免接口被 412 风控拦截。"""
    try:
        resp = safe_request(
            session, "GET", "https://www.bilibili.com/",
            headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
            timeout=(8, 15), stream=True,
        )
        try:
            status = getattr(resp, "status_code", 0)
            if status != 200:
                log(f"  B站会话预热返回 HTTP {status}，继续尝试接口")
        finally:
            resp.close()
    except Exception as exc:
        # 预热只是提高接口成功率，失败时仍保留后续重试机会。
        log(f"  B站会话预热没成功（{type(exc).__name__}），继续尝试接口")


def bilibili_items(session, page_url, base, log, cancel):
    """B 站：网页源码里没有可直接下载的地址（画面和声音是分开的），
    改走官方播放接口取流，下载后用 ffmpeg 合并成一个 mp4。"""
    match = BILI_VIDEO_RE.search(base) or BILI_VIDEO_RE.search(page_url)
    if not match:
        return []
    vid = match.group(1)
    api_headers = {"Referer": "https://www.bilibili.com/", "Origin": "https://www.bilibili.com"}
    query = f"bvid={vid}" if vid.lower().startswith("bv") else f"aid={vid[2:]}"
    _warm_bilibili_session(session, log)
    try:
        info = _json_get(session, f"https://api.bilibili.com/x/web-interface/view?{query}",
                         api_headers)
    except Exception as exc:
        log(f"  B站信息接口没通（{type(exc).__name__}），先只列网页里能找到的内容")
        return []
    if info.get("code") != 0:
        log(f"  B站接口提示：{info.get('message')}（番剧、付费或已下架的内容取不到）")
        return []

    data = info.get("data") or {}
    title = clean_text(data.get("title")) or vid
    pages = data.get("pages") or [{"cid": data.get("cid"), "part": title,
                                   "duration": data.get("duration")}]
    out = []
    for index, page in enumerate(pages[:50], 1):
        if cancel.is_set():
            break
        cid = page.get("cid")
        if not cid:
            continue
        label = title if len(pages) == 1 else f"{title} - P{index} {clean_text(page.get('part'))}"
        try:
            play = _json_get(
                session,
                "https://api.bilibili.com/x/player/playurl"
                f"?{query}&cid={cid}&qn=80&fnver=0&fnval=4048&fourk=1",
                api_headers,
            )
        except Exception as exc:
            log(f"  第 {index} 个分P取流失败（{type(exc).__name__}）")
            continue
        if play.get("code") != 0:
            log(f"  第 {index} 个分P取流失败：{play.get('message')}")
            continue
        play_data = play.get("data") or {}
        dash = play_data.get("dash") or {}
        videos = dash.get("video") or []
        audios = dash.get("audio") or []
        if not videos:                       # 老视频会给整体 mp4
            durl = play_data.get("durl") or []
            if durl:
                item = MediaItem(durl[0].get("url", ""), "video", f"{label}.mp4", "B站视频", base)
                item.extra_headers = api_headers
                item.duration = page.get("duration") or 0
                out.append(item)
            continue

        # 优先 H.264（avc1），手机电视兼容性最好；其次挑码率最高的
        def rank(stream):
            codecs = (stream.get("codecs") or "").lower()
            return (0 if codecs.startswith("avc") else 1, -int(stream.get("bandwidth") or 0))

        best_video = sorted(videos, key=rank)[0]
        best_audio = max(audios, key=lambda s: int(s.get("bandwidth") or 0)) if audios else None
        video_url = best_video.get("baseUrl") or best_video.get("base_url") or ""
        audio_url = (best_audio or {}).get("baseUrl") or (best_audio or {}).get("base_url") or ""
        if not video_url:
            continue
        item = MediaItem(video_url, "video", f"{label}.mp4",
                         "B站视频（自动合并画面与声音）", base)
        item.extra_headers = api_headers
        item.audio_url = audio_url
        item.duration = page.get("duration") or data.get("duration") or 0
        out.append(item)
        if audio_url:                        # 顺便提供“只要声音”的选项
            sound = MediaItem(audio_url, "audio", f"{label}.mp3", "B站声音（转 mp3）", base)
            sound.extra_headers = api_headers
            sound.duration = item.duration
            out.append(sound)
    if out:
        log(f"  已通过 B站官方接口找到 {len(out)} 个下载项（含视频合并项与纯音频项）")
    return out


def netease_items(session, page_url, base, log, cancel):
    """网易云音乐：网页里只有播放器框架，音频地址要问官方接口。"""
    text = f"{page_url} {base}"
    if "music.163.com" not in text or "song" not in text:
        return []
    match = re.search(r"[?&#/]id=(\d+)", page_url) or re.search(r"[?&#/]id=(\d+)", base)
    if not match:
        return []
    song_id = match.group(1)
    headers = {"Referer": "https://music.163.com/", "Cookie": "os=pc; appver=2.9.7"}
    try:
        payload = _json_get(
            session,
            "https://music.163.com/api/song/enhance/player/url"
            f"?ids=%5B{song_id}%5D&br=320000",
            headers,
        )
    except Exception as exc:
        log(f"  网易云接口没通（{type(exc).__name__}）")
        return []
    entries = payload.get("data") or []
    entry = entries[0] if entries else {}
    if not entry.get("url"):
        code = entry.get("code")
        log(f"  这首歌网易云没有给出音频地址（返回码 {code}）："
            "一般是会员专享、版权受限或需要登录，换一首免费歌曲就能下。")
        return []
    name = ""
    duration = 0
    try:
        detail = _json_get(session,
                           f"https://music.163.com/api/song/detail/?ids=%5B{song_id}%5D", headers)
        songs = detail.get("songs") or []
        if songs:
            artists = "、".join(a.get("name", "") for a in (songs[0].get("artists") or []))
            name = songs[0].get("name", "")
            if artists:
                name = f"{name} - {artists}"
            duration = round(int(songs[0].get("duration") or 0) / 1000.0)
    except Exception:
        pass
    item = MediaItem(entry["url"], "audio", f"{clean_text(name) or '网易云音乐_' + song_id}.mp3",
                     "网易云音乐直链", base)
    item.extra_headers = {"Referer": "https://music.163.com/"}
    item.size = int(entry.get("size") or 0) or None
    item.duration = duration
    log("  已从网易云官方接口取到音频直链（地址约 20 分钟内有效，建议马上下载）")
    return [item]


def extra_site_items(session, page_url, base, log, cancel, browser=None, existing=None):
    """站点专用处理 + 通用解析引擎兜底。"""
    items = []
    try:
        if "bilibili.com" in base or "bilibili.com" in page_url:
            items += bilibili_items(session, page_url, base, log, cancel)
        elif "music.163.com" in base or "music.163.com" in page_url:
            items += netease_items(session, page_url, base, log, cancel)
        elif "kuwo.cn" in base or "kuwo.cn" in page_url:
            items += kuwo_items(session, page_url, base, log, cancel)
        elif "kugou.com" in base or "kugou.com" in page_url:
            items += kugou_items(session, page_url, base, log, cancel, browser)
    except Exception as exc:
        log(f"  站点专用解析出错：{type(exc).__name__}: {exc}")
    if items:                       # 专用解析已经拿到内容，就不用再跑通用解析了
        return items
    if not ytdlp_module():
        return []
    kinds = {item.kind for item in (existing or [])}
    if browser or is_known_platform(page_url) or is_known_platform(base) or not kinds:
        return ytdlp_list(session, page_url, log, cancel, browser=browser)
    return []


def kuwo_items(session, page_url, base, log, cancel):
    """酷我音乐：用它的公开取流接口拿到 mp3 直链。"""
    match = (re.search(r"/play_detail/(\d+)", base) or re.search(r"/yinyue/(\d+)", base)
             or re.search(r"rid=MUSIC_(\d+)", page_url) or re.search(r"/(\d{5,})(?:[/?]|$)", base))
    if not match:
        return []
    rid = match.group(1)
    title = ""
    try:
        page = safe_request(session, "GET", f"https://www.kuwo.cn/play_detail/{rid}",
                            timeout=(10, 25))
        found = re.search(r"<title>(.*?)</title>", page.text, re.S)
        if found:
            title = clean_text(re.sub(r"[-_].*$", "", found.group(1)).strip())
    except Exception:
        pass
    url = ("https://antiserver.kuwo.cn/anti.s?type=convert_url3"
           f"&rid={rid}&format=mp3&response=url")
    try:
        resp = safe_request(session, "GET", url, timeout=(10, 25),
                            headers={"Referer": f"https://www.kuwo.cn/play_detail/{rid}"})
        payload = resp.json()
        play_url = payload.get("url") or ""
    except Exception:
        play_url = ""
    if not play_url:
        log("  酷我这首歌曲没有给出音频地址（可能是会员/版权限制）。")
        return []
    item = MediaItem(play_url, "audio", f"{title or '酷我音乐_' + rid}.mp3", "酷我音乐直链", base)
    item.extra_headers = {"Referer": "https://www.kuwo.cn/"}
    log("  已从酷我接口取到音频直链")
    return [item]


# --------------------------------------------------------------------------- #
# 酷狗音乐：网页播放器用的是带签名的接口，必须带上浏览器里的登录状态
# --------------------------------------------------------------------------- #
KUGOU_SALT = "NVPh5oo715z5DIWAeQlhMDsWXXQV4hwt"
KUGOU_HASH_RE = re.compile(r"([0-9a-fA-F]{32})")


def browser_cookie_dict(browser, log, target_domain="kugou.com"):
    """读取浏览器 Cookie，并只保留目标站点域匹配的条目。"""
    yt_dlp = ytdlp_module()
    if not yt_dlp or not browser:
        return {}
    target_domain = target_domain.lower().lstrip(".")
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True,
                               "cookiesfrombrowser": (browser,),
                               "logger": _YtdlpLogger(log)}) as ydl:
            jar = ydl.cookiejar
            result = {}
            for cookie in jar:
                domain = (cookie.domain or "").lower().lstrip(".")
                if cookie.value and (
                        domain == target_domain or domain.endswith("." + target_domain)):
                    result[cookie.name] = cookie.value
            return result
    except Exception as exc:
        log(f"  读取浏览器登录信息失败（{type(exc).__name__}）："
            "浏览器可能正在运行，退出浏览器后再试一次")
        return {}


def kugou_signature(params: dict) -> str:
    text = KUGOU_SALT + "".join(f"{key}={params[key]}" for key in sorted(params)) + KUGOU_SALT
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def cookie_header_dict(header: str) -> dict:
    result = {}
    for part in str(header or "").split(";"):
        if "=" in part:
            key, value = part.split("=", 1)
            key = key.strip()
            if key:
                result[key] = value.strip()
    return result


def kugou_ids_from_url(page_url: str, base: str) -> dict:
    """从几种酷狗链接里取出歌曲编号。

    常见形式：
        https://www.kugou.com/song/#fvk2v39d            （新版：片段就是歌曲编号）
        https://www.kugou.com/song/#hash=xxx&album_id=1  （旧版播放页）
        https://www.kugou.com/mixsong/fvk2v39d.html      （网页版歌曲页）
    """
    text = f"{page_url} {base}"
    info = {"hash": "", "album_id": "", "encode_album_audio_id": ""}
    found = re.search(r"hash=([0-9a-fA-F]{32})", text)
    if found:
        info["hash"] = found.group(1).lower()
    found = re.search(r"album_id=(\d+)", text)
    if found:
        info["album_id"] = found.group(1)
    found = re.search(r"/mixsong/([0-9A-Za-z]{6,24})\.html", text)
    if found:
        info["encode_album_audio_id"] = found.group(1)
    if not info["encode_album_audio_id"]:
        fragment = up.urlparse(page_url).fragment
        for token in re.split(r"[?&#/=&]+", fragment):
            if re.fullmatch(r"[0-9A-Za-z]{6,24}", token or "") and \
                    not re.fullmatch(r"[0-9a-fA-F]{32}", token):
                info["encode_album_audio_id"] = token
                break
    return info


def kugou_song_info(session, page_url: str, base: str, log) -> dict:
    """读取酷狗歌曲页里的歌曲信息（歌名、hash、专辑号）。"""
    info = kugou_ids_from_url(page_url, base)
    pages = []
    if info["encode_album_audio_id"]:
        pages.append(f"https://www.kugou.com/mixsong/"
                     f"{info['encode_album_audio_id']}.html")
    if base:
        pages.append(base)
    for url in pages:
        try:
            text = safe_request(session, "GET", url, timeout=(10, 25),
                                headers={"Referer": "https://www.kugou.com/"}).text
        except Exception:
            continue
        data = None
        found = re.search(r"dataFromSmarty\s*=\s*(\[.*?\])\s*[;,\n]", text, re.S)
        if found:
            try:
                parsed = json.loads(found.group(1))
                if isinstance(parsed, list) and parsed:
                    data = parsed[0]
            except Exception:
                data = None
        if not isinstance(data, dict):
            data = {}
            for key, pattern in (
                    ("hash", r'"hash"\s*:\s*"([0-9a-fA-F]{32})"'),
                    ("album_id", r'"album_id"\s*:\s*"?(\d+)"?'),
                    ("audio_name", r'"audio_name"\s*:\s*"([^"]+)"'),
                    ("encode_album_audio_id",
                     r'"encode_album_audio_id"\s*:\s*"([0-9A-Za-z]{6,24})"')):
                match = re.search(pattern, text)
                if match:
                    data[key] = match.group(1)
        for key in ("hash", "album_id", "audio_name", "encode_album_audio_id"):
            if data.get(key) and not info.get(key):
                info[key] = data[key]
        if info.get("hash") or info.get("encode_album_audio_id"):
            break
    return info


def kugou_items(session, page_url, base, log, cancel, browser=None):
    """酷狗音乐：用网页播放器同样的签名接口取音频直链。"""
    if "kugou.com" not in f"{page_url} {base}":
        return []
    info = kugou_song_info(session, page_url, base, log)
    khash = str(info.get("hash") or "")
    album_id = str(info.get("album_id") or "")
    slug = str(info.get("encode_album_audio_id") or "")
    song_title = str(info.get("audio_name") or info.get("song_name") or "")
    if khash or slug or song_title:
        log(f"  已识别歌曲：{song_title or ('编号 ' + (slug or khash[:8]))}")
    if not khash and not album_id and not slug:
        log("  酷狗这个页面里找不到歌曲编号：请先在酷狗网页里打开那首歌"
            "（地址形如 https://www.kugou.com/song/#编号），再复制地址过来。")
        return []

    cookies = browser_cookie_dict(browser, log, "kugou.com") if browser else {}
    if not cookies and os.environ.get("MG_MOBILE") == "1":
        origin = os.environ.get("MG_COOKIE_ORIGIN_HOST", "").lower()
        if origin and _site_root(origin) == "kugou.com":
            cookies = cookie_header_dict(os.environ.get("MG_COOKIE_HEADER", ""))
    if cookies:
        log(f"  已读取浏览器登录信息（共 {len(cookies)} 项；"
            f"kg_mid {'有' if cookies.get('kg_mid') else '无'}、"
            f"token {'有' if (cookies.get('token') or cookies.get('kg_music_token')) else '无'}）")
    mid = cookies.get("kg_mid") or "".join(random.choices("0123456789abcdef", k=32))
    dfid = cookies.get("kg_dfid") or cookies.get("kg_dfid2") or \
        "".join(random.choices("0123456789abcdef", k=22))
    token = cookies.get("token") or cookies.get("kg_music_token") or ""
    userid = cookies.get("userid") or cookies.get("kugouid") or "0"
    cookie_header = "; ".join(f"{key}={value}" for key, value in cookies.items())

    headers = {"Referer": "https://www.kugou.com/", "User-Agent": UA}
    if cookie_header:
        headers["Cookie"] = cookie_header

    params = {
        "appid": "1014", "clienttime": str(int(time.time() * 1000)), "clientver": "20000",
        "dfid": dfid, "mid": mid, "platid": "4", "srcappid": "2919",
        "token": token, "userid": userid, "uuid": mid,
    }
    if slug:
        params["encode_album_audio_id"] = slug
    elif album_id:
        params["encode_album_audio_id"] = album_id
    params["signature"] = kugou_signature(params)

    data = {}
    err_code = None
    try:
        resp = safe_request(session, "GET", "https://wwwapi.kugou.com/play/songinfo",
                            params=params, headers=headers, timeout=(10, 25))
        payload = resp.json()
        data = payload.get("data") or {}
        err_code = payload.get("err_code") or payload.get("error_code")
    except Exception as exc:
        log(f"  酷狗接口访问失败（{type(exc).__name__}）")

    play_url = data.get("play_url") or ""
    if not play_url and khash:                    # 再试网页播放器用的老接口
        try:
            resp = safe_request(
                session, "GET", "https://wwwapi.kugou.com/yy/index.php",
                params={"r": "play/getdata", "hash": khash,
                        "album_id": album_id or "0", "mid": mid, "dfid": dfid,
                        "platid": "4", "_": str(int(time.time() * 1000))},
                headers=headers, timeout=(10, 25))
            payload = resp.json()
            data = payload.get("data") or {}
            err_code = payload.get("err_code") or err_code
            play_url = data.get("play_url") or ""
        except Exception:
            pass

    if not play_url and khash:                    # 第三招：手机版接口
        try:
            resp = safe_request(session, "GET", "https://m.kugou.com/app/i/getSongInfo.php",
                                params={"cmd": "playInfo", "hash": khash, "from": "mkugou"},
                                headers=headers, timeout=(10, 25))
            data = resp.json()
            play_url = data.get("url") or ""
            if not play_url:
                err_code = data.get("errcode") or err_code
        except Exception:
            pass

    if not play_url:
        if not browser:
            if os.environ.get("MG_MOBILE") == "1":
                log(f"  酷狗没有给出音频地址（返回码 {err_code}）。可以打开右上角“设置”，"
                    "用“打开登录页面”登录酷狗并保存 Cookie 后重新识别；"
                    "如果还是不行，多半是这首歌属于会员 / 版权受限。")
            else:
                log(f"  酷狗没有给出音频地址（返回码 {err_code}）。可以试试在上方勾选"
                    "“使用浏览器登录信息（需登录的站点）”并选你登录酷狗用的浏览器，"
                    "再重新扫描；如果还是不行，多半是这首歌属于会员 / 版权受限。")
        else:
            log(f"  酷狗接口没有给出音频地址（返回码 {err_code}；"
                f"已带登录信息 {len(cookies)} 项，其中 kg_mid "
                f"{'有' if cookies.get('kg_mid') else '无'}、token "
                f"{'有' if (cookies.get('token') or cookies.get('kg_music_token')) else '无'}）。"
                "可能是会员 / 版权受限歌曲，也可能这个浏览器还没登录酷狗；"
                "可以换成网页里能直接播放的免费歌曲再试。")
        return []

    name = (song_title or data.get("audio_name") or data.get("song_name")
            or data.get("songName") or data.get("fileName") or "")
    if not name:
        author = data.get("author_name") or ""
        song = data.get("song_name") or data.get("songName") or ""
        name = f"{author} - {song}".strip(" -") or f"酷狗音乐_{khash[:8]}"
    item = MediaItem(play_url, "audio", f"{clean_text(name)}.mp3", "酷狗音乐直链", base)
    item.extra_headers = {"Referer": "https://www.kugou.com/"}
    try:
        item.size = int(data.get("file_size") or data.get("fileSize") or 0) or None
    except (TypeError, ValueError):
        item.size = None
    log("  已从酷狗接口取到音频直链，下载后会保存为 mp3")
    return [item]


# --------------------------------------------------------------------------- #
# 通用解析引擎（yt-dlp）：覆盖 YouTube、Instagram、X、抖音、优酷、爱奇艺、
# 腾讯视频、QQ音乐、微博等上千个网站
# --------------------------------------------------------------------------- #
PLATFORM_HINTS = (
    "youtube.com", "youtu.be", "instagram.com", "twitter.com", "x.com", "tiktok.com",
    "douyin.com", "iesdouyin.com", "bilibili.com", "b23.tv", "youku.com", "iqiyi.com",
    "v.qq.com", "weibo.com", "weibo.cn", "y.qq.com", "kugou.com", "kuwo.cn",
    "music.migu.cn", "facebook.com", "fb.watch", "twitch.tv", "vimeo.com",
    "dailymotion.com", "ximalaya.com", "acfun.cn", "huya.com", "douyu.com",
    "sohu.com", "ixigua.com", "xiaohongshu.com", "pipix.com", "meipai.com",
    "twitter.com", "soundcloud.com", "mixcloud.com", "ted.com", "imdb.com",
)
AUDIO_ONLY_EXTRACTORS = ("qqmusic", "netease", "soundcloud", "ximalaya", "audio",
                         "song", "music", "podcast", "mixcloud", "deezer")


def is_known_platform(url: str) -> bool:
    low = (url or "").lower()
    return any(hint in low for hint in PLATFORM_HINTS)


def ytdlp_module():
    try:
        import yt_dlp
        return yt_dlp
    except Exception:
        return None


def write_netscape_header_file(cookie_header: str, origin_host: str) -> str:
    """把手填 Cookie 写成只作用于站点根域的临时文件。"""
    root = _site_root(origin_host)
    if not root or not cookie_header.strip():
        return ""
    fd, path = tempfile.mkstemp(prefix="mgck_", suffix=".cookies.txt")
    os.close(fd)
    rows = ["# Netscape HTTP Cookie File"]
    for part in cookie_header.split(";"):
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        name, value = name.strip(), value.strip()
        if name and "\t" not in name and "\n" not in name:
            rows.append(f".{root}\tTRUE\t/\tTRUE\t0\t{name}\t{value}")
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(rows) + "\n")
        os.chmod(path, 0o600)
        return path if len(rows) > 1 else ""
    except Exception:
        return ""


def apply_mobile_ytdlp_cookie(opts: dict, url: str) -> None:
    """手机端手填 Cookie 通过域限定文件交给 yt-dlp，不放进全局请求头。"""
    if opts.get("cookiesfrombrowser") or opts.get("cookiefile"):
        return
    cookie = os.environ.get("MG_COOKIE_HEADER", "").strip()
    origin = os.environ.get("MG_COOKIE_ORIGIN_HOST", "").strip().lower()
    if cookie and origin:
        path = write_netscape_header_file(cookie, origin)
        if path:
            opts["cookiefile"] = path


class _YtdlpLogger:
    def __init__(self, log):
        self.log = log

    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        text = str(msg or "").strip().replace("\n", " ")
        if text and not text.lower().startswith("error: [generic]"):
            self.log("  " + friendly_ytdlp_error(text))


def write_netscape_cookies(session, path: str, target_host: str = "") -> bool:
    """把目标站点会话 Cookie 写成 Netscape 格式。"""
    target_host = (target_host or "").lower().split(":", 1)[0]
    rows = []
    for cookie in session.cookies:
        domain = cookie.domain or ""
        bare = domain.lower().lstrip(".")
        if target_host and not (
                bare == target_host or bare.endswith("." + target_host)
                or target_host.endswith("." + bare)):
            continue
        if not domain.startswith(".") and "." in domain:
            domain = "." + domain
        rows.append("\t".join([
            domain,
            "TRUE" if domain.startswith(".") else "FALSE",
            cookie.path or "/",
            "TRUE" if cookie.secure else "FALSE",
            str(int(cookie.expires or 0)),
            cookie.name,
            cookie.value or "",
        ]))
    if not rows:
        return False
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("# Netscape HTTP Cookie File\n")
            handle.write("\n".join(rows) + "\n")
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return True
    except Exception:
        return False


def prepare_ytdlp_cookies(session, url: str, browser):
    """抖音等站点要求新鲜 Cookie：生成随机临时文件，用后删除。"""
    if browser:
        return None                     # 已经要用浏览器登录信息了
    host = (up.urlparse(url).hostname or "").lower()
    if "douyin" not in host:
        return None
    try:
        response = safe_request(session, "GET", "https://www.douyin.com/", timeout=15)
        response.close()
    except Exception:
        return None
    fd, path = tempfile.mkstemp(prefix="mgdl_", suffix=".cookies.txt")
    os.close(fd)
    return path if write_netscape_cookies(session, path, host) else None


def friendly_ytdlp_error(exc) -> str:
    text = str(exc or "").replace("\n", " ")
    text = re.sub(r"^ERROR:\s*", "", text)
    text = re.sub(r";?\s*please report this issue.*$", "", text, flags=re.I)
    text = re.sub(r"\s*Confirm you are on the latest version.*$", "", text, flags=re.I)
    low = text.lower()
    hint = ""
    if "cookie" in low or "sign in" in low or "login" in low or "account" in low:
        if os.environ.get("MG_MOBILE") == "1":
            hint = "（该网站需要登录信息：可以在“设置”里用应用内登录页登录后重试）"
        else:
            hint = "（该网站需要登录信息：可以勾选“使用浏览器登录信息”再试）"
    elif "unsupported url" in low or "no video formats" in low:
        hint = "（这个页面通用解析器识别不了，可试试直接粘贴视频 / 音频的播放页地址）"
    elif "timed out" in low or "connection" in low or "resolve" in low:
        hint = "（网络连不上该网站；国外站点通常需要代理/VPN）"
    elif "geo" in low or "not available in your" in low:
        hint = "（该内容在你所在地区不可用）"
    return (text.strip()[:200] or "未知原因") + hint


def ytdlp_entry_items(entry: dict, fallback_url: str, browser=None) -> list:
    page = entry.get("webpage_url") or entry.get("url") or fallback_url
    if not str(page).startswith("http"):
        return []
    title = clean_text(entry.get("title")) or clean_text(entry.get("id")) or "未命名"
    extractor = entry.get("extractor_key") or entry.get("extractor") or "通用解析"
    try:
        duration = int(entry.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    thumb = entry.get("thumbnail") or ""
    if not thumb:
        thumbs = entry.get("thumbnails") or []
        for candidate in reversed(thumbs):
            if candidate.get("url"):
                thumb = candidate["url"]
                break
    key = str(extractor).lower()
    video_like = any(word in key for word in (
        "video", "mv", "tv", "reel", "clip", "douyin", "tiktok", "instagram",
        "youtube", "bilibili", "youku", "iqiyi", "vqq", "weibo", "facebook"))
    audio_like = any(word in key for word in AUDIO_ONLY_EXTRACTORS)

    def build(kind, ext, note):
        item = MediaItem(page, kind, f"{title}{ext}", note, page)
        item.engine = "ytdlp"
        item.duration = duration
        item.thumb_url = thumb
        item.browser = browser
        return item

    if video_like or not audio_like:
        return [build("video", ".mp4", f"{extractor}｜视频（含声音）"),
                build("audio", ".mp3", f"{extractor}｜音频（转 mp3）")]
    return [build("audio", ".mp3", f"{extractor}｜音频（转 mp3）")]


def ytdlp_list(session, url: str, log, cancel, browser=None, limit: int = 40) -> list:
    """用通用解析引擎列出可下载的内容。"""
    try:
        _validate_remote_url(url)
    except UnsafeURL as exc:
        log(f"  地址被安全策略拒绝：{exc}")
        return []
    yt_dlp = ytdlp_module()
    if yt_dlp is None:
        log("  通用解析引擎不可用")
        return []
    ensure_ffmpeg_on_path(find_ffmpeg())
    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True,
        "skip_download": True, "max_filesize": MAX_DOWNLOAD_BYTES,
        "extract_flat": "in_playlist", "ignoreerrors": True,
        "socket_timeout": 30, "retries": 2, "extractor_retries": 1,
        "noplaylist": False, "playlistend": limit + 1,
        "logger": _YtdlpLogger(log),
        "cachedir": os.path.join(tempfile.gettempdir(), "网址媒体下载器缓存"),
        "geo_bypass": True,
    }
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    else:
        apply_mobile_ytdlp_cookie(opts, url)
        if not opts.get("cookiefile"):
            cookie_file = prepare_ytdlp_cookies(session, url, browser)
            if cookie_file:
                opts["cookiefile"] = cookie_file
    cookie_file = opts.get("cookiefile")
    log("  正在用通用解析引擎识别这个网站…")
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        log(f"  通用解析没成功：{friendly_ytdlp_error(exc)}")
        return []
    finally:
        if cookie_file:
            try:
                os.remove(cookie_file)
            except OSError:
                pass
    if cancel.is_set() or not info:
        log("  通用解析没有拿到内容，可参考上面的提示")
        return []
    entries = info.get("entries")
    entries = [e for e in (entries if entries is not None else [info]) if e]
    if not entries:
        log("  通用解析没有识别到可下载的内容")
        return []
    if len(entries) > limit:
        log(f"  内容较多，先列出前 {limit} 个")
        entries = entries[:limit]
    items = []
    for entry in entries:
        items.extend(ytdlp_entry_items(entry, url, browser))
    if items:
        log(f"  通用解析共找到 {len(items)} 项（视频与纯音频都有）")
    return items


def unique_stem(folder: str, stem: str) -> str:
    """避免覆盖已存在的同名文件。"""
    candidate = stem
    index = 1
    while any(os.path.exists(os.path.join(folder, f"{candidate}{ext}"))
              for ext in (".mp4", ".mp3", ".jpg", ".mkv", ".m4a", ".webm",
                          ".part", ".mp4.part")):
        candidate = f"{stem}({index})"
        index += 1
    return candidate


def ensure_ffmpeg_on_path(ffmpeg) -> None:
    """通用解析引擎有一段逻辑只从 PATH 里找 ffmpeg，这里把内置的加进去。"""
    if not ffmpeg:
        return
    folder = os.path.dirname(os.path.abspath(ffmpeg))
    current = os.environ.get("PATH", "")
    if folder and folder not in current.split(os.pathsep):
        os.environ["PATH"] = folder + os.pathsep + current


def ytdlp_download(item: MediaItem, folder: str, ffmpeg, cancel, log, progress,
                   browser=None) -> str:
    """用通用解析引擎下载，并交给内置 ffmpeg 转成 mp4 / mp3。"""
    _validate_remote_url(item.url)
    yt_dlp = ytdlp_module()
    if yt_dlp is None:
        raise RuntimeError("通用解析引擎不可用")
    ensure_ffmpeg_on_path(ffmpeg)
    stem = unique_stem(folder, safe_stem(item.name, "媒体"))
    before_files = set(os.listdir(folder))
    preserve = preserve_original_enabled()
    target_ext = ".mp3" if item.kind == "audio" else ".mp4"

    def hook(status):
        if cancel.is_set():
            raise Cancelled()
        if status.get("status") == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            got = status.get("downloaded_bytes") or 0
            progress(got, total)
        elif status.get("status") == "finished":
            progress(1, 1)

    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True,
        "ignoreerrors": False, "max_filesize": MAX_DOWNLOAD_BYTES,
        "socket_timeout": 30, "retries": 3, "extractor_retries": 2,
        "noplaylist": True, "overwrites": True, "continuedl": True,
        "outtmpl": os.path.join(folder, stem + ".%(ext)s"),
        "progress_hooks": [hook],
        "logger": _YtdlpLogger(log),
        "postprocessor_hooks": [hook],
        "cachedir": os.path.join(tempfile.gettempdir(), "网址媒体下载器缓存"),
    }
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    else:
        apply_mobile_ytdlp_cookie(opts, item.url)
    cookie_file = opts.get("cookiefile")
    if item.kind == "video":
        opts["format"] = "bv*+ba/b"
        if preserve:
            opts["merge_output_format"] = "mkv"
        else:
            opts.update({
                "merge_output_format": "mp4",
                "postprocessors": [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
            })
    else:
        opts["format"] = "bestaudio/best"
        if not preserve:
            opts["postprocessors"] = [{"key": "FFmpegExtractAudio",
                                       "preferredcodec": "mp3",
                                       "preferredquality": "192"}]
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([item.url])
    except Cancelled:
        raise
    except Exception as exc:
        if cancel.is_set():
            raise Cancelled()
        raise RuntimeError(friendly_ytdlp_error(exc))
    finally:
        if cookie_file:
            try:
                os.remove(cookie_file)
            except OSError:
                pass

    for candidate in (stem + target_ext, stem + ".mp4", stem + ".mp3",
                      stem + ".mkv", stem + ".m4a", stem + ".webm", stem + ".mp4.mp4"):
        path = os.path.join(folder, candidate)
        if (os.path.basename(path) not in before_files and os.path.exists(path)
                and not path.endswith(".part") and os.path.getsize(path) > 1024):
            return path
    created = []
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        if (name not in before_files and name.startswith(stem)
                and not name.endswith(".part") and os.path.isfile(path)
                and os.path.getsize(path) > 1024):
            created.append(path)
    if created:
        return max(created, key=os.path.getmtime)
    raise RuntimeError("下载完成但没找到本次生成的文件")


def scan_page(session, page_url: str, scan_css: bool, log, cancel, original_url=None,
              browser=None):
    """抓取网页并解析出所有媒体文件，返回 (文件列表, 实际页面地址)。"""
    from bs4 import BeautifulSoup

    log(f"正在打开网页：{short_url(page_url)}")
    page = ""
    base = page_url
    resp = None
    try:
        resp = safe_request(session, "GET", page_url,
                            headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
                            stream=True)
        base = resp.url or page_url
        resp.raise_for_status()
        if not resp.encoding or resp.encoding.lower() in ("iso-8859-1", "ascii"):
            resp.encoding = resp.apparent_encoding or resp.encoding
        raw_page = read_response_bytes(resp, MAX_PAGE_BYTES)
        page = raw_page.decode(resp.encoding or "utf-8", errors="replace")
    except Exception as exc:
        # 短链跳转后的站点可能拒绝普通网页请求（例如 B 站 412）。
        # 此时仍保留跳转后的地址，继续走站点专用接口 / 通用解析引擎。
        response = getattr(exc, "response", None)
        final_url = getattr(response, "url", None)
        if final_url:
            base = final_url
        detail = str(exc).replace("\n", " ")[:90]
        log(f"  网页直接打开没成功（{type(exc).__name__}: {detail}），继续尝试专用解析和通用引擎…")
    finally:
        if resp is not None:
            resp.close()
    if cancel.is_set():
        raise Cancelled()

    try:
        soup = BeautifulSoup(page, "lxml")
    except Exception:
        soup = BeautifulSoup(page, "html.parser")

    found = {}
    page_norm = normalize_url(base, base)

    def add(raw, hint=None, note="", need_ext=False):
        if len(found) >= MAX_MEDIA_ITEMS:
            return
        raw_text = str(raw or "").strip()
        url = normalize_url(raw_text, base)
        if not url or url == page_norm:
            return
        ext = url_ext(url)
        if need_ext and ext not in ALL_EXT:
            return
        if hint and not ext:
            # 没有扩展名时，只有本身就是个网址写法的才收，避免把网页文字当成媒体文件
            low = raw_text.lower()
            if not low.startswith(("http://", "https://", "//", "/", "./", "../")):
                return
        kind = classify_url(url, hint)
        if not kind:
            return
        if url in found:
            if note and not found[url].note:
                found[url].note = note
            return
        found[url] = MediaItem(url, kind, guess_name(url, kind, len(found) + 1), note, base)

    # 1) <img> 及其各种懒加载属性
    for tag in soup.find_all("img"):
        for attr in ("src", "data-src", "data-original", "data-lazy-src", "data-lazy",
                     "data-echo", "data-url", "data-image", "data-actualsrc", "data-original-src"):
            add(tag.get(attr), "image", "网页图片")
        for attr in ("srcset", "data-srcset", "data-lazy-srcset"):
            value = tag.get(attr)
            if value:
                for candidate in parse_srcset(value):
                    add(candidate, "image", "网页图片")

    # 2) <picture>/<video>/<audio> 中的 <source>
    for tag in soup.find_all("source"):
        type_attr = (tag.get("type") or "").lower()
        hint = None
        if "video" in type_attr:
            hint = "video"
        elif "audio" in type_attr:
            hint = "audio"
        elif "image" in type_attr:
            hint = "image"
        for attr in ("src", "data-src"):
            add(tag.get(attr), hint, "网页媒体")
        for attr in ("srcset", "data-srcset"):
            value = tag.get(attr)
            if value:
                for candidate in parse_srcset(value):
                    add(candidate, hint, "网页媒体")

    # 3) 视频 / 音频 / 播放器标签
    for tagname, hint, note in (("video", "video", "网页视频"),
                                ("audio", "audio", "网页音频"),
                                ("embed", None, "嵌入媒体"),
                                ("object", None, "嵌入媒体")):
        for tag in soup.find_all(tagname):
            for attr in ("src", "data-src", "data-url", "data-original", "poster"):
                if attr == "poster":
                    add(tag.get(attr), "image", "视频封面")
                else:
                    add(tag.get(attr), hint, note)
            for sub in tag.find_all("source"):
                add(sub.get("src"), hint, note)

    # 4) 普通链接、预加载、分享用 meta
    for tag in soup.find_all("a"):
        add(tag.get("href"), None, "页面链接")
    for tag in soup.find_all("link"):
        rel = " ".join(tag.get("rel") or []).lower()
        as_attr = (tag.get("as") or "").lower()
        hint = {"image": "image", "video": "video", "audio": "audio"}.get(as_attr)
        add(tag.get("href"), hint, "预加载" if ("preload" in rel or "prefetch" in rel) else "页面资源")
    # 只认少数几个真正指向文件的分享标签（og:video:tag / og:video:type 这类不是地址）
    META_IMAGE = {"og:image", "og:image:url", "og:image:secure_url", "twitter:image",
                  "twitter:image:src", "image", "image_src", "thumbnailurl"}
    META_VIDEO = {"og:video", "og:video:url", "og:video:secure_url", "twitter:player:stream"}
    META_AUDIO = {"og:audio", "og:audio:url", "og:audio:secure_url"}
    for tag in soup.find_all("meta"):
        key = (tag.get("property") or tag.get("name") or "").strip().lower()
        content = tag.get("content")
        if not content or not key:
            continue
        if key in META_IMAGE:
            add(content, "image", "分享图")
        elif key in META_VIDEO:
            add(content, "video", "分享视频", need_ext=True)
        elif key in META_AUDIO:
            add(content, "audio", "分享音频", need_ext=True)

    # 5) 内联样式与 <style> 中的背景图
    css_chunks = [tag.get_text(" ", strip=False) or "" for tag in soup.find_all("style")]
    css_chunks += [tag["style"] for tag in soup.find_all(style=True)]
    for chunk in css_chunks:
        for raw in CSS_URL_RE.findall(chunk):
            add(raw[1] if isinstance(raw, tuple) else raw, "image", "样式图片")

    # 6) 页面源码里的媒体直链（很多网站的图片 / 视频藏在 JSON 数据中）
    for raw in RAW_URL_RE.findall(page):
        add(raw, None, "页面源码")
    for raw in REL_URL_RE.findall(page):
        add(raw, None, "页面源码")

    # 7) 外部样式表（可选）
    if scan_css and not cancel.is_set():
        css_links = []
        for tag in soup.find_all("link"):
            rel = " ".join(tag.get("rel") or []).lower()
            if "stylesheet" in rel and tag.get("href"):
                url = normalize_url(tag["href"], base)
                if url and url not in css_links:
                    css_links.append(url)
        for url in css_links[:12]:
            if cancel.is_set():
                break
            try:
                log(f"  顺便扫描样式表：{short_url(url, 60)}")
                css_resp = safe_request(session, "GET", url, timeout=(8, 25), stream=True)
                try:
                    if css_resp.status_code == 200:
                        raw_css = read_response_bytes(css_resp, MAX_CSS_BYTES)
                        css_text = raw_css.decode(css_resp.encoding or "utf-8", errors="replace")
                    else:
                        css_text = ""
                finally:
                    css_resp.close()
                if css_text:
                    for raw in CSS_URL_RE.findall(css_text):
                        add(raw[1] if isinstance(raw, tuple) else raw, "image", "样式表图片")
            except Exception as exc:
                log(f"  样式表跳过（{type(exc).__name__}）")

    items = list(found.values())
    for item in items:
        item.page = base
    if cancel.is_set():
        raise Cancelled()
    known = {item.url for item in items}
    for extra in extra_site_items(session, original_url or page_url, base, log, cancel,
                                  browser=browser, existing=items):
        if extra.url and extra.url not in known:
            known.add(extra.url)
            items.append(extra)
    items.sort(key=lambda it: (KIND_ORDER.get(it.kind, 9), it.name.lower()))
    return items, base


def probe_size(session, item: MediaItem, cancel):
    """探测文件大小与真实类型。"""
    headers = request_headers(item)
    try:
        resp = safe_request(session, "HEAD", item.url, headers=headers, timeout=(8, 15))
        try:
            if resp.status_code < 400:
                length = int(resp.headers.get("Content-Length") or 0)
                ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if length or ctype:
                    return length, ctype
        finally:
            resp.close()
    except Exception:
        pass
    if cancel.is_set():
        return 0, ""
    try:
        resp = safe_request(session, "GET", item.url, stream=True,
                            headers=dict(headers, Range="bytes=0-0"), timeout=(8, 15))
        try:
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            rng = resp.headers.get("Content-Range") or ""
            if "/" in rng:
                tail = rng.rsplit("/", 1)[-1]
                return (int(tail) if tail.isdigit() else 0), ctype
            return int(resp.headers.get("Content-Length") or 0), ctype
        finally:
            resp.close()
    except Exception:
        return 0, ""


# --------------------------------------------------------------------------- #
# 下载与格式转换
# --------------------------------------------------------------------------- #
_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def safe_stem(name: str, fallback: str) -> str:
    stem = os.path.splitext(name or "")[0]
    stem = INVALID_NAME_RE.sub("_", stem).strip(" ._")
    stem = (stem or fallback)[:100]
    if stem.upper() in _WINDOWS_RESERVED:
        stem = "_" + stem
    return stem


def unique_path(folder: str, stem: str, ext: str) -> str:
    path = os.path.join(folder, stem + ext)
    counter = 1
    while os.path.exists(path):
        path = os.path.join(folder, f"{stem}({counter}){ext}")
        counter += 1
    return path


def sniff_kind(path: str, item: MediaItem) -> str:
    """按文件头判断真实类型，避免扩展名骗人。"""
    with open(path, "rb") as handle:
        head = handle.read(4096)
    ctype = item.ctype or ""
    ext = url_ext(item.url)
    if head.startswith(b"\xff\xd8\xff") or head.startswith(b"\x89PNG\r\n") or \
            head[:6] in (b"GIF87a", b"GIF89a") or head.startswith(b"BM"):
        return "image"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"hevc", b"mif1", b"msf1", b"avif", b"avis"):
            return "image"
        if brand in (b"M4A ", b"M4B ") or ctype.startswith("audio") or ext in AUDIO_EXT:
            return "audio"
        return "video"
    if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa"):
        return "audio"
    if head[:4] == b"OggS":
        # Ogg 容器里装的是音频还是视频，看编码器标识最准
        if b"theora" in head or b"vp8" in head or b"av01" in head or b"daala" in head:
            return "video"
        if b"vorbis" in head or b"OpusHead" in head or b"Speex" in head or b"FLAC" in head:
            return "audio"
        return "video" if (ctype.startswith("video") or ext in ("ogv", "webm")) else "audio"
    if head[:4] == b"fLaC":
        return "audio"
    if head[:4] == b"\x1a\x45\xdf\xa3" or head.startswith(b"FLV\x01"):
        return "video"
    if ctype.startswith("image/"):
        return "image"
    if ctype.startswith("audio/"):
        return "audio"
    if ctype.startswith("video/"):
        return "video"
    return item.kind


AMBIGUOUS_EXT = {"ogg", "oga", "ogv", "mp4", "m4a", "m4v", "mov",
                 "mkv", "webm", "flv", "ts", "3gp", "wma", "amr", "m4s"}
COVER_CODECS = ("mjpeg", "png", "bmp", "gif", "webp", "jpeg2000", "apng", "ppm")


def ffmpeg_stream_kind(ffmpeg: str, path: str):
    """用 ffmpeg 看一眼文件里到底有没有画面（歌曲里带静态封面不算视频）。"""
    try:
        proc = subprocess.run([ffmpeg, "-hide_banner", "-i", path],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              creationflags=NO_WINDOW, timeout=90)
    except Exception:
        return None
    text = (proc.stderr or b"").decode("utf-8", "ignore")
    has_video = has_audio = False
    for line in text.splitlines():
        low = line.lower()
        if "stream #" not in low:
            continue
        if "video:" in low:
            codec = low.split("video:", 1)[1].strip().split(",")[0].strip()
            if not any(codec.startswith(cover) for cover in COVER_CODECS):
                has_video = True
        elif "audio:" in low:
            has_audio = True
    if has_video:
        return "video"
    if has_audio:
        return "audio"
    return None


def request_headers(item: MediaItem) -> dict:
    """下载 / 探测时带的请求头（有些站点必须带专用 Referer）。"""
    headers = dict(item.extra_headers or {})
    if item.page and "Referer" not in headers:
        headers["Referer"] = item.page
    return headers


def download_file(session, item: MediaItem, dst: str, cancel, progress) -> None:
    headers = request_headers(item)
    resp = safe_request(session, "GET", item.url, stream=True, headers=headers, timeout=(15, 90))
    got = 0
    try:
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length") or 0)
        if total > MAX_DOWNLOAD_BYTES:
            raise RuntimeError(f"文件超过大小上限（{human_size(MAX_DOWNLOAD_BYTES)}）")
        item.ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        with open(dst, "wb") as handle:
            for chunk in resp.iter_content(262144):
                if cancel.is_set():
                    raise Cancelled()
                if chunk:
                    got += len(chunk)
                    if got > MAX_DOWNLOAD_BYTES:
                        raise RuntimeError(f"文件超过大小上限（{human_size(MAX_DOWNLOAD_BYTES)}）")
                    handle.write(chunk)
                    progress(got, total)
    finally:
        resp.close()
    if got == 0:
        raise RuntimeError("服务器返回了空文件")
    if item.ctype.startswith(("text/", "application/json", "application/xml")):
        raise RuntimeError(
            "服务器返回的是网页内容，不是媒体文件（常见原因：直链已过期、需要登录，"
            "或网站有防盗链限制）"
        )
    item.size = got


def download_dash_merged(item: MediaItem, session, folder: str, ffmpeg, cancel,
                         log, progress) -> str:
    """画面与声音分开存放的视频（B 站等）：分别下载后用 ffmpeg 合成一个 mp4。"""
    if not ffmpeg:
        raise RuntimeError("这段视频的画面和声音是分开的，需要内置转换引擎才能合并")
    temp_dir = tempfile.mkdtemp(prefix="mgdash_")
    try:
        video_file = os.path.join(temp_dir, "video.m4s")
        audio_file = os.path.join(temp_dir, "audio.m4s")
        log("  正在下载画面…")
        download_file(session, item, video_file, cancel, progress)
        video_size = os.path.getsize(video_file)
        log("  正在下载声音…")
        audio_item = MediaItem(item.audio_url, "audio", item.name, item.note, item.page)
        audio_item.extra_headers = dict(item.extra_headers or {})

        def audio_progress(got, size):
            progress(video_size + got, video_size + (size or 0) if size else 0)

        download_file(session, audio_item, audio_file, cancel, audio_progress)
        log("  正在把画面和声音合成一个 mp4…")
        out = unique_path(folder, safe_stem(item.name, "视频"), ".mp4")
        ok, msg = run_ffmpeg(ffmpeg, ["-i", video_file, "-i", audio_file,
                                      "-c", "copy", "-movflags", "+faststart", out], cancel)
        if not (ok and os.path.exists(out) and os.path.getsize(out) > 1024):
            if os.path.exists(out):
                try:
                    os.remove(out)
                except Exception:
                    pass
            ok, msg = run_ffmpeg(ffmpeg, ["-i", video_file, "-i", audio_file,
                                          "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                                          "-movflags", "+faststart", out], cancel)
        if ok and os.path.exists(out) and os.path.getsize(out) > 1024:
            return out
        raise RuntimeError(f"画面与声音合并失败：{msg}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def save_original(src: str, folder: str, item: MediaItem, ext: str) -> str:
    if not ext.startswith(".") or len(ext) > 6:
        ext = "." + (url_ext(item.url) or "bin")
    out = unique_path(folder, safe_stem(item.name, KIND_NAME.get(item.kind, "文件")), ext)
    shutil.move(src, out)
    return out


def preserve_original_enabled() -> bool:
    return os.environ.get("MG_PRESERVE_ORIGINAL") == "1"


_IMAGE_FORMAT_EXT = {
    "JPEG": ".jpg", "PNG": ".png", "GIF": ".gif", "WEBP": ".webp",
    "BMP": ".bmp", "TIFF": ".tiff", "AVIF": ".avif", "ICO": ".ico",
}
_TYPE_EXT = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
    "image/webp": ".webp", "image/bmp": ".bmp", "image/avif": ".avif",
    "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac",
    "audio/flac": ".flac", "audio/wav": ".wav", "audio/x-wav": ".wav",
    "audio/ogg": ".ogg", "audio/opus": ".opus", "audio/webm": ".weba",
    "video/mp4": ".mp4", "video/webm": ".webm", "video/x-matroska": ".mkv",
    "video/quicktime": ".mov", "video/x-flv": ".flv", "video/x-msvideo": ".avi",
    "application/vnd.apple.mpegurl": ".m3u8",
}


def original_extension(path: str, item: MediaItem, kind: str) -> str:
    """按真实内容推断原格式扩展名，避免只改后缀。"""
    if kind == "image":
        try:
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
            with Image.open(path) as image:
                ext = _IMAGE_FORMAT_EXT.get((image.format or "").upper())
                if ext:
                    return ext
        except Exception:
            pass
    else:
        try:
            with open(path, "rb") as handle:
                head = handle.read(4096)
            if kind == "audio":
                if head.startswith(b"fLaC"):
                    return ".flac"
                if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
                    return ".wav"
                if head[:4] == b"FORM":
                    return ".aiff"
                if head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3"):
                    return ".mp3"
                if head[4:8] == b"ftyp":
                    return ".m4a"
                if head[:4] == b"OggS":
                    return ".ogg"
            else:
                for magic, ext in ((b"FLV\x01", ".flv"), (b"\x1a\x45\xdf\xa3", ".mkv")):
                    if head.startswith(magic):
                        return ".webm" if b"webm" in head[:64].lower() else ext
                if head[4:8] == b"ftyp":
                    return ".mov" if head[8:12] == b"qt  " else ".mp4"
                if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
                    return ".avi"
        except Exception:
            pass
    ext = url_ext(item.url)
    if ext and ext in (IMAGE_EXT if kind == "image" else AUDIO_EXT if kind == "audio" else VIDEO_EXT):
        return "." + ext
    return _TYPE_EXT.get((item.ctype or "").lower(),
                         ".jpg" if kind == "image" else ".mp3" if kind == "audio" else ".mp4")


def convert_image(src: str, folder: str, item: MediaItem, log, ffmpeg=None, cancel=None) -> str:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    stem = safe_stem(item.name, "图片")
    try:
        image = Image.open(src)
        image.load()
    except Exception:
        # 手机版 Pillow 不带 WebP / AVIF 解码器，交给内置 FFmpeg 转成 jpg
        if ffmpeg:
            out = unique_path(folder, stem, ".jpg")
            ok, msg = run_ffmpeg(ffmpeg, ["-i", src, "-frames:v", "1", "-q:v", "2", out], cancel)
            if ok and os.path.exists(out) and os.path.getsize(out) > 256:
                return out
            if os.path.exists(out):
                try:
                    os.remove(out)
                except Exception:
                    pass
        log("  （这个图片格式解不开，按原格式保存）")
        return save_original(src, folder, item, "." + (url_ext(item.url) or "jpg"))

    fmt = (image.format or "").upper()
    if fmt == "JPEG":
        image.close()
        out = unique_path(folder, stem, ".jpg")
        shutil.move(src, out)
        return out

    is_animated = bool(getattr(image, "is_animated", False))
    has_alpha = image.mode in ("RGBA", "LA", "PA") or \
        (image.mode == "P" and "transparency" in image.info)
    if is_animated:
        ext = _IMAGE_FORMAT_EXT.get(fmt, "." + (url_ext(item.url) or "gif"))
        log(f"  （保留动图原格式 {ext}，避免只留下第一帧）")
        image.close()
        return save_original(src, folder, item, ext)
    if has_alpha and fmt in ("PNG", "WEBP", "AVIF", "TIFF"):
        ext = _IMAGE_FORMAT_EXT.get(fmt, ".png")
        log(f"  （透明图片保留原格式 {ext}，避免丢失透明背景）")
        image.close()
        return save_original(src, folder, item, ext)

    try:
        image.seek(0)
    except Exception:
        pass
    try:
        image = ImageOps.exif_transpose(image) or image
    except Exception:
        pass

    if has_alpha:
        image = image.convert("RGBA")
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.split()[-1])
        image = background
    elif image.mode != "RGB":
        image = image.convert("RGB")

    out = unique_path(folder, stem, ".jpg")
    image.save(out, "JPEG", quality=92, optimize=True, progressive=True)
    image.close()
    return out


def convert_audio(src: str, folder: str, item: MediaItem, ffmpeg, cancel, log) -> str:
    stem = safe_stem(item.name, "音频")
    ext = url_ext(item.url)
    with open(src, "rb") as handle:
        head = handle.read(4096)
    already_mp3 = head.startswith(b"ID3") or head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa")
    if already_mp3:
        out = unique_path(folder, stem, ".mp3")
        shutil.move(src, out)
        return out
    lossless = (
        head.startswith(b"fLaC")
        or (head[:4] == b"RIFF" and head[8:12] == b"WAVE")
        or head[:4] == b"FORM"
        or ext in ("flac", "wav", "aiff", "aif", "ape")
        or b"alac" in head.lower()
    )
    if lossless:
        original_ext = original_extension(src, item, "audio")
        log(f"  （无损音频保留原格式 {original_ext}，避免转成 MP3 造成音质损失）")
        return save_original(src, folder, item, original_ext)
    if not ffmpeg:
        log("  （缺少转换引擎，按原格式保存）")
        return save_original(src, folder, item, "." + (ext or "audio"))

    caps = ffmpeg_caps(ffmpeg)
    attempts = []
    if caps.get("lame"):
        attempts.append(["-c:a", "libmp3lame", "-q:a", "2"])
    attempts.append(["-c:a", "mp3", "-b:a", "192k"])
    attempts.append(["-c:a", "libmp3lame", "-b:a", "192k"])

    last_error = ""
    for extra in attempts:
        out = unique_path(folder, stem, ".mp3")
        ok, msg = run_ffmpeg(ffmpeg, ["-i", src, "-vn", "-map_metadata", "0"] + extra + [out], cancel)
        if ok and os.path.exists(out) and os.path.getsize(out) > 512:
            return out
        last_error = msg
        if os.path.exists(out) and os.path.getsize(out) <= 512:
            try:
                os.remove(out)
            except Exception:
                pass
    log(f"  （音频转换失败：{last_error}，按原格式保存）")
    return save_original(src, folder, item, "." + (ext or "audio"))


def convert_video(src: str, folder: str, item: MediaItem, ffmpeg, cancel, log) -> str:
    stem = safe_stem(item.name, "视频")
    ext = url_ext(item.url)
    if not ffmpeg:
        log("  （缺少转换引擎，按原格式保存）")
        return save_original(src, folder, item, "." + (ext or "mp4"))

    caps = ffmpeg_caps(ffmpeg)
    if ext in ("mp4", "m4v", "mov") or item.ctype == "video/mp4":
        out = unique_path(folder, stem, ".mp4")
        ok, _ = run_ffmpeg(ffmpeg, ["-i", src, "-c", "copy", "-movflags", "+faststart", out], cancel)
        if ok and os.path.exists(out) and os.path.getsize(out) > 1024:
            return out
        if os.path.exists(out):
            try:
                os.remove(out)
            except Exception:
                pass

    if caps.get("x264"):
        video_args = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p"]
    else:
        video_args = ["-c:v", "mpeg4", "-q:v", "5", "-pix_fmt", "yuv420p"]
    audio_args = ["-c:a", "aac", "-b:a", "160k"] if caps.get("aac", True) else ["-c:a", "copy"]

    out = unique_path(folder, stem, ".mp4")
    ok, msg = run_ffmpeg(
        ffmpeg,
        ["-i", src] + video_args + audio_args + ["-movflags", "+faststart", out],
        cancel,
    )
    if ok and os.path.exists(out) and os.path.getsize(out) > 1024:
        return out
    if os.path.exists(out):
        try:
            os.remove(out)
        except Exception:
            pass
    log(f"  （视频转换失败：{msg}，按原格式保存）")
    return save_original(src, folder, item, "." + (ext or "mp4"))


def convert_stream(url: str, folder: str, item: MediaItem, ffmpeg, cancel, log) -> str:
    """m3u8 / mpd 这类流媒体：让 ffmpeg 边下边转成 mp4。"""
    if not ffmpeg:
        raise RuntimeError("这是流媒体地址，需要转换引擎才能下载")
    _validate_remote_url(url)
    referer = str(item.page or url)
    if "\r" in referer or "\n" in referer:
        raise UnsafeURL("Referer 含有非法换行符")
    stem = safe_stem(item.name, "视频")
    caps = ffmpeg_caps(ffmpeg)
    common = [
        "-headers", f"Referer: {referer}\r\nUser-Agent: {UA}\r\n",
        "-user_agent", UA,
        "-protocol_whitelist", "http,https,tcp,tls,crypto",
        "-i", url,
    ]
    log("  正在下载流媒体（可能需要几分钟，取决于视频长度）…")

    # 先试最快的“原样封装”，不行再重新编码
    copy_variants = [
        ["-c", "copy"],
        ["-c", "copy", "-bsf:a", "aac_adtstoasc"],
    ]
    for variant in copy_variants:
        if cancel.is_set():
            raise Cancelled()
        out = unique_path(folder, stem, ".mp4")
        ok, _ = run_ffmpeg(ffmpeg, common + variant + ["-movflags", "+faststart", out], cancel)
        if ok and os.path.exists(out) and os.path.getsize(out) > 1024:
            return out
        if os.path.exists(out):
            try:
                os.remove(out)
            except Exception:
                pass

    if caps.get("x264"):
        video_args = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p"]
    else:
        video_args = ["-c:v", "mpeg4", "-q:v", "5"]
    out = unique_path(folder, stem, ".mp4")
    ok, msg = run_ffmpeg(ffmpeg, common + video_args + ["-c:a", "aac", "-b:a", "160k",
                                                        "-movflags", "+faststart", out], cancel)
    if ok and os.path.exists(out) and os.path.getsize(out) > 1024:
        return out
    if os.path.exists(out):
        try:
            os.remove(out)
        except Exception:
            pass
    raise RuntimeError(f"流媒体下载失败：{msg}")


def process_item(item: MediaItem, session, folder: str, ffmpeg, cancel, log, progress) -> str:
    """下载并转换一个文件，返回最终保存路径。"""
    if item.engine == "ytdlp":
        log(f"  正在用通用解析引擎下载：{item.name}")
        return ytdlp_download(item, folder, ffmpeg, cancel, log, progress,
                              browser=item.browser)
    if item.audio_url:
        return download_dash_merged(item, session, folder, ffmpeg, cancel, log, progress)
    if url_ext(item.url) in STREAM_EXT:
        return convert_stream(item.url, folder, item, ffmpeg, cancel, log)
    temp_dir = tempfile.mkdtemp(prefix="mgdl_")
    try:
        raw = os.path.join(temp_dir, "source.bin")
        download_file(session, item, raw, cancel, progress)
        kind = sniff_kind(raw, item)
        if ffmpeg and url_ext(item.url) in AMBIGUOUS_EXT:
            probed = ffmpeg_stream_kind(ffmpeg, raw)
            if probed and probed != kind:
                kind = probed
                log(f"  （实际内容是{'视频' if probed == 'video' else '音频'}，按内容转换）")
        item.kind = kind
        if preserve_original_enabled():
            ext = original_extension(raw, item, kind)
            log(f"  （已启用保留原格式：{ext}）")
            return save_original(raw, folder, item, ext)
        if kind == "image":
            return convert_image(raw, folder, item, log, ffmpeg, cancel)
        if kind == "audio":
            return convert_audio(raw, folder, item, ffmpeg, cancel, log)
        return convert_video(raw, folder, item, ffmpeg, cancel, log)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# --------------------------------------------------------------------------- #
# 图形界面
# --------------------------------------------------------------------------- #
def ffmpeg_input_args(src: str, headers=None) -> list:
    """构造 ffmpeg 的输入参数（远程地址需要带 Referer 等请求头）。"""
    if str(src).lower().startswith(("http://", "https://")):
        _validate_remote_url(src)
    args = []
    if headers:
        clean_lines = []
        for key, value in headers.items():
            key, value = str(key), str(value)
            if any(ch in key + value for ch in ("\r", "\n")):
                raise ValueError("请求头不能包含换行符")
            clean_lines.append(f"{key}: {value}")
        header_text = "\r\n".join(clean_lines) + "\r\n"
        args += ["-headers", header_text, "-user_agent", UA]
    return args + ["-i", src]


def ffmpeg_media_info(ffmpeg: str, src: str, headers=None) -> dict:
    """读一条媒体信息（时长 / 分辨率 / 编码），用于预览时展示。"""
    info = {"duration": 0.0, "width": 0, "height": 0, "vcodec": "", "acodec": "",
            "fps": "", "vbitrate": 0, "abitrate": 0, "sample_rate": 0, "raw": ""}
    if not ffmpeg:
        return info
    try:
        proc = subprocess.run([ffmpeg, "-hide_banner"] + ffmpeg_input_args(src, headers),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              creationflags=NO_WINDOW, timeout=90)
    except Exception:
        return info
    text = (proc.stderr or b"").decode("utf-8", "ignore")
    info["raw"] = text
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if match:
        info["duration"] = (int(match.group(1)) * 3600 + int(match.group(2)) * 60
                            + float(match.group(3)))
    for line in text.splitlines():
        low = line.lower()
        if "stream #" not in low:
            continue
        if "video:" in low and not info["vcodec"]:
            codec = low.split("video:", 1)[1].strip().split()[0].split(",")[0]
            info["vcodec"] = codec
            size = re.search(r"(\d{2,5})x(\d{2,5})", low)
            if size:
                info["width"], info["height"] = int(size.group(1)), int(size.group(2))
            fps = re.search(r"([\d.]+)\s*fps", low)
            if fps:
                info["fps"] = fps.group(1)
            bitrate = re.search(r"(\d+)\s*kb/s", low)
            if bitrate:
                info["vbitrate"] = int(bitrate.group(1))
        elif "audio:" in low and not info["acodec"]:
            info["acodec"] = low.split("audio:", 1)[1].strip().split()[0].split(",")[0]
            rate = re.search(r"(\d+)\s*hz", low)
            if rate:
                info["sample_rate"] = int(rate.group(1))
            bitrate = re.search(r"(\d+)\s*kb/s", low)
            if bitrate:
                info["abitrate"] = int(bitrate.group(1))
    return info


def format_duration(seconds) -> str:
    seconds = int(seconds or 0)
    if seconds <= 0:
        return ""
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}小时{minutes}分{secs}秒"
    if minutes:
        return f"{minutes}分{secs}秒"
    return f"{secs}秒"


def grab_frame(ffmpeg: str, src: str, headers=None, at: float = 1.0, timeout: int = 60):
    """截取视频的一帧，作为预览图。"""
    if not ffmpeg:
        return None
    for seek in (at, 0):
        cmd = ([ffmpeg, "-hide_banner", "-loglevel", "error"] + ffmpeg_input_args(src, headers)
               + (["-ss", f"{seek:.2f}"] if seek else [])
               + ["-frames:v", "1", "-f", "image2", "-vcodec", "mjpeg", "pipe:1"])
        try:
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  creationflags=NO_WINDOW, timeout=timeout)
        except Exception:
            continue
        if proc.returncode == 0 and proc.stdout[:2] == b"\xff\xd8":
            return proc.stdout
    return None


def grab_waveform(ffmpeg: str, src: str, headers=None, seconds: int = 20,
                  timeout: int = 120):
    """把音频解码成一段波形图，用于预览。"""
    if not ffmpeg:
        return None
    cmd = ([ffmpeg, "-hide_banner", "-loglevel", "error"] + ffmpeg_input_args(src, headers)
           + ["-t", str(seconds), "-f", "s16le", "-ac", "1", "-ar", "4000", "pipe:1"])
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              creationflags=NO_WINDOW, timeout=timeout)
    except Exception:
        return None
    data = proc.stdout or b""
    if len(data) < 800:
        return None

    from PIL import Image, ImageDraw, ImageFont
    width, height = 360, 150
    canvas = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    total = len(data) // 2
    step = max(total // width, 1)
    centre = height // 2
    for x in range(width):
        chunk = data[x * step * 2: (x + 1) * step * 2]
        if not chunk:
            break
        peak = 0
        for index in range(0, len(chunk) - 1, 2):
            value = abs(int.from_bytes(chunk[index:index + 2], "little", signed=True))
            if value > peak:
                peak = value
        bar = int(peak / 32768.0 * (centre - 6))
        draw.line([(x, centre - bar), (x, centre + bar)], fill=(58, 132, 255), width=1)
    draw.line([(0, centre), (width, centre)], fill=(210, 214, 220), width=1)
    font = None
    for font_path in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhl.ttc",
                      r"C:\Windows\Fonts\simhei.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if os.path.isfile(font_path):
            try:
                font = ImageFont.truetype(font_path, 13)
                break
            except Exception:
                font = None
    if font is not None:
        draw.text((6, 6), f"波形预览（前 {seconds} 秒）", fill=(120, 124, 130), font=font)
    return canvas


def fetch_image_thumb(session, item: MediaItem, size=(360, 270), limit: int = 25 * 1024 * 1024):
    """下载图片并生成缩略图。"""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    resp = safe_request(session, "GET", item.url, headers=request_headers(item),
                        stream=True, timeout=(10, 40))
    try:
        resp.raise_for_status()
        buffer = io.BytesIO()
        got = 0
        for chunk in resp.iter_content(65536):
            buffer.write(chunk)
            got += len(chunk)
            if got > limit:
                raise RuntimeError("图片超过预览大小上限")
    finally:
        resp.close()
    image = Image.open(buffer)
    image.load()
    note = f"尺寸：{image.width}×{image.height}　格式：{image.format or '未知'}"
    if getattr(image, "is_animated", False):
        note += f"　动图 {getattr(image, 'n_frames', 1)} 帧"
    thumb = image if image.mode in ("RGB", "RGBA") else image.convert("RGB")
    thumb = thumb.copy()
    thumb.thumbnail(size, Image.LANCZOS)
    return thumb, note


def fetch_image_thumb_url(session, url: str, referer: str = "", size=(360, 270)):
    """按地址取一张图片（用于封面预览）。"""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    headers = {"Referer": referer, "User-Agent": UA} if referer else {"User-Agent": UA}
    resp = safe_request(session, "GET", url, headers=headers, stream=True, timeout=(10, 30))
    try:
        resp.raise_for_status()
        buffer = io.BytesIO()
        got = 0
        for chunk in resp.iter_content(65536):
            buffer.write(chunk)
            got += len(chunk)
            if got > 15 * 1024 * 1024:
                raise RuntimeError("封面超过大小上限")
    finally:
        resp.close()
    image = Image.open(buffer)
    image.load()
    note = f"封面：{image.width}×{image.height}"
    thumb = image if image.mode in ("RGB", "RGBA") else image.convert("RGB")
    thumb = thumb.copy()
    thumb.thumbnail(size, Image.LANCZOS)
    return thumb, note


def build_preview(item: MediaItem, session, ffmpeg, cancel):
    """生成预览：图片给缩略图，视频给画面截图，音频给波形图。"""
    lines = [f"{KIND_NAME.get(item.kind, '媒体')}｜{item.name}"]
    if item.size:
        lines.append(f"大小：{human_size(item.size)}")
    headers = request_headers(item)
    if item.engine == "ytdlp":
        image = None
        if item.thumb_url:
            try:
                image, note = fetch_image_thumb_url(session, item.thumb_url, item.page)
                lines.append(note)
            except Exception as exc:
                frame = grab_frame(ffmpeg, item.thumb_url,
                                   {"Referer": item.page, "User-Agent": UA},
                                   at=0, timeout=45)
                if frame is not None:
                    from PIL import Image
                    raw = Image.open(io.BytesIO(frame))
                    raw.load()
                    image = raw.copy()
                    image.thumbnail((360, 270), Image.LANCZOS)
                    lines.append("封面（由转换引擎解码）")
                else:
                    lines.append(f"封面没取到（{type(exc).__name__}）")
        if item.duration:
            lines.append(f"时长：{format_duration(item.duration)}")
        lines.append("这是通用解析引擎识别出来的内容，"
                     "点“试看 / 试听”可以直接看前 30 秒再决定要不下。")
        if item.note:
            lines.append(f"来源：{item.note}")
        return image, "\n".join(lines)
    if item.kind == "image":
        try:
            image, note = fetch_image_thumb(session, item)
            lines.append(note)
        except Exception:
            frame = grab_frame(ffmpeg, item.url, headers, at=0, timeout=45)
            if frame is None:
                raise
            from PIL import Image
            raw = Image.open(io.BytesIO(frame))
            raw.load()
            image = raw.copy()
            image.thumbnail((360, 270), Image.LANCZOS)
            lines.append("图片预览（由转换引擎解码）")
    elif item.kind == "audio":
        info = ffmpeg_media_info(ffmpeg, item.url, headers)
        if info["duration"]:
            item.duration = item.duration or int(info["duration"])
        if info["acodec"]:
            lines.append(f"音频编码：{info['acodec'].upper()}"
                         + (f"　{info['sample_rate']} Hz" if info["sample_rate"] else "")
                         + (f"　{info['abitrate']} kbps" if info["abitrate"] else ""))
        image = grab_waveform(ffmpeg, item.url, headers)
        if image is None:
            lines.append("（这段音频取不到波形，可能是地址已过期或需要登录）")
    else:
        info = ffmpeg_media_info(ffmpeg, item.url, headers)
        if info["duration"]:
            item.duration = item.duration or int(info["duration"])
            lines.append(f"时长：{format_duration(item.duration)}")
        if info["width"]:
            lines.append(f"画面：{info['width']}×{info['height']}"
                         f"　{info['fps']} 帧/秒　{info['vcodec'].upper()}"
                         + (f"　{info['vbitrate']} kbps" if info["vbitrate"] else ""))
        if info["acodec"]:
            lines.append(f"声音：{info['acodec'].upper()}"
                         + (f"　{info['abitrate']} kbps" if info["abitrate"] else ""))
        if item.audio_url:
            lines.append("（画面与声音分开存放，下载时会自动合并成一个 mp4）")
        seek = 1.0
        if info["duration"] > 30:
            seek = min(info["duration"] * 0.1, 60.0)
        frame = grab_frame(ffmpeg, item.url, headers, at=seek)
        if frame is None:
            image = None
            lines.append("（取不到画面截图，可能是地址已过期或需要登录）")
        else:
            from PIL import Image
            raw = Image.open(io.BytesIO(frame))
            raw.load()
            image = raw.copy()
            image.thumbnail((360, 270), Image.LANCZOS)
            lines.append("上图是视频里的一帧画面")
    if item.note:
        lines.append(f"来源：{item.note}")
    return image, "\n".join(lines)


def ytdlp_preview_clip(item: MediaItem, folder: str, stem: str, ffmpeg, cancel, log,
                       seconds: int = 30) -> str:
    """通用解析引擎的试看 / 试听：视频只截前 30 秒，音频取完整文件。"""
    _validate_remote_url(item.url)
    yt_dlp = ytdlp_module()
    if yt_dlp is None:
        raise RuntimeError("通用解析引擎不可用")
    ensure_ffmpeg_on_path(ffmpeg)
    name = f"{stem}_试看"
    log(f"  正在准备试看（视频只取前 {seconds} 秒）…")
    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True,
        "noplaylist": True, "overwrites": True,
        "socket_timeout": 30, "retries": 2,
        "outtmpl": os.path.join(folder, name + ".%(ext)s"),
        "logger": _YtdlpLogger(log),
        "cachedir": os.path.join(tempfile.gettempdir(), "网址媒体下载器缓存"),
    }
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    if item.browser:
        opts["cookiesfrombrowser"] = (item.browser,)
    else:
        apply_mobile_ytdlp_cookie(opts, item.url)
    cookie_file = opts.get("cookiefile")
    if item.kind == "video":
        opts.update({"format": "bv*+ba/b", "merge_output_format": "mp4",
                     "postprocessors": [{"key": "FFmpegVideoRemuxer",
                                         "preferedformat": "mp4"}]})
        try:
            opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [(0, seconds)])
            opts["force_keyframes_at_cuts"] = True
        except Exception:
            pass
    else:
        opts.update({"format": "bestaudio/best",
                     "postprocessors": [{"key": "FFmpegExtractAudio",
                                         "preferredcodec": "mp3",
                                         "preferredquality": "192"}]})
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([item.url])
    except Cancelled:
        raise
    except Exception as exc:
        if cancel.is_set():
            raise Cancelled()
        raise RuntimeError(friendly_ytdlp_error(exc))
    finally:
        if cookie_file:
            try:
                os.remove(cookie_file)
            except OSError:
                pass
    for candidate in (name + ".mp4", name + ".mp3", name + ".mkv",
                      name + ".webm", name + ".m4a"):
        path = os.path.join(folder, candidate)
        if os.path.exists(path) and os.path.getsize(path) > 1024:
            return path
    raise RuntimeError("试看片段生成失败")


def make_preview_clip(item: MediaItem, session, ffmpeg, cancel, log, seconds: int = 30) -> str:
    """准备一个能立刻打开的临时文件：图片 / 音频取完整文件，视频只取前一小段。"""
    folder = os.path.join(tempfile.gettempdir(), "网址媒体下载器预览")
    os.makedirs(folder, exist_ok=True)
    stem = safe_stem(item.name, "预览")
    headers = request_headers(item)

    if item.engine == "ytdlp":
        return ytdlp_preview_clip(item, folder, stem, ffmpeg, cancel, log, seconds)

    if item.kind in ("image", "audio"):
        log(f"  正在准备试{'看' if item.kind == 'image' else '听'}…")
        resp = safe_request(session, "GET", item.url, headers=headers, stream=True, timeout=(10, 60))
        try:
            resp.raise_for_status()
            if int(resp.headers.get("Content-Length") or 0) > MAX_DOWNLOAD_BYTES:
                raise RuntimeError("预览文件过大")
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            source_ext = url_ext(item.url)
            if item.kind == "image":
                ext = {
                    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
                    "image/gif": ".gif", "image/bmp": ".bmp", "image/avif": ".avif",
                }.get(ctype) or ("." + source_ext if source_ext in IMAGE_EXT else ".jpg")
            else:
                ext = {
                    "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac",
                    "audio/ogg": ".ogg", "audio/flac": ".flac", "audio/wav": ".wav",
                    "audio/x-wav": ".wav", "audio/webm": ".weba",
                }.get(ctype) or ("." + source_ext if source_ext in AUDIO_EXT else ".mp3")
            dst = os.path.join(folder, stem + ext)
            got = 0
            with open(dst, "wb") as handle:
                for chunk in resp.iter_content(262144):
                    if cancel.is_set():
                        raise Cancelled()
                    got += len(chunk)
                    if got > MAX_DOWNLOAD_BYTES:
                        raise RuntimeError("预览文件过大")
                    handle.write(chunk)
        finally:
            resp.close()
        return dst

    if not ffmpeg:
        raise RuntimeError("预览视频需要内置的转换引擎")
    dst = os.path.join(folder, stem + "_试看.mp4")
    log(f"  正在截取前 {seconds} 秒用于试看…")
    args = ffmpeg_input_args(item.url, headers)
    if item.audio_url:
        args += ffmpeg_input_args(item.audio_url, item.extra_headers or {})
    ok, msg = run_ffmpeg(ffmpeg, args + ["-t", str(seconds), "-c", "copy",
                                         "-movflags", "+faststart", dst], cancel, timeout=600)
    if not (ok and os.path.exists(dst) and os.path.getsize(dst) > 1024):
        if os.path.exists(dst):
            try:
                os.remove(dst)
            except Exception:
                pass
        ok, msg = run_ffmpeg(ffmpeg, args + ["-t", str(seconds), "-c:v", "libx264",
                                             "-preset", "veryfast", "-crf", "26",
                                             "-c:a", "aac", "-movflags", "+faststart", dst],
                             cancel, timeout=900)
    if not (ok and os.path.exists(dst) and os.path.getsize(dst) > 1024):
        raise RuntimeError(f"试看片段生成失败：{msg}")
    return dst


def _copy_tcl_tk(source: str, target_root: str) -> bool:
    """把内置的 Tcl/Tk 运行库复制到指定目录（供个别读不到临时目录的电脑使用）。"""
    try:
        marker = os.path.join(target_root, "version.txt")
        if os.path.isfile(marker):
            with open(marker, "r", encoding="utf-8") as handle:
                if handle.read().strip() == APP_VER:
                    return True
        staging = target_root + ".tmp"
        shutil.rmtree(staging, ignore_errors=True)
        os.makedirs(staging, exist_ok=True)
        shutil.copytree(os.path.join(source, "_tcl_data"), os.path.join(staging, "_tcl_data"))
        shutil.copytree(os.path.join(source, "_tk_data"), os.path.join(staging, "_tk_data"))
        with open(os.path.join(staging, "version.txt"), "w", encoding="utf-8") as handle:
            handle.write(APP_VER)
        shutil.rmtree(target_root, ignore_errors=True)
        os.replace(staging, target_root)
        return True
    except Exception:
        return False


def create_main_window():
    """创建主窗口。

    打包后界面的 Tcl/Tk 运行库默认在临时目录里；少数电脑（安全软件限制临时目录等）
    读取不到时，自动把它复制到用户目录或程序目录再试一次。
    """
    import tkinter as tk

    meipass = getattr(sys, "_MEIPASS", None)
    notes = []
    attempts = []
    if meipass:
        attempts.append(("解压目录", os.path.join(meipass, "_tcl_data"),
                         os.path.join(meipass, "_tk_data"), False))
        for label, base in (("用户目录", os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")),
                            ("程序目录", os.path.dirname(os.path.abspath(sys.argv[0])))):
            if not base:
                continue
            runtime = os.path.join(base, "网址媒体下载器运行库")
            attempts.append((label, os.path.join(runtime, "_tcl_data"),
                             os.path.join(runtime, "_tk_data"), True))

    for label, tcl_dir, tk_dir, need_copy in attempts:
        if need_copy and not os.path.isfile(os.path.join(tcl_dir, "init.tcl")):
            if not _copy_tcl_tk(meipass, os.path.dirname(tcl_dir)):
                notes.append(f"{label}不可写")
                continue
            notes.append(f"运行库已搬到{label}")
        os.environ["TCL_LIBRARY"] = tcl_dir
        os.environ["TK_LIBRARY"] = tk_dir
        try:
            return tk.Tk(), notes
        except Exception as exc:
            notes.append(f"{label}不可用（{type(exc).__name__}）")

    try:                                   # 兜底：按系统默认方式再试一次
        return tk.Tk(), notes
    except Exception as exc:
        raise RuntimeError("无法启动窗口：" + "，".join(notes + [str(exc)]))


def run_gui(auto_close: float = 0) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    import requests
    from PIL import ImageTk

    enable_dpi_awareness()
    root, runtime_notes = create_main_window()
    root.title(f"{APP_NAME} v{APP_VER}")
    root.geometry("1180x740")
    root.minsize(1000, 620)

    font_name = "Microsoft YaHei UI" if IS_WIN else "PingFang SC"
    base_font = (font_name, 10)
    root.option_add("*Font", base_font)

    style = ttk.Style()
    for theme in ("vista", "clam", "default"):
        try:
            style.theme_use(theme)
            break
        except Exception:
            continue
    style.configure(".", font=base_font)
    style.configure("Treeview", font=base_font, rowheight=26)
    style.configure("Treeview.Heading", font=(font_name, 10, "bold"))
    style.configure("Title.TLabel", font=(font_name, 14, "bold"))
    style.configure("Hint.TLabel", foreground="#666666")
    style.configure("Go.TButton", font=(font_name, 11, "bold"))

    default_dir = os.path.join(get_desktop(), "网页下载")
    state = {"items": [], "view": [], "busy": False}
    events = queue.Queue()
    cancel_flag = threading.Event()

    url_var = tk.StringVar()
    css_var = tk.BooleanVar(value=True)
    size_var = tk.BooleanVar(value=True)
    preserve_var = tk.BooleanVar(value=False)
    browser_var = tk.BooleanVar(value=False)
    browser_name = tk.StringVar(value="edge")
    filter_var = tk.StringVar(value="all")
    dir_var = tk.StringVar(value=default_dir)
    stat_var = tk.StringVar(value="还没有扫描")
    status_var = tk.StringVar(value="准备就绪")
    consent = {"asked": False}

    def current_browser():
        return browser_name.get() if browser_var.get() else None

    def on_browser_toggle():
        if not browser_var.get() or consent["asked"]:
            return
        agree = messagebox.askyesno(
            APP_NAME,
            f"这个选项会让程序读取本机 {browser_name.get()} 浏览器里已经登录的状态（Cookies），"
            "用来访问你已登录的网站，例如抖音、X（推特）、Instagram。\n\n"
            "· 只在你勾选后才会读取，仅用于本次下载；\n"
            "· 程序不会上传或另存这些信息；\n"
            "· 使用前建议先退出该浏览器（浏览器开着时它的数据文件可能被锁住）。\n\n"
            "确定要启用吗？",
        )
        if agree:
            consent["asked"] = True
        else:
            browser_var.set(False)

    def post(kind, payload=None):
        events.put((kind, payload))

    def log(text):
        if threading.current_thread() is threading.main_thread():
            write_log(text)
        else:
            post("log", text)

    def write_log(text):
        log_box.configure(state="normal")
        log_box.insert("end", time.strftime("[%H:%M:%S] ") + str(text) + "\n")
        log_box.see("end")
        log_box.configure(state="disabled")

    # ---------------- 顶部：粘贴网址 ----------------
    top = ttk.Frame(root, padding=(12, 12, 12, 6))
    top.pack(fill="x")
    ttk.Label(top, text=APP_NAME, style="Title.TLabel").grid(row=0, column=0, sticky="w")
    ttk.Label(top, text="  粘贴网页地址 → 点“扫描网页” → 点一行看预览、勾选要的文件（默认不勾选）→ 点“开始下载”",
              style="Hint.TLabel").grid(row=0, column=1, columnspan=3, sticky="w")

    url_entry = ttk.Entry(top, textvariable=url_var, font=(font_name, 11))
    url_entry.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(8, 0), ipady=3)
    scan_btn = ttk.Button(top, text="扫描网页", width=12)
    scan_btn.grid(row=1, column=3, sticky="e", padx=(8, 0), pady=(8, 0))
    top.columnconfigure(0, weight=1)
    top.columnconfigure(1, weight=1)
    top.columnconfigure(2, weight=1)

    opts = ttk.Frame(root, padding=(12, 0, 12, 6))
    opts.pack(fill="x")
    ttk.Checkbutton(opts, text="同时扫描样式表里的图片", variable=css_var).pack(side="left")
    ttk.Checkbutton(opts, text="显示文件大小", variable=size_var).pack(side="left", padx=(14, 0))
    ttk.Checkbutton(opts, text="保留原格式（不转换）", variable=preserve_var).pack(side="left", padx=(14, 0))
    ttk.Checkbutton(opts, text="使用浏览器登录信息", variable=browser_var,
                    command=on_browser_toggle).pack(side="left", padx=(14, 0))
    ttk.Combobox(opts, textvariable=browser_name, width=8, state="readonly",
                 values=["edge", "chrome", "firefox"]).pack(side="left", padx=(4, 0))
    ttk.Label(opts, textvariable=stat_var, style="Hint.TLabel").pack(side="right")

    # ---------------- 筛选与批量选择 ----------------
    bar = ttk.Frame(root, padding=(12, 4, 12, 4))
    bar.pack(fill="x")
    for text, key in (("全部", "all"), ("只看图片", "image"),
                      ("只看音频", "audio"), ("只看视频", "video")):
        ttk.Radiobutton(bar, text=text, value=key, variable=filter_var,
                        command=lambda: refresh_view()).pack(side="left", padx=(0, 6))
    ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
    ttk.Button(bar, text="全选", width=7,
               command=lambda: select_by(None, "all")).pack(side="left", padx=2)
    ttk.Button(bar, text="全不选", width=8,
               command=lambda: select_by(None, "none")).pack(side="left", padx=2)
    ttk.Button(bar, text="反选", width=7,
               command=lambda: select_by(None, "invert")).pack(side="left", padx=2)
    ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
    for text, kind in (("只选图片", "image"), ("只选音频", "audio"), ("只选视频", "video")):
        ttk.Button(bar, text=text, width=10,
                   command=lambda k=kind: select_by(k, "only")).pack(side="left", padx=2)

    # ---------------- 文件列表 ----------------
    mid = ttk.PanedWindow(root, orient="horizontal")
    mid.pack(fill="both", expand=True, padx=12)
    list_frame = ttk.Frame(mid)
    preview_frame = ttk.Frame(mid, padding=(10, 0, 0, 0))
    mid.add(list_frame, weight=3)
    mid.add(preview_frame, weight=1)
    columns = ("sel", "kind", "name", "size", "url")
    tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="extended")
    for key, text in (("sel", "选择"), ("kind", "类型"), ("name", "文件名"),
                      ("size", "大小"), ("url", "文件地址")):
        tree.heading(key, text=text)
    tree.column("sel", width=60, anchor="center", stretch=False)
    tree.column("kind", width=60, anchor="center", stretch=False)
    tree.column("name", width=300, anchor="w")
    tree.column("size", width=90, anchor="e", stretch=False)
    tree.column("url", width=430, anchor="w")
    yscroll = ttk.Scrollbar(list_frame, orient="vertical", command=tree.yview)
    xscroll = ttk.Scrollbar(list_frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
    tree.grid(row=0, column=0, sticky="nsew")
    yscroll.grid(row=0, column=1, sticky="ns")
    xscroll.grid(row=1, column=0, sticky="ew")
    list_frame.rowconfigure(0, weight=1)
    list_frame.columnconfigure(0, weight=1)

    # ---------------- 预览面板 ----------------
    ttk.Label(preview_frame, text="预览", style="Title.TLabel").pack(anchor="w")
    preview_view = tk.Label(
        preview_frame,
        text="点选左边任意一行\n\n图片 → 显示缩略图\n视频 → 显示其中一帧画面\n音频 → 显示波形",
        background="#eef1f5", foreground="#66707c",
        width=44, height=13, wraplength=330, justify="center",
    )
    preview_view.pack(fill="both", expand=True, pady=(6, 6))
    preview_info = tk.Label(preview_frame, text="", anchor="nw", justify="left",
                            wraplength=340, foreground="#333333", height=7)
    preview_info.pack(fill="x")
    preview_btn = ttk.Button(preview_frame, text="试看 / 试听（用系统播放器打开）")
    preview_btn.pack(fill="x", pady=(6, 0))
    ttk.Label(preview_frame,
              text="试看只截取视频前 30 秒，不会影响正式下载。",
              style="Hint.TLabel", wraplength=340).pack(anchor="w", pady=(4, 0))

    # ---------------- 底部：保存位置、进度、日志 ----------------
    bottom = ttk.Frame(root, padding=(12, 8, 12, 4))
    bottom.pack(fill="x")
    ttk.Label(bottom, text="保存到：").grid(row=0, column=0, sticky="w")
    ttk.Entry(bottom, textvariable=dir_var).grid(row=0, column=1, columnspan=3,
                                                sticky="ew", padx=6)
    ttk.Button(bottom, text="浏览…", width=8,
               command=lambda: choose_dir()).grid(row=0, column=4, sticky="e")
    go_btn = ttk.Button(bottom, text="开始下载", style="Go.TButton", width=14)
    go_btn.grid(row=1, column=0, sticky="w", pady=(10, 0))
    stop_btn = ttk.Button(bottom, text="停止", width=8, state="disabled",
                          command=lambda: cancel_flag.set())
    stop_btn.grid(row=1, column=1, sticky="w", padx=6, pady=(10, 0))
    ttk.Button(bottom, text="打开保存文件夹", width=16,
               command=lambda: open_folder(dir_var.get())).grid(row=1, column=2,
                                                                sticky="w", pady=(10, 0))
    progress = ttk.Progressbar(bottom, mode="determinate", maximum=100)
    progress.grid(row=2, column=0, columnspan=5, sticky="ew", pady=(10, 4))
    ttk.Label(bottom, textvariable=status_var).grid(row=3, column=0, columnspan=5, sticky="w")
    bottom.columnconfigure(1, weight=1)

    log_box = tk.Text(root, height=7, wrap="none", font=(font_name, 9),
                      background="#f7f7f7", relief="flat")
    log_box.pack(fill="x", padx=12, pady=(0, 10))
    log_box.configure(state="disabled")
    for note in runtime_notes:
        write_log(f"提示：{note}")

    # ---------------- 列表相关操作 ----------------
    def update_count():
        counts = {"image": 0, "audio": 0, "video": 0}
        chosen = 0
        for item in state["items"]:
            counts[item.kind] = counts.get(item.kind, 0) + 1
            if item.sel:
                chosen += 1
        if not state["items"]:
            stat_var.set("还没有扫描")
        else:
            stat_var.set(f"共 {len(state['items'])} 个：图片 {counts.get('image', 0)}、"
                         f"音频 {counts.get('audio', 0)}、视频 {counts.get('video', 0)}"
                         f"　已勾选 {chosen}")
        go_btn.configure(text=f"开始下载（已选 {chosen}）")

    def refresh_view():
        state["view"] = [it for it in state["items"]
                         if filter_var.get() == "all" or it.kind == filter_var.get()]
        tree.delete(*tree.get_children())
        for index, item in enumerate(state["view"]):
            tree.insert("", "end", iid=str(index), values=(
                "☑" if item.sel else "☐",
                KIND_NAME.get(item.kind, "其它"),
                item.name,
                human_size(item.size),
                short_url(item.url, 110),
            ))
        update_count()

    def select_by(kind, mode):
        for item in state["items"]:
            if kind and item.kind != kind:
                continue
            if mode == "all":
                item.sel = True
            elif mode == "none":
                item.sel = False
            elif mode == "invert":
                item.sel = not item.sel
            elif mode == "only":
                item.sel = (item.kind == kind)
        refresh_view()

    def toggle_row(row_id):
        try:
            index = int(row_id)
        except (TypeError, ValueError):
            return
        if 0 <= index < len(state["view"]):
            item = state["view"][index]
            item.sel = not item.sel
            tree.set(row_id, "sel", "☑" if item.sel else "☐")
            update_count()

    def on_click(event):
        row_id = tree.identify_row(event.y)
        if row_id and tree.identify_column(event.x) == "#1":
            toggle_row(row_id)
            return "break"
        return None

    def on_double(event):
        row_id = tree.identify_row(event.y)
        if row_id:
            toggle_row(row_id)
        return "break"

    def on_space(_event):
        for row_id in tree.selection():
            toggle_row(row_id)
        return "break"

    tree.bind("<Button-1>", on_click)
    tree.bind("<Double-1>", on_double)
    tree.bind("<space>", on_space)
    tree.bind("<Control-a>", lambda _e: (tree.selection_set(tree.get_children()), "break")[1])

    # ---------------- 预览：图片缩略图 / 视频画面 / 音频波形 ----------------
    preview_state = {"token": 0, "photo": None, "item": None, "clip": "", "timer": None}
    preview_cache = {}

    def show_preview(url, image, text):
        if image is not None:
            photo = ImageTk.PhotoImage(image)
            preview_state["photo"] = photo          # 必须留着引用，否则图片不显示
            preview_view.configure(image=photo, text="", width=0, height=0)
        else:
            preview_state["photo"] = None
            preview_view.configure(image="", text=text or "没有预览图",
                                   width=44, height=13, wraplength=330, justify="center")
        preview_info.configure(text=text)
        if len(preview_cache) > 24:                 # 缓存别无限涨
            preview_cache.pop(next(iter(preview_cache)))
        preview_cache[url] = (image, text)

    def preview_worker(item, token):
        session = make_session()
        try:
            image, text = build_preview(item, session, find_ffmpeg(), cancel_flag)
        except Exception as exc:
            image, text = None, f"预览失败：{type(exc).__name__}: {exc}"
        finally:
            session.close()
        post("preview", (token, item.url, image, text))

    def request_preview(item):
        preview_state["token"] += 1
        preview_state["item"] = item
        preview_state["clip"] = ""
        token = preview_state["token"]
        if item.url in preview_cache:
            show_preview(item.url, *preview_cache[item.url])
            return
        preview_view.configure(image="", text="正在获取预览…\n（视频要先截一帧，可能要几秒）",
                               width=44, height=13)
        preview_info.configure(text=f"{KIND_NAME.get(item.kind, '媒体')}｜{item.name}")
        threading.Thread(target=preview_worker, args=(item, token), daemon=True).start()

    def on_select(_event=None):
        selection = tree.selection()
        if not selection:
            return
        try:
            index = int(selection[0])
        except (TypeError, ValueError):
            return
        if 0 <= index < len(state["view"]):
            item = state["view"][index]
            if preview_state["timer"]:
                try:
                    root.after_cancel(preview_state["timer"])
                except Exception:
                    pass
            preview_state["timer"] = root.after(220, lambda: request_preview(item))

    tree.bind("<<TreeviewSelect>>", on_select)

    def open_preview_clip():
        item = preview_state["item"]
        if item is None:
            messagebox.showinfo(APP_NAME, "请先在列表里点一行，选中要试看的内容。")
            return
        clip = preview_state["clip"]
        if clip and os.path.exists(clip):
            launch_file(clip)
            return
        preview_btn.configure(state="disabled", text="正在准备试看…")

        def work():
            session = make_session()
            try:
                path = make_preview_clip(item, session, find_ffmpeg(), cancel_flag, log)
                post("clip", (path, item, ""))
            except Exception as exc:
                post("clip", (None, item, f"{type(exc).__name__}: {exc}"))
            finally:
                session.close()

        threading.Thread(target=work, daemon=True).start()

    preview_btn.configure(command=open_preview_clip)
    preview_view.bind("<Double-1>", lambda _e: open_preview_clip())

    def handle_clip(payload):
        path, item, error = payload
        preview_btn.configure(state="normal", text="试看 / 试听（用系统播放器打开）")
        if path:
            preview_state["clip"] = path
            log(f"试看文件已准备好：{os.path.basename(path)}")
            launch_file(path)
        else:
            log(f"试看失败：{error}")
            messagebox.showwarning(APP_NAME, f"试看失败：{error}")

    def launch_file(path):
        try:
            if IS_WIN:
                os.startfile(path)                      # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            messagebox.showwarning(APP_NAME, f"打不开这个文件：{exc}")

    def set_busy(busy):
        state["busy"] = busy
        scan_btn.configure(state="disabled" if busy else "normal")
        go_btn.configure(state="disabled" if busy else "normal")
        stop_btn.configure(state="normal" if busy else "disabled")

    def open_folder(path):
        try:
            os.makedirs(path, exist_ok=True)
            if IS_WIN:
                os.startfile(path)                       # noqa: S606
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as exc:
            messagebox.showwarning(APP_NAME, f"打不开这个文件夹：{exc}")

    def choose_dir():
        chosen = filedialog.askdirectory(title="选择保存位置",
                                         initialdir=dir_var.get() or get_desktop())
        if chosen:
            dir_var.set(chosen)

    # ---------------- 扫描逻辑 ----------------
    def start_scan():
        url = extract_url_from_text(url_var.get())
        if not url:
            messagebox.showinfo(APP_NAME, "没有识别到网址，请粘贴包含 http(s) 的完整链接。")
            return
        url_var.set(url)
        cancel_flag.clear()
        set_busy(True)
        state["items"] = []
        refresh_view()
        progress.configure(mode="indeterminate")
        progress.start(12)
        status_var.set("正在扫描网页…")
        write_log("===== 开始扫描 =====")
        threading.Thread(target=scan_worker, args=(url,), daemon=True).start()

    def stop_progress():
        try:
            progress.stop()
        except Exception:
            pass
        progress.configure(mode="determinate")

    def scan_worker(url):
        session = None
        try:
            direct = classify_url(url)
            if direct:                     # 直接粘贴的就是一个图片 / 音频 / 视频地址
                item = MediaItem(url, direct, guess_name(url, direct, 1), "直接链接", url)
                post("scan_done", ([item], url))
                return
            session = make_session()
            items, final_url = scan_page(session, url, css_var.get(), log, cancel_flag,
                                         original_url=url, browser=current_browser())
            post("scan_done", (items, final_url))
        except requests.exceptions.RequestException as exc:
            post("failed", f"打不开这个网址：{exc}")
        except Cancelled:
            post("failed", "扫描已停止")
        except Exception as exc:
            post("failed", f"扫描出错：{type(exc).__name__}: {exc}")
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass

    def after_scan(payload):
        items, final_url = payload
        state["items"] = items
        refresh_view()
        set_busy(False)
        stop_progress()
        progress.configure(value=0)
        if not items:
            status_var.set("没有找到可下载的媒体文件")
            write_log("没有找到图片 / 音频 / 视频。可以换一个页面再试，"
                      "或者该网页的内容是由脚本动态生成的。")
            return
        write_log(f"扫描完成，共找到 {len(items)} 个文件。")
        write_log("默认全部【没有勾选】。请点每行最前面的方框（或双击整行）勾选要下载的文件，"
                  "也可以用上面的“只选图片 / 只选音频 / 只选视频”批量勾选。")
        status_var.set(f"扫描完成，共 {len(items)} 个文件，默认未勾选，请自行勾选要下载的文件")
        if size_var.get():
            probe_worker(items)

    def probe_worker(items):
        def work():
            from concurrent.futures import ThreadPoolExecutor, as_completed

            def probe_one(item):
                local_session = make_session()
                try:
                    return probe_size(local_session, item, cancel_flag)
                finally:
                    local_session.close()

            with ThreadPoolExecutor(max_workers=8) as pool:
                futures = {pool.submit(probe_one, item): item for item in items}
                done = 0
                for future in as_completed(futures):
                    item = futures[future]
                    try:
                        size, ctype = future.result()
                    except Exception:
                        size, ctype = 0, ""
                    done += 1
                    post("size", (item, size, ctype, done, len(items)))
        threading.Thread(target=work, daemon=True).start()

    def apply_size(payload):
        item, size, ctype, done, total = payload
        if size:
            item.size = size
        if ctype:
            item.ctype = ctype
            if ctype.startswith("image/"):
                item.kind = "image"
            elif ctype.startswith("audio/"):
                item.kind = "audio"
            elif ctype.startswith("video/"):
                item.kind = "video"
        try:
            index = state["view"].index(item)
        except ValueError:
            pass
        else:
            tree.set(str(index), "size", human_size(item.size))
            tree.set(str(index), "kind", KIND_NAME.get(item.kind, "其它"))
        if done == total:
            update_count()

    # ---------------- 下载逻辑 ----------------
    def start_download():
        targets = [item for item in state["items"] if item.sel]
        if not targets:
            messagebox.showinfo(APP_NAME, "还没有勾选任何文件。可以在列表最左侧点一下方框来勾选。")
            return
        folder = dir_var.get().strip() or default_dir
        try:
            os.makedirs(folder, exist_ok=True)
        except Exception as exc:
            messagebox.showerror(APP_NAME, f"保存位置不可用：{exc}")
            return
        cancel_flag.clear()
        os.environ["MG_PRESERVE_ORIGINAL"] = "1" if preserve_var.get() else "0"
        set_busy(True)
        progress.configure(mode="determinate", maximum=len(targets), value=0)
        write_log(f"===== 开始下载 {len(targets)} 个文件，保存到：{folder} =====")
        threading.Thread(target=download_worker, args=(targets, folder), daemon=True).start()

    def download_worker(targets, folder):
        session = make_session()
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            caps = ffmpeg_caps(ffmpeg)
            log("转换引擎已就绪"
                f"（视频编码 {os.path.basename(ffmpeg)}："
                f"{'H.264' if caps.get('x264') else 'MPEG-4'}）。")
        else:
            log("警告：没有找到转换引擎，音频 / 视频只能按原格式保存。")
        ok = fail = 0
        try:
            total = len(targets)
            for index, item in enumerate(targets, 1):
                if cancel_flag.is_set():
                    break

                def on_progress(got, size, item=item, index=index, total=total):
                    if size:
                        frac = min(0.99, got / float(size))
                        post("prog", (index - 1 + frac, total,
                                      f"[{index}/{total}] {item.name}　"
                                      f"{human_size(got)} / {human_size(size)}"))
                    else:
                        post("prog", (index - 1 + 0.5, total,
                                      f"[{index}/{total}] {item.name}　{human_size(got)}"))

                try:
                    path = process_item(item, session, folder, ffmpeg,
                                        cancel_flag, log, on_progress)
                    item.status = path
                    ok += 1
                    log(f"✔ 已保存：{os.path.basename(path)}")
                    post("prog", (index, total, f"[{index}/{total}] 已保存：{os.path.basename(path)}"))
                except Cancelled:
                    log("已停止。")
                    break
                except Exception as exc:
                    fail += 1
                    log(f"✘ 失败：{item.name} —— {exc}")
                    post("prog", (index, total, f"[{index}/{total}] 失败：{item.name}"))
        finally:
            session.close()
            post("download_done", (ok, fail, folder))

    def after_download(payload):
        ok, fail, folder = payload
        set_busy(False)
        status_var.set(f"下载结束：成功 {ok} 个" + (f"，失败 {fail} 个" if fail else ""))
        write_log(f"===== 结束：成功 {ok} 个，失败 {fail} 个 =====")
        if ok and messagebox.askyesno(
                APP_NAME, f"已保存 {ok} 个文件到：\n{folder}\n\n现在打开这个文件夹吗？"):
            open_folder(folder)

    # ---------------- 事件循环 ----------------
    def pump():
        try:
            while True:
                kind, payload = events.get_nowait()
                if kind == "log":
                    write_log(payload)
                elif kind == "prog":
                    done, total, text = payload
                    progress.configure(mode="determinate", maximum=max(total, 1),
                                       value=min(done, total))
                    status_var.set(text)
                elif kind == "scan_done":
                    after_scan(payload)
                elif kind == "size":
                    apply_size(payload)
                elif kind == "preview":
                    token, url, image, text = payload
                    if token == preview_state["token"]:
                        show_preview(url, image, text)
                elif kind == "clip":
                    handle_clip(payload)
                elif kind == "failed":
                    set_busy(False)
                    stop_progress()
                    progress.configure(value=0)
                    status_var.set(payload)
                    write_log(payload)
                elif kind == "download_done":
                    after_download(payload)
        except queue.Empty:
            pass
        root.after(120, pump)

    def on_close():
        if state["busy"] and not messagebox.askyesno(APP_NAME, "任务还没结束，确定要退出吗？"):
            return
        cancel_flag.set()
        root.destroy()

    scan_btn.configure(command=start_scan)
    go_btn.configure(command=start_download)
    root.protocol("WM_DELETE_WINDOW", on_close)
    if auto_close:
        root.after(int(auto_close * 1000), root.destroy)
    pump()
    refresh_view()
    url_entry.focus_set()
    root.mainloop()


def main() -> None:
    import traceback
    if "--selftest" in sys.argv:
        index = sys.argv.index("--selftest")
        sys.exit(selftest(sys.argv[index + 1:]))
    if "--uicheck" in sys.argv:
        index = sys.argv.index("--uicheck")
        target = sys.argv[index + 1] if len(sys.argv) > index + 1 else \
            os.path.join(tempfile.gettempdir(), "mg_uicheck.txt")
        ok = False
        try:
            run_gui(auto_close=3)
            result = "界面构建成功：窗口、列表、按钮全部创建正常"
            ok = True
        except Exception as exc:
            result = f"界面构建失败：{type(exc).__name__}: {exc}"
        try:
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(result)
        except Exception:
            pass
        sys.exit(0 if ok else 1)
    if "--previewtest" in sys.argv:
        index = sys.argv.index("--previewtest")
        sys.exit(preview_selftest(sys.argv[index + 1:]))
    if "--dltest" in sys.argv:
        index = sys.argv.index("--dltest")
        sys.exit(download_test(sys.argv[index + 1:]))
    try:
        run_gui()
    except Exception as exc:
        traceback.print_exc()
        try:
            ctypes.windll.user32.MessageBoxW(None, f"程序启动失败：\n{exc}", APP_NAME, 0x10)
        except Exception:
            pass


def download_test(args) -> int:
    """下载自检：扫描一个网址，挑指定类型的第一个文件试下载。"""
    url = args[0] if args else ""
    out_file = args[1] if len(args) > 1 else \
        os.path.join(tempfile.gettempdir(), "mg_dltest.txt")
    want = args[2] if len(args) > 2 else "video"
    lines = []

    def note(text):
        lines.append(str(text))

    folder = tempfile.mkdtemp(prefix="mgdl_")
    session = None
    success = False
    try:
        session = make_session()
        cancel = threading.Event()
        items, _ = scan_page(session, url, False, note, cancel, original_url=url)
        note(f"扫描到 {len(items)} 个文件")
        targets = [item for item in items if item.kind == want] or items
        if not targets:
            note("没有可下载的目标")
        else:
            item = targets[0]
            note(f"目标：{item.kind}｜{item.name}｜引擎={item.engine}")
            path = process_item(item, session, folder, find_ffmpeg(), cancel, note,
                                lambda got, size: None)
            note(f"下载成功：{os.path.basename(path)}（{os.path.getsize(path)} 字节）")
            success = True
            image, text = build_preview(item, session, find_ffmpeg(), cancel)
            note(f"预览图：{image.size if image is not None else '没有'}")
            note(text)
    except Exception as exc:
        note(f"下载失败：{type(exc).__name__}: {exc}")
    finally:
        if session is not None:
            session.close()
        shutil.rmtree(folder, ignore_errors=True)
    text = "\n".join(lines)
    try:
        with open(out_file, "w", encoding="utf-8") as handle:
            handle.write(text)
    except Exception:
        pass
    print(text)
    return 0 if success else 1


def preview_selftest(args) -> int:
    """打包后的预览自检：对页面里的图片 / 视频 / 音频各生成一次预览。"""
    url = args[0] if args else "https://www.w3schools.com/html/html5_video.asp"
    out_file = args[1] if len(args) > 1 else \
        os.path.join(tempfile.gettempdir(), "mg_previewtest.txt")
    lines = []

    def note(text):
        lines.append(str(text))

    success = False
    try:
        session = make_session()
        cancel = threading.Event()
        ffmpeg = find_ffmpeg()
        items, _ = scan_page(session, url, False, note, cancel, original_url=url)
        folder = tempfile.mkdtemp(prefix="mgprev_")
        done = set()
        for item in items:
            if item.kind in done:
                continue
            done.add(item.kind)
            note(f"预览 {item.kind}：{item.name}")
            image, text = build_preview(item, session, ffmpeg, cancel)
            for line in text.splitlines():
                note("    " + line)
            note(f"    预览图：{image.size if image is not None else '没有取到'}")
            if len(done) >= 3:
                break
        shutil.rmtree(folder, ignore_errors=True)
        session.close()
        note("预览自检结果：通过" if done else "预览自检结果：没有可预览的对象")
        success = bool(done)
    except Exception as exc:
        note(f"预览自检出错：{type(exc).__name__}: {exc}")
    text = "\n".join(lines)
    try:
        with open(out_file, "w", encoding="utf-8") as handle:
            handle.write(text)
    except Exception:
        pass
    print(text)
    return 0 if success else 1


def selftest(args) -> int:
    """打包后的自检入口：扫描一个网页并试下载一张图片，用来确认环境完好。"""
    url = args[0] if args else "https://www.w3schools.com/html/html5_video.asp"
    out_file = args[1] if len(args) > 1 else os.path.join(tempfile.gettempdir(), "mg_selftest.txt")
    lines = []

    def note(text):
        lines.append(str(text))

    success = False
    try:
        note(f"{APP_NAME} v{APP_VER} 自检")
        note(f"运行方式: {'打包 exe' if getattr(sys, '_MEIPASS', None) else '源码'}")
        ffmpeg = find_ffmpeg()
        note(f"转换引擎: {ffmpeg}")
        if ffmpeg:
            note(f"编码能力: {ffmpeg_caps(ffmpeg)}")
        session = make_session()
        cancel = threading.Event()
        items, final = scan_page(session, url, False, note, cancel)
        note(f"扫描到 {len(items)} 个文件（{final}）")
        note(f"默认勾选数量：{sum(1 for i in items if i.sel)}（应为 0）")
        for kind in ("image", "audio", "video"):
            note(f"  {KIND_NAME[kind]}: {len([i for i in items if i.kind == kind])}")
        target = next((i for i in items if i.kind == "image"), None)
        if target:
            folder = tempfile.mkdtemp(prefix="mgtest_")
            try:
                path = process_item(target, session, folder, ffmpeg, cancel, note,
                                    lambda got, size: None)
                note(f"下载并转换成功: {os.path.basename(path)}（{os.path.getsize(path)} 字节）")
                success = True
            finally:
                shutil.rmtree(folder, ignore_errors=True)
        else:
            note("自检失败：这个页面没有任何图片，无法验证下载链路")
        session.close()
        note("自检结果：通过" if success else "自检结果：失败")
    except Exception as exc:
        note(f"自检出错：{type(exc).__name__}: {exc}")

    text = "\n".join(lines)
    try:
        with open(out_file, "w", encoding="utf-8") as handle:
            handle.write(text)
    except Exception:
        pass
    print(text)
    return 0 if success else 1


if __name__ == "__main__":
    main()
