# -*- coding: utf-8 -*-
"""离线安全/边界/格式保持测试。可被 unittest 或 pytest 执行。"""
import importlib.util
import os
from pathlib import Path
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = [
    ROOT / "网址媒体下载器-源码.py",
    ROOT / "app" / "media_grabber.py",
]
SOURCE = next((path for path in CANDIDATES if path.exists()), None)
if SOURCE is None:
    raise RuntimeError("找不到 media_grabber 源码")
spec = importlib.util.spec_from_file_location("media_grabber_under_test", SOURCE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class FakeResponse:
    def __init__(self, status=200, headers=None, body=b"", payload=None):
        self.status_code = status
        self.headers = headers or {}
        self._body = body
        self._payload = payload
        self.url = ""
        self.encoding = "utf-8"
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def iter_content(self, _size):
        yield self._body

    def json(self):
        if self._payload is None:
            raise ValueError("response has no JSON payload")
        return self._payload

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, responses):
        self.calls = []
        self.responses = list(responses)

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        response = self.responses.pop(0)
        response.url = url
        return response


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self._allow = mod.ALLOW_PRIVATE_URLS

    def tearDown(self):
        mod.ALLOW_PRIVATE_URLS = self._allow

    def test_share_text_extracts_real_url(self):
        text = "【测试视频标题】 https://b23.tv/7W9qT3F"
        self.assertEqual(mod.extract_url_from_text(text), "https://b23.tv/7W9qT3F")

    def test_normalize_rejects_embedded_credentials(self):
        self.assertIsNone(mod.normalize_url("https://user:pass@example.com/a.jpg",
                                             "https://example.com/"))

    def test_safe_request_strips_sensitive_headers_on_cross_host_redirect(self):
        session = FakeSession([
            FakeResponse(302, {"Location": "https://cdn.example.net/final"}),
            FakeResponse(200, {}, b"ok"),
        ])
        mod.ALLOW_PRIVATE_URLS = True
        response = mod.safe_request(
            session, "GET", "https://example.com/start",
            headers={"Cookie": "a=b", "Authorization": "secret",
                     "Referer": "https://example.com/"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(session.calls), 2)
        second_headers = session.calls[1][2]["headers"]
        for key in ("Cookie", "Authorization", "Referer"):
            self.assertNotIn(key, second_headers)

    def test_safe_request_rejects_loopback(self):
        with self.assertRaises(mod.UnsafeURL):
            mod.safe_request(FakeSession([]), "GET", "http://127.0.0.1/file.jpg")

    def test_bilibili_warms_cookie_session_before_calling_apis(self):
        info = {
            "code": 0,
            "data": {"title": "测试视频", "duration": 10,
                     "pages": [{"cid": 123, "part": "正片", "duration": 10}]},
        }
        play = {
            "code": 0,
            "data": {"dash": {
                "video": [{"baseUrl": "https://video.example/avc.m4s",
                           "codecs": "avc1.64001f", "bandwidth": 1000}],
                "audio": [{"baseUrl": "https://audio.example/audio.m4s",
                           "bandwidth": 128000}],
            }},
        }
        session = FakeSession([
            FakeResponse(200, {}, b"<html></html>"),
            FakeResponse(200, payload=info),
            FakeResponse(200, payload=play),
        ])
        mod.ALLOW_PRIVATE_URLS = True
        logs = []
        items = mod.bilibili_items(
            session, "https://www.bilibili.com/video/BV1bJUhz6Evi/",
            "https://www.bilibili.com/video/BV1bJUhz6Evi/", logs.append,
            threading.Event(),
        )
        self.assertEqual(session.calls[0][1], "https://www.bilibili.com/")
        self.assertIn("api.bilibili.com/x/web-interface/view", session.calls[1][1])
        self.assertIn("api.bilibili.com/x/player/playurl", session.calls[2][1])
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].audio_url, "https://audio.example/audio.m4s")
        self.assertTrue(session.responses == [])

    def test_download_file_is_bounded_and_closes_response(self):
        response = FakeResponse(200, {"Content-Length": "3",
                                      "Content-Type": "image/png"}, b"abc")

        class DownloadSession:
            def request(self, method, url, **kwargs):
                return response

        item = mod.MediaItem("https://example.com/a.png", "image", "a.png")
        mod.ALLOW_PRIVATE_URLS = True
        with tempfile.TemporaryDirectory() as folder:
            target = str(Path(folder) / "source.bin")
            mod.download_file(DownloadSession(), item, target,
                              threading.Event(), lambda *_: None)
            self.assertEqual(Path(target).read_bytes(), b"abc")
            self.assertTrue(response.closed)

    def test_download_limit_rejects_oversized_file(self):
        response = FakeResponse(200, {"Content-Length": str(mod.MAX_DOWNLOAD_BYTES + 1)},
                                b"")

        class DownloadSession:
            def request(self, method, url, **kwargs):
                return response

        item = mod.MediaItem("https://example.com/big.mp4", "video", "big.mp4")
        mod.ALLOW_PRIVATE_URLS = True
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(RuntimeError):
                mod.download_file(DownloadSession(), item,
                                  str(Path(folder) / "x.bin"),
                                  threading.Event(), lambda *_: None)
            self.assertTrue(response.closed)

    def test_safe_stem_handles_reserved_name(self):
        self.assertEqual(mod.safe_stem("CON.txt", "media"), "_CON")

    def test_cookie_is_scoped_to_origin_site(self):
        header = "sid=secret"
        self.assertEqual(mod.scoped_cookie_header(header, "https://api.example.com/x",
                                                  "www.example.com"), header)
        self.assertEqual(mod.scoped_cookie_header(header, "https://cdn.other.net/x",
                                                  "www.example.com"), "")

    def test_animated_gif_and_transparent_png_are_preserved(self):
        try:
            from PIL import Image
        except Exception:
            self.skipTest("Pillow 未安装")
        with tempfile.TemporaryDirectory() as folder:
            frames = [Image.new("RGB", (16, 16), (255, 0, 0)),
                      Image.new("RGB", (16, 16), (0, 255, 0))]
            gif = Path(folder) / "src_gif"
            frames[0].save(gif, format="GIF", save_all=True, append_images=frames[1:],
                           duration=100, loop=0)
            item = mod.MediaItem("https://example.com/a.gif", "image", "a.gif")
            out = mod.convert_image(str(gif), folder, item, lambda *_: None)
            self.assertTrue(out.lower().endswith(".gif"))

            png = Path(folder) / "src_png"
            Image.new("RGBA", (8, 8), (255, 0, 0, 90)).save(png, format="PNG")
            item = mod.MediaItem("https://example.com/a.png", "image", "a.png")
            out = mod.convert_image(str(png), folder, item, lambda *_: None)
            self.assertTrue(out.lower().endswith(".png"))

    def test_lossless_flac_is_not_reencoded(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "src"
            src.write_bytes(b"fLaC" + b"\x00" * 64)
            item = mod.MediaItem("https://example.com/a.flac", "audio", "a.flac")
            out = mod.convert_audio(str(src), folder, item, None,
                                    threading.Event(), lambda *_: None)
            self.assertTrue(out.lower().endswith(".flac"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
