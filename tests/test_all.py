import asyncio, os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(sys.path[0]); os.environ.update(RUN_BOT="0", ADMIN_ID="1", OTA_MIN_INTERVAL="0")
import httpx, requests
import app, bot, discovery, ota_fetch as of
from oplus_ota.protocol import OtaError, Package

def pkg(v, android="Android14"):
    return Package(f"V{v}", v, "https://a.allawnfs.com/x.zip", 100, "", "", android)
def run(c): return asyncio.run(c)
B = "PGP110_11.A.01_0001_202401010000"
S = "PGP110_11.A.02_0001_202402010000"
M = "PGP110_11.C.01_0001_202501010000"

class T(unittest.TestCase):
    def setUp(self): of._CACHE.clear(); of.BACKOFF = 0
    def chain(self, **kw):
        return of.check_chain("PGP110", "CN", 14, kw.get("start", B))
    def test_search_known(self): self.assertIn("PGP110", bot.search_models("PGP110"))
    def test_unknown(self):
        self.assertEqual(bot.search_models("ZZZ999"), [])
        self.assertEqual(of.status_of("ZZZ999"), "Unsupported")
    def test_region(self): self.assertEqual(of.check_chain("PGP110", "EU")[0], "unsupported")
    def test_general_query_with_nv_reaches_server(self):
        with mock.patch.object(of, "query", side_effect=OtaError("no update offered")) as q:
            self.assertEqual(of.check_chain("PGP110", "CN")[0], "no_update"); q.assert_called_once()
    def test_network(self):
        with mock.patch.object(of, "query", side_effect=httpx.ConnectError("x")) as q:
            self.assertEqual(self.chain()[0], "network_error"); self.assertEqual(q.call_count, 3)
    def test_security_then_major(self):
        with mock.patch.object(of, "query", side_effect=[pkg(S), pkg(M), OtaError("no update offered")]):
            self.assertEqual([p.ota_version for p in self.chain()[1]], [S, M])
    def test_loop_and_downgrade(self):
        with mock.patch.object(of, "query", side_effect=[pkg(S), pkg(B)]):
            self.assertEqual(len(self.chain()[1]), 1)
    def test_expired_link_and_range(self):
        r = mock.Mock(status_code=403, headers={"Content-Range": "bytes 0-1/9"})
        r.raw.stream.return_value = [b"no"]
        with mock.patch.object(requests.Session, "get", return_value=r) as g:
            res = app.app.test_client().get("/dl?url=https://a.allawnfs.com/x", headers={"Range": "bytes=0-1"})
        self.assertEqual(res.status_code, 403)
        self.assertEqual(g.call_args.kwargs["headers"], {"Range": "bytes=0-1"})
    def test_ssrf(self):
        c = app.app.test_client()
        for u in ("https://evil.com/x", "https://allawnfs.com.evil.com/x", "https://u@a.allawnfs.com/x"):
            self.assertEqual(c.get("/dl", query_string={"url": u}).status_code, 403)
    def test_gemini_timeout(self):
        with mock.patch.dict(os.environ, GEMINI_KEY="k"), mock.patch.object(bot.requests, "post", side_effect=requests.Timeout):
            self.assertTrue(bot.ask_gemini("hi").startswith("AI_ERROR"))
    def test_admin(self):
        u = mock.Mock(); u.effective_user.id = 2; u.message.reply_text = mock.AsyncMock()
        with mock.patch.object(bot, "save_version") as s:
            run(bot.add_cmd(u, mock.Mock(args=["PGP110", "https://a.allawnfs.com/x"]))); s.assert_not_called()
    def test_subscription(self):
        b = mock.Mock(); b.get_chat_member = mock.AsyncMock(return_value=mock.Mock(status="left"))
        self.assertFalse(run(bot.is_sub(b, 2)))
        b.get_chat_member.side_effect = Exception
        self.assertFalse(run(bot.is_sub(b, 2)))

    def test_registry_failure_is_not_unsupported(self):
        with mock.patch.object(discovery, "REGISTRY", "/tmp/reg_test.json"):
            if os.path.exists("/tmp/reg_test.json"): os.remove("/tmp/reg_test.json")
            self.assertEqual(discovery.record("PGP110", "CN", "network_error")["state"], "inconclusive")
            discovery.record("PGP110", "CN", "no_update")
            self.assertEqual(discovery.record("PGP110", "CN", "server_error")["state"], "answered_no_offer")
    def test_scan_stops_after_failures(self):
        with mock.patch.object(discovery, "REGISTRY", "/tmp/reg_scan.json"), \
             mock.patch.object(of, "check_chain", return_value=("network_error", [])) as q:
            if os.path.exists("/tmp/reg_scan.json"): os.remove("/tmp/reg_scan.json")
            run(discovery.scan(limit=30))
            self.assertLessEqual(q.call_count, 6)

    def test_verified_lists(self):
        codes = [c for b in ("OPPO", "REALME", "ONEPLUS") for c in bot.verified_codes(b)]
        self.assertEqual(sorted(codes), sorted(bot.VERIFIED))
        for c in codes:
            kb = bot.verified_region_kb(c).inline_keyboard
            self.assertEqual(len(kb) - 1, len(bot.VERIFIED[c]["regions"]), c)
            self.assertLessEqual(len(f"ver_{c}_GLO_16".encode()), 64)

    def test_no_android_downgrade(self):
        with mock.patch.object(of, "query", return_value=pkg(S, "Android 13")):
            self.assertEqual(self.chain(), ("no_update", []))

    def test_manual_query_any_model(self):
        old, new = "CPH9999_11.F.01_0001_202501010000", "CPH9999_11.H.01_0001_202601010000"
        with mock.patch.object(of, "query", return_value=pkg(new, "Android 16")) as q:
            self.assertEqual(of.manual_query("CPH9999", "EU", old)[0], "ok")
            self.assertEqual(q.call_args.args[4], 15)
        self.assertEqual(of.manual_query("CPH9999", "EU", "junk")[0], "bad_input")

    def test_scan_orders_branches(self):
        a = pkg("RMX3842_11.A.50_0001_202401010000", "Android 14")
        c = pkg("RMX3842_11.C.20_0001_202501010000", "Android 15")
        none = OtaError("no update offered")
        with mock.patch.object(of, "query", side_effect=[c, a, a, none, none]):
            status, found = of.scan_branches("RMX3842", "IN")
        self.assertEqual((status, found), ("ok", [a, c]))

unittest.main()
