# -*- coding: utf-8 -*-
"""安卓端桥接：把现有媒体解析/预览/下载引擎包装成 Java 可调用的接口。"""
import json
import mimetypes
import os
import sys
import tempfile
import threading
import time
import traceback
import uuid

import media_grabber as mg

_SESSIONS = {}
_CONFIGURED = False


def _emit(callback, method, *args):
    if callback is None:
        return
    try:
        getattr(callback, method)(*args)
    except Exception:
        pass


class _Cancel:
    """把 Java 的 CancelSignal 适配成 Python 的 threading.Event 风格。"""
    def __init__(self, signal):
        self.signal = signal

    def is_set(self):
        if self.signal is None:
            return False
        try:
            return bool(self.signal.isCancelled())
        except Exception:
            return False

    def set(self):
        if self.signal is not None:
            try:
                self.signal.cancel()
            except Exception:
                pass


def configure(ffmpeg_path, lib_dir, cache_dir, files_dir, bin_dir, native_dir):
    """由安卓 Application 在启动时调用，设置内置转换引擎的运行环境。"""
    global _CONFIGURED
    os.environ["MG_MOBILE"] = "1"
    os.environ["MG_FFMPEG"] = ffmpeg_path or ""
    os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(
        p for p in (lib_dir, native_dir) if p)
    os.environ["HOME"] = files_dir or cache_dir or ""
    os.environ["TMPDIR"] = cache_dir or ""
    os.environ["XDG_CACHE_HOME"] = os.path.join(cache_dir or "", "cache")
    if cache_dir:
        tempfile.tempdir = cache_dir
    path_parts = [p for p in (bin_dir, native_dir) if p]
    existing = os.environ.get("PATH", "")
    os.environ["PATH"] = os.pathsep.join(path_parts + ([existing] if existing else []))
    mg._FFMPEG_CACHE[:] = [ffmpeg_path] if ffmpeg_path else []
    _CONFIGURED = True


def diagnostics():
    ffmpeg = mg.find_ffmpeg()
    return json.dumps({
        "version": mg.APP_VER,
        "python": sys.version.split()[0],
        "ffmpeg": ffmpeg or "",
        "caps": mg.ffmpeg_caps(ffmpeg) if ffmpeg else {},
        "configured": _CONFIGURED,
    }, ensure_ascii=False)


def _item_json(index, item):
    try:
        duration = int(item.duration or 0)
    except Exception:
        duration = 0
    return {
        "index": index,
        "name": item.name or "未命名",
        "kind": item.kind,
        "kindName": mg.KIND_NAME.get(item.kind, "媒体"),
        "size": int(item.size or 0),
        "sizeText": mg.human_size(item.size),
        "note": item.note or "",
        "duration": duration,
        "durationText": mg.format_duration(duration),
        "engine": item.engine,
        "selected": False,
    }


def scan(url, options_json, cancel_signal, callback):
    """扫描网址，结果通过 callback.onDone 返回（JSON 字符串）。"""
    session = None
    try:
        options = json.loads(options_json or "{}")
        cookie = (options.get("cookie") or "").strip()
        os.environ["MG_COOKIE_HEADER"] = cookie
        os.environ["MG_COOKIE_ORIGIN_HOST"] = mg.up.urlparse(url).hostname or ""
        scan_css = bool(options.get("scan_css", True))
        probe = bool(options.get("probe_size", True))
        cancel = _Cancel(cancel_signal)
        session = mg.make_session()
        mg.ensure_ffmpeg_on_path(mg.find_ffmpeg())
        log = lambda text: _emit(callback, "onLog", str(text)[:400])
        _emit(callback, "onProgress", 5, "正在打开网页…")
        items, final_url = mg.scan_page(session, url, scan_css, log, cancel,
                                        original_url=url)
        if cancel.is_set():
            _emit(callback, "onDone", json.dumps({"cancelled": True}, ensure_ascii=False))
            return ""
        _emit(callback, "onProgress", 55, f"找到 {len(items)} 个资源，正在读取大小…")
        if probe and items:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            def probe_one(item):
                local_session = mg.make_session()
                try:
                    return mg.probe_size(local_session, item, cancel)
                finally:
                    local_session.close()
            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = {pool.submit(probe_one, item): item
                           for item in items}
                for future in as_completed(futures):
                    if cancel.is_set():
                        break
                    item = futures[future]
                    try:
                        size, ctype = future.result()
                    except Exception:
                        size, ctype = 0, ""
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
        sid = uuid.uuid4().hex
        _SESSIONS[sid] = {"items": items, "session": session, "cookie": cookie,
                          "origin": mg.up.urlparse(url).hostname or "",
                          "url": url, "final": final_url, "created": time.time()}
        if len(_SESSIONS) > 6:                       # 只保留最近几次扫描
            oldest = sorted(_SESSIONS, key=lambda k: _SESSIONS[k]["created"])[0]
            if oldest != sid:
                _SESSIONS.pop(oldest, None)
        counts = {"image": 0, "audio": 0, "video": 0}
        for item in items:
            counts[item.kind] = counts.get(item.kind, 0) + 1
        payload = {
            "ok": True, "session": sid, "finalUrl": final_url,
            "counts": counts,
            "items": [_item_json(i, item) for i, item in enumerate(items)],
        }
        _emit(callback, "onProgress", 100, "识别完成")
        text = json.dumps(payload, ensure_ascii=False)
        _emit(callback, "onDone", text)
        return text
    except Exception as exc:
        message = f"{type(exc).__name__}: {exc}"
        _emit(callback, "onError", message)
        return json.dumps({"ok": False, "error": message}, ensure_ascii=False)
    finally:
        if session is not None and not any(s.get("session") is session
                                           for s in _SESSIONS.values()):
            try:
                session.close()
            except Exception:
                pass


def _get(sid):
    entry = _SESSIONS.get(sid)
    if not entry:
        raise RuntimeError("这次扫描结果已失效，请重新扫描")
    os.environ["MG_COOKIE_HEADER"] = entry.get("cookie", "")
    os.environ["MG_COOKIE_ORIGIN_HOST"] = entry.get("origin", "")
    return entry


def preview(sid, index, png_path, cancel_signal, callback):
    """生成预览图（图片缩略图 / 视频截图 / 音频波形）并保存为 PNG。"""
    try:
        entry = _get(sid)
        item = entry["items"][int(index)]
        cancel = _Cancel(cancel_signal)
        image, text = mg.build_preview(item, entry["session"], mg.find_ffmpeg(), cancel)
        if image is not None and png_path:
            os.makedirs(os.path.dirname(png_path), exist_ok=True)
            image.save(png_path, "PNG")
        payload = {"ok": True, "image": png_path if image is not None else "",
                   "text": text, "kind": item.kind, "name": item.name}
        _emit(callback, "onDone", json.dumps(payload, ensure_ascii=False))
    except Exception as exc:
        _emit(callback, "onError", f"预览失败：{type(exc).__name__}: {exc}")


def preview_clip(sid, index, cancel_signal, callback):
    """生成“试看/试听”用的临时文件，返回本地路径供系统播放器打开。"""
    try:
        entry = _get(sid)
        item = entry["items"][int(index)]
        cancel = _Cancel(cancel_signal)
        log = lambda text: _emit(callback, "onLog", str(text)[:400])
        _emit(callback, "onProgress", 10, "正在准备试看…")
        path = mg.make_preview_clip(item, entry["session"], mg.find_ffmpeg(),
                                    cancel, log)
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        _emit(callback, "onDone", json.dumps({
            "ok": True, "path": path, "mime": mime, "name": os.path.basename(path)
        }, ensure_ascii=False))
    except Exception as exc:
        _emit(callback, "onError", f"试看失败：{type(exc).__name__}: {exc}")


def _mime_for(path):
    ext = os.path.splitext(path)[1].lower()
    return {
        ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
        ".webp": "image/webp", ".m4a": "audio/mp4", ".wav": "audio/wav",
        ".flac": "audio/flac", ".ogg": "audio/ogg", ".m3u8": "application/x-mpegURL",
    }.get(ext, mimetypes.guess_type(path)[0] or "application/octet-stream")


def download(sid, indices_json, stage_dir, cancel_signal, callback, preserve_original=False):
    """下载并转换选中的项目，全部写入 stage_dir，由安卓端搬到系统“下载”目录。"""
    try:
        entry = _get(sid)
        os.environ["MG_PRESERVE_ORIGINAL"] = "1" if preserve_original else "0"
        indices = [int(i) for i in json.loads(indices_json)]
        items = [entry["items"][i] for i in indices]
        os.makedirs(stage_dir, exist_ok=True)
        cancel = _Cancel(cancel_signal)
        log = lambda text: _emit(callback, "onLog", str(text)[:400])
        ffmpeg = mg.find_ffmpeg()
        files, failed = [], []
        total = len(items)
        _emit(callback, "onProgress", 0, f"准备下载 {total} 个文件…")
        for pos, item in enumerate(items):
            if cancel.is_set():
                break
            prefix = f"[{pos + 1}/{total}] {item.name}"
            _emit(callback, "onProgress", int(pos / max(total, 1) * 100), prefix)

            def progress(got, size, pos=pos, total=total, name=item.name):
                frac = min(0.99, got / float(size)) if size else 0.45
                percent = int((pos + frac) / max(total, 1) * 100)
                _emit(callback, "onProgress", min(percent, 99), name)

            try:
                path = mg.process_item(item, entry["session"], stage_dir, ffmpeg,
                                       cancel, log, progress)
                files.append({"name": os.path.basename(path), "path": path,
                              "size": os.path.getsize(path), "mime": _mime_for(path)})
            except mg.Cancelled:
                break
            except Exception as exc:
                failed.append({"name": item.name, "error": f"{type(exc).__name__}: {exc}"})
        payload = {"ok": True, "files": files, "failed": failed,
                   "cancelled": cancel.is_set()}
        _emit(callback, "onProgress", 100, "下载完成")
        _emit(callback, "onDone", json.dumps(payload, ensure_ascii=False))
    except Exception as exc:
        _emit(callback, "onError", f"下载失败：{type(exc).__name__}: {exc}\n"
                              + traceback.format_exc()[-500:])


def cleanup(sid):
    entry = _SESSIONS.pop(sid, None)
    if entry:
        try:
            entry["session"].close()
        except Exception:
            pass
    return "ok"
