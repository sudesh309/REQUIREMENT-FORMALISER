"""Entry points answer error paths and bad arguments cleanly.

``send_error()`` logs ``(code, message)`` through ``log_message``; the studio's
quieter ``log_message`` assumed a request line and raised, so a 404 closed the
connection without a response. The shared test harness replaces
``log_message``, so this test runs the real handler.
"""
import http.client
import threading
import unittest

from webapp import server as web


class RealHandlerErrorPathTest(unittest.TestCase):

    def setUp(self):
        self.httpd = web.ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def _get(self, path):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def test_unknown_api_route_gets_404(self):
        status, _ = self._get("/api/no-such-route")
        self.assertEqual(status, 404)

    def test_missing_static_file_gets_404(self):
        status, _ = self._get("/static/no-such-file.js")
        self.assertEqual(status, 404)

    def test_log_message_accepts_error_arguments(self):
        handler = web.Handler.__new__(web.Handler)
        handler.client_address = ("127.0.0.1", 0)
        handler.log_message("code %d, message %s", 404, "Not Found")


if __name__ == "__main__":
    unittest.main()


class CliArgumentsTest(unittest.TestCase):

    def test_help_and_missing_file(self):
        import contextlib
        import io
        from engine import cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["--help"]), 0)
        self.assertIn("usage", out.getvalue())
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["/no/such/model.sysml"]), 2)
