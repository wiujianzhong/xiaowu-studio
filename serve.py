#!/usr/bin/env python3
import argparse
import json
import os
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer


class HomepageHandler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".webp": "image/webp", ".mp4": "video/mp4"}

    def end_headers(self):
        if getattr(self, "_media_request", False):
            self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        super().end_headers()

    def do_GET(self):
        if self.path == "/health":
            self._media_request = False
            body = json.dumps(
                {"ok": True, "service": "xiaowu-homepage"},
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()

    def send_head(self):
        path = self.translate_path(self.path)
        media_type = self.guess_type(path)
        self._media_request = media_type.startswith(("video/", "audio/")) and os.path.isfile(path)
        self._range_length = None
        if not self._media_request:
            return super().send_head()

        match = re.fullmatch(r"bytes=([0-9]*)-([0-9]*)", self.headers.get("Range", "").strip(), re.I)
        if not match or not any(match.groups()) or "If-Modified-Since" in self.headers:
            return super().send_head()
        try:
            source = open(path, "rb")
        except OSError:
            return super().send_head()
        try:
            stat = os.fstat(source.fileno())
            modified = self.date_time_string(stat.st_mtime)
            if self.headers.get("If-Range", modified) != modified:
                source.close()
                return super().send_head()

            size = stat.st_size
            first, last = match.groups()
            # 大于文件大小的数值足够判断边界，避免转换任意长的整数。
            def bounded_number(digits):
                digits = digits.lstrip("0") or "0"
                return size + 1 if len(digits) > len(str(size)) else int(digits)

            start = bounded_number(first) if first else max(0, size - bounded_number(last))
            end = min(bounded_number(last), size - 1) if first and last else size - 1
            if start > end:
                source.close()
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return None

            source.seek(start)
            self._range_length = end - start + 1
            self.send_response(206)
            self.send_header("Content-Type", media_type)
            self.send_header("Last-Modified", modified)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(self._range_length))
            self.end_headers()
            return source
        except BaseException:
            source.close()
            raise

    def copyfile(self, source, outputfile):
        if self._range_length is None:
            return super().copyfile(source, outputfile)
        remaining = self._range_length
        while remaining:
            chunk = source.read(min(remaining, 64 * 1024))
            if not chunk:
                break
            outputfile.write(chunk)
            remaining -= len(chunk)


def main():
    parser = argparse.ArgumentParser(description="小伍个人主页静态服务")
    parser.add_argument("--port", type=int, default=4006)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), HomepageHandler)
    server.serve_forever()


if __name__ == "__main__":
    main()
