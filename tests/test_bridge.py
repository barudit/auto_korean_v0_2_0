"""No Argos, network download or actual game required."""
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "companion"))
from bridge import MAX_TEXT_BYTES, MAX_BODY, DEMO, LocalServer, TranslationService, source_language, valid_translation


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.calls = []
        def backend(lang, text):
            self.calls.append((lang, text))
            return DEMO.get(text)
        self.path = Path(self.temp.name) / "cache.db"
        self.service = TranslationService(backend, self.path, {"Moonlit Workshop": "사용자 작업장"}, "test")
        self.server = LocalServer(("127.0.0.1", 0), self.service)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.service.work.join()
        self.service.close()
        self.temp.cleanup()

    def request(self, path, body=None, headers=None):
        req = urllib.request.Request(self.url + path, data=body, headers=headers or {})
        with urllib.request.urlopen(req, timeout=3) as response:
            return json.loads(response.read())

    def lookup(self, *texts):
        return self.request("/v1/lookup", json.dumps({"texts": texts}, ensure_ascii=False).encode())["results"]

    def eventually(self, text):
        for _ in range(100):
            result = self.lookup(text)[0]
            if result["state"] != "pending":
                return result
            time.sleep(0.01)
        self.fail("worker did not finish")

    def test_rimuru_native_wrap_inside_number_uses_only_reviewed_source(self):
        source='魔素/10，耗魔10。';target='마소/10, 소모 마소10.'
        self.service.memory.put('CUSTOM_UI.REVIEWED.RIMURU.GUIDE.SEGMENT.X',source,target,'zh','approved','Human reviewed native source')
        wrapped='魔素/1\n0，耗魔10。'
        context='CUSTOM_UI.Text.GuidePage.RimuruGuideBook.Controls'
        result=self.service.lookup(wrapped,context)
        self.assertEqual(result['text'],target)
        self.assertTrue(result['native_soft_wrap'])
        self.assertIsNone(self.service.memory.get(context,wrapped))
        other=self.service.lookup(wrapped,'CUSTOM_UI.Text.OtherBook')
        self.assertNotEqual(other.get('state'),'ready')
        unreviewed=self.service.lookup('未知/1\n0','CUSTOM_UI.Text.RimuruGuideBook')
        self.assertNotEqual(unreviewed.get('state'),'ready')

    def test_wet_item_keeps_complete_reviewed_name_with_punctuation(self):
        self.service.memory.put('STRINGS.NAMES.RIMURU_STOMACH_SPACE','胃袋·星界囊','위장 · 별의 주머니','zh','approved','Existing reviewed item')
        source='물 묻은 胃袋·星界囊';context='CUSTOM_UI.Text.Hoverer'
        result=self.service.lookup(source,context)
        self.assertEqual(result['text'],'물 묻은 위장 · 별의 주머니')
        self.assertFalse(result['reviewed'])
        self.assertEqual(self.service.memory.get(context,source)['status'],'draft')
        self.assertEqual(self.calls,[])
        other=self.service.lookup(source,'STRINGS.CHARACTERS.RIMURU.DESCRIBE.X')
        self.assertNotEqual(other.get('text'),result['text'])

    def test_language_filters(self):
        self.assertEqual(source_language("Crystal Lantern"), "en")
        self.assertEqual(source_language("水晶灯"), "zh")
        self.assertEqual(source_language("水晶ランタン"), "ja")
        for s in ("수정 등불", "Attack %s", "mods/foo", "raw_key", "http://x", "{name}", "<b>Hello</b>", "123", "a", "x" * (MAX_TEXT_BYTES+1), "Привет"):
            self.assertIsNone(source_language(s), s)
        self.assertTrue(valid_translation("수정 등불"))
        self.assertFalse(valid_translation("English"))

    def test_health_and_queue_cache_dedup(self):
        self.assertEqual(self.request("/health")["protocol"], 2)
        self.lookup("Crystal Lantern", "Crystal Lantern")
        self.assertEqual(self.eventually("Crystal Lantern"), {"state": "review"})
        self.assertEqual(self.calls.count(("en", "Crystal Lantern")), 1)
        self.assertEqual(self.lookup("Crystal Lantern")[0]["state"], "review")
        # A fresh service with the same DB must not run inference again.
        def should_not_translate(*_):
            raise AssertionError("cache missed")
        second = TranslationService(should_not_translate, self.path, {}, "test")
        self.assertEqual(second.lookup("Crystal Lantern")["state"], "review")
        second.close()

    def test_glossary_and_fallback(self):
        self.assertEqual(self.lookup("Moonlit Workshop")[0], {"state": "ready", "text": "사용자 작업장"})
        self.assertEqual(self.lookup("한글 유지", "Use %s"), [{"state": "skip"}, {"state": "skip"}])
        self.assertEqual(self.eventually("Unknown synthetic label"), {"state": "review"})

    def test_context_http_items(self):
        self.service.memory.put('STRINGS.NAMES.X','Crystal Lantern','검수한 이름','en','approved','reviewed')
        body=json.dumps({'items':[{'context':'STRINGS.NAMES.X','text':'Crystal Lantern'},{'context':'STRINGS.NAMES.Y','text':'Crystal Lantern'}]}).encode()
        result=self.request('/v1/lookup',body)['results']
        self.assertEqual(result[0],{'state':'ready','text':'검수한 이름'})
        self.assertEqual(result[1],{'state':'ready','text':'검수한 이름'})
        self.assertEqual(self.service.memory.get('STRINGS.NAMES.Y','Crystal Lantern')['status'],'approved')

    def test_bad_requests_and_browser_origin(self):
        for path, data, headers, status in [
            ("/v1/lookup", b"bad", {}, 400),
            ("/v1/lookup", b'{"texts":[]}', {}, 400),
            ("/v1/lookup", b'{"texts":[1]}', {}, 400),
            ("/v1/lookup", b"x" * (MAX_BODY+1), {}, 413),
            ("/v1/lookup", b'{"texts":["a"]}', {"Origin": "https://example.com"}, 403),
            ("/health", None, {"Host": "evil.example"}, 403),
            ("/missing", None, {}, 404),
        ]:
            with self.assertRaises(urllib.error.HTTPError) as err:
                self.request(path, data, headers)
            self.assertEqual(err.exception.code, status, (path, status))


if __name__ == "__main__":
    unittest.main(verbosity=2)
