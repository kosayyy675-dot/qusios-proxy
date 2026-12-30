import os, sys, tempfile, unittest
from unittest import mock
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [root, os.path.join(root, "tools")]
os.environ.update(RUN_BOT="0", OTA_MIN_INTERVAL="0")
import app, qdl, ota_fetch
from oplus_ota.protocol import Package

P = Package("v", "X_11.F.01_0001_202501010000", "https://a-cn.allawnfs.com/f.zip", 8, "", "", "Android 15")

class T(unittest.TestCase):
    def test_stable_link_redirects_to_fresh_url(self):
        app._FRESH.clear()
        with mock.patch.object(ota_fetch, "scan_branches", return_value=("ok", [P])) as s:
            c = app.app.test_client()
            r = c.get("/get/PJY110/CN/15"); c.get("/get/PJY110/CN/15")
            self.assertEqual(r.status_code, 302)
            self.assertIn("/dl?url=https%3A", r.headers["Location"])
            s.assert_called_once()
            self.assertEqual(c.get("/get/PJY110/CN/16").status_code, 404)

    def test_downloader_resumes_and_refreshes(self):
        path = os.path.join(tempfile.mkdtemp(), "f.zip")
        open(path, "wb").write(b"1234")
        def resp(code, body=b""):
            r = mock.MagicMock(status_code=code); r.__enter__.return_value = r
            r.iter_content.return_value = [body]; return r
        with mock.patch.object(qdl.requests, "get", side_effect=[resp(403), resp(206, b"5678")]) as g, \
             mock.patch.object(qdl, "find", return_value=P), mock.patch.object(qdl.time, "sleep"):
            self.assertTrue(qdl.download("X", "CN", P, path))
        self.assertEqual(g.call_args.kwargs["headers"]["Range"], "bytes=4-")
        self.assertEqual(open(path, "rb").read(), b"12345678")

unittest.main()
