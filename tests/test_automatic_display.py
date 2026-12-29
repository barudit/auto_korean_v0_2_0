import sys,json,tempfile,threading,unittest,urllib.request,time
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'companion'))
from runtime_paths import RUNTIME
from translation_memory import Memory
from bridge import TranslationService,LocalServer
import continual_learning as learning

class AutomaticDisplayTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(dir=RUNTIME/'temp');self.root=Path(self.temp.name)
        self.service=TranslationService(lambda l,t:'임시 번역',self.root/'cache.db',{},show_drafts=True)
    def tearDown(self):self.service.close();self.temp.cleanup()
    def test_draft_is_displayed_but_not_used_as_training_label(self):
        self.service.lookup('New label','STRINGS.NAMES.TEST');self.service.work.join()
        result=self.service.lookup('New label','STRINGS.NAMES.TEST')
        self.assertEqual(result,{'state':'ready','text':'임시 번역','reviewed':False})
        self.assertEqual(self.service.memory.get('STRINGS.NAMES.TEST','New label')['status'],'draft')
        self.service.memory.export(self.root/'export')
        self.assertEqual((self.root/'export/training.jsonl').read_text('utf-8'),'')
    def test_layout_reports_only_valid_counts(self):
        from dashboard import render
        self.service.contact(dict(name='dst_auto_korean',version='0.4.6',layout=dict(fit=7,overflow=2,label='private')))
        self.service.contact(dict(name='dst_auto_korean',version='0.4.6',layout=dict(fit=False,overflow=-2)))
        status=self.service.health()
        self.assertEqual(status['layout'],dict(fit=7,overflow=2))
        self.assertIn('공간 부족 의심 2',render(status))
        self.assertIn('공간 부족 의심 -',render(dict(status,game_connected=False)))
    def test_semantic_audit_does_not_modify_translations(self):
        from translation_rules import profile_id
        m=self.service.memory
        c,s,t='STRINGS.CHARACTERS.WENDY.DESCRIBE.TENT','A forest','낯선 숲'
        m.put(c,s,t,'en')
        m.set_semantic_flags([dict(source=s,target=t,context=profile_id(c))])
        def exported():
            m.export(self.root)
            return json.loads((self.root/'review_queue.jsonl').read_text('utf8'))
        self.assertIn('원문과 뜻이 다를 가능성',exported()['review_reasons'])
        self.assertEqual(m.get(c,s)['target'],t)
        self.assertIsNone(m.get_hold(c,s))
        m.put(c,s,'숲속','en')
        self.assertNotIn('원문과 뜻이 다를 가능성',exported()['review_reasons'])
        m.put(c,s,t,'en','approved','reviewed')
        m.export(self.root)
        self.assertEqual((self.root/'review_queue.jsonl').read_text('utf8'),'')
        self.assertEqual(json.loads((self.root/'training.jsonl').read_text('utf8'))['target'],t)
    def test_preview_can_be_disabled(self):
        self.service.memory.put('A','New label','임시 번역','en')
        self.service.show_drafts=False
        self.assertEqual(self.service.lookup('New label','A'),{'state':'review'})
    def test_review_hold_blocks_preview(self):
        self.service.memory.put('A','New label','임시 번역','en')
        self.service.memory.hold('A','New label','임시 번역','en','review required')
        self.assertEqual(self.service.lookup('New label','A'),{'state':'review'})
    def test_mismatched_numbers_never_display(self):
        self.assertEqual(self.service.draft_response('Gain 10','A','20 획득'),{'state':'review'})
    def test_approved_name_wins_over_old_machine_draft(self):
        self.service.memory.put('STRINGS.NAMES.ILUNETH_MAGIC_HAT','魔法帽','매직 모자.','zh')
        self.service.memory.put('STRINGS.NAMES.ILUNETH_MAGIC_HAT','魔法帽','마법 모자','zh','approved','verified current source and existing reviewed name')
        self.assertEqual(self.service.lookup('魔法帽','STRINGS.NAMES.ILUNETH_MAGIC_HAT')['text'],'마법 모자')
    def test_actual_http_heartbeat_changes_connection_status(self):
        self.assertFalse(self.service.health()['game_connected'])
        server=LocalServer(('127.0.0.1',0),self.service)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            url='http://127.0.0.1:'+str(server.server_port)+'/v1/lookup'
            body=json.dumps({'heartbeat':True,'client':{'name':'dst_auto_korean','version':'0.2.3'}}).encode()
            result=json.load(urllib.request.urlopen(urllib.request.Request(url,body,{'Content-Type':'application/json'}),timeout=3))
            self.assertEqual(result['status'],'connected');self.assertTrue(self.service.health()['game_connected'])
            self.assertEqual(self.service.health()['client_version'],'0.2.3')
            self.service.last_game_contact=time.time()-100
            self.assertFalse(self.service.health()['game_connected'])
        finally:server.shutdown();thread.join();server.server_close()
    def test_exact_reviewed_item_is_reused_for_changed_key(self):
        self.service.memory.put('STRINGS.NAMES.OLD','Known label','검수 이름','en','approved','reviewed')
        self.service.memory.put('STRINGS.NAMES.NEW','Known label','초벌 이름','en')
        result=self.service.lookup('Known label','STRINGS.NAMES.NEW')
        self.assertEqual(result['text'],'검수 이름')
        self.assertEqual(self.service.memory.get('STRINGS.NAMES.NEW','Known label')['status'],'approved')
    def test_reviewed_item_name_reused_by_dynamic_text_widget(self):
        m=self.service.memory
        m.put('STRINGS.NAMES.HAT','Magic hat','마법 모자','en','approved','reviewed item')
        m.put('CUSTOM_UI.Text.HUD','Magic hat','매직 모자','en')
        self.assertEqual(self.service.lookup('Magic hat','CUSTOM_UI.Text.HUD')['text'],'마법 모자')
    def test_owner_specific_button_preferred_over_other_mod_caption(self):
        m=self.service.memory
        m.put('CUSTOM_UI.REVIEWED.ILUNETH_WINDOWS','Previous','이전','en','approved','reviewed')
        m.put('CUSTOM_UI.REVIEWED.TREE_FLOWERS','Previous','새 소식','en','approved','reviewed')
        self.assertEqual(m.reusable_approved('CUSTOM_UI.Text.IlunethFortuneReset','Previous')['target'],'이전')
        self.assertIsNone(m.reusable_approved('CUSTOM_UI.Text.UnknownScreen','Previous'))
    def test_ambiguous_or_held_name_not_reused_by_ui(self):
        m=self.service.memory
        m.put('STRINGS.NAMES.A','Crystal','수정','en','approved','reviewed')
        m.put('STRINGS.NAMES.B','Crystal','크리스털','en','approved','reviewed')
        self.assertIsNone(m.reusable_approved('CUSTOM_UI.Text.HUD','Crystal'))
        m.hold('STRINGS.NAMES.B','Crystal','크리스털','en','hold',force=True)
        self.assertEqual(m.reusable_approved('CUSTOM_UI.Text.HUD','Crystal')['target'],'수정')

    def test_wrapped_chinese_ui_reuses_full_reviewed_caption(self):
        m=self.service.memory
        m.put('CUSTOM_UI.REVIEWED.ILUNETH','星辰守护秘典','별빛 수호 비전서','zh','approved','reviewed')
        self.assertEqual(m.reusable_approved('CUSTOM_UI.Text.IlunethBook','星辰守护\n秘典')['target'],'별빛 수호 비전서')
        self.assertIsNone(m.reusable_approved('STRINGS.CHARACTERS.ILUNETH.X','星辰守护\n秘典'))

    def test_ambiguous_reviewed_item_and_other_speaker_are_not_reused(self):
        m=self.service.memory
        m.put('STRINGS.NAMES.A','Ambiguous label','첫째 이름','en','approved','reviewed')
        m.put('STRINGS.NAMES.B','Ambiguous label','둘째 이름','en','approved','reviewed')
        self.assertIsNone(m.reusable_approved('STRINGS.NAMES.NEW','Ambiguous label'))
        m.put('STRINGS.CHARACTERS.WILSON.DESCRIBE.X','Shared speech','윌슨 말투','en','approved','reviewed')
        self.assertIsNone(m.reusable_approved('STRINGS.CHARACTERS.WILLOW.DESCRIBE.X','Shared speech'))
    def test_start_seed_reuses_only_explicit_approved_pairs_and_preserves_edits(self):
        import reviewed_bootstrap as bootstrap
        seed=self.root/'reviewed_memory.jsonl'
        rows=[{'context':'A','source':'Existing seed','target':'기존 검수','lang':'en','status':'approved','provenance':'reviewed'},
              {'context':'B','source':'New seed','target':'새 검수','lang':'en','status':'approved','provenance':'reviewed'},
              {'context':'C','source':'Machine seed','target':'초벌 번역','lang':'en','status':'draft','provenance':'local model'}]
        seed.write_text(''.join(json.dumps(r)+'\n'for r in rows),encoding='utf-8')
        m=Memory(self.root/'cache_reviewed.sqlite3');m.put('A','Existing seed','나중에 고친 검수','en','approved','reviewed locally');m.close()
        with patch.object(bootstrap,'STORE',self.root),patch.object(bootstrap,'__file__',str(self.root/'bootstrap.py')):
            self.assertEqual(bootstrap.seed_reviewed()['imported'],1)
            self.assertEqual(bootstrap.seed_reviewed()['reason'],'unchanged')
        m=Memory(self.root/'cache_reviewed.sqlite3')
        try:
            self.assertEqual(m.get('A','Existing seed')['target'],'나중에 고친 검수')
            self.assertEqual(m.get('B','New seed')['status'],'approved')
            self.assertIsNone(m.get('C','Machine seed'))
        finally:m.close()
    def test_background_service_can_stop_without_keyboard(self):
        self.service.mode='background'
        server=LocalServer(('127.0.0.1',0),self.service)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            self.assertEqual(self.service.health()['mode'],'background')
            request=urllib.request.Request('http://127.0.0.1:'+str(server.server_port)+'/v1/control/stop',json.dumps({'action':'stop'}).encode(),{'Content-Type':'application/json'})
            response=json.load(urllib.request.urlopen(request,timeout=3))
            self.assertEqual(response['status'],'stopping');thread.join(timeout=3);self.assertFalse(thread.is_alive())
        finally:
            if thread.is_alive():server.shutdown();thread.join()
            server.server_close()
    def test_stop_request_with_browser_origin_is_rejected(self):
        import urllib.error
        server=LocalServer(('127.0.0.1',0),self.service)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            request=urllib.request.Request('http://127.0.0.1:'+str(server.server_port)+'/v1/control/stop',b'{"action":"stop"}',{'Origin':'https://example.com'})
            with self.assertRaises(urllib.error.HTTPError)as caught:urllib.request.urlopen(request,timeout=3)
            self.assertEqual(caught.exception.code,403);self.assertTrue(thread.is_alive())
        finally:server.shutdown();thread.join();server.server_close()
    def test_reviewed_custom_ui_phrase_is_reused_before_raw_model_output(self):
        source='术式状态 · 右键拖动';m=self.service.memory
        m.put('CUSTOM_UI.REVIEWED.ILUNETH.HEADER',source,'주문 상태 · 우클릭으로 이동','zh','approved','reviewed source map')
        m.put('CUSTOM_UI.Text.SpellStatusPanel',source,'예술적인 국가','zh')
        result=self.service.lookup(source,'CUSTOM_UI.Text.SpellStatusPanel')
        self.assertEqual(result['text'],'주문 상태 · 우클릭으로 이동')
        self.assertEqual(m.get('CUSTOM_UI.Text.SpellStatusPanel',source)['status'],'approved')
    def test_ambiguous_ui_phrases_do_not_cross_into_dialogue(self):
        m=self.service.memory
        m.put('CUSTOM_UI.ONE','显示','표시','zh','approved','reviewed')
        m.put('STRINGS.UI.TWO','显示','보이기','zh','approved','reviewed')
        self.assertIsNone(m.reusable_approved('CUSTOM_UI.OTHER','显示'))
        self.assertIsNone(m.reusable_approved('STRINGS.CHARACTERS.WILSON.DESCRIBE.X','显示'))
    def test_monitor_starts_learning_check_automatically(self):
        with patch.object(learning,'maybe_start',return_value={'started':False,'reason':'disabled'})as start,patch.object(learning,'LEARNING',self.root),patch.object(learning,'read_json',return_value={}):
            monitor=learning.Monitor()
            try:
                for _ in range(30):
                    if start.called:break
                    time.sleep(.01)
                start.assert_called_once_with(startup=True)
            finally:monitor.close()
    def test_startup_training_bypasses_wait_but_keeps_dataset_cap(self):
        rows=[{'context':str(i),'source':str(i),'target':'번역'}for i in range(100)]
        fake=Mock();fake.rows.return_value=rows
        digest=learning.signature(rows)
        def state(p):
            return {'finished':9999}if Path(p).name=='state.json'else {'dataset':digest,'rounds_for_dataset':1}
        with patch.object(learning,'LEARNING',self.root),patch.object(learning,'Memory',return_value=fake),patch.object(learning,'config',return_value={'enabled':True,'train_on_start':True}),patch.object(learning,'read_json',side_effect=state),patch.object(learning.time,'time',return_value=10000),patch.object(learning.subprocess,'Popen',return_value=Mock(pid=99))as spawn:
            self.assertTrue(learning.maybe_start(startup=True)['started']);spawn.assert_called_once()
        def capped(p):
            return {'finished':9999}if Path(p).name=='state.json'else {'dataset':digest,'rounds_for_dataset':6}
        with patch.object(learning,'LEARNING',self.root),patch.object(learning,'Memory',return_value=fake),patch.object(learning,'config',return_value={'enabled':True,'train_on_start':True}),patch.object(learning,'read_json',side_effect=capped),patch.object(learning.subprocess,'Popen')as spawn:
            self.assertEqual(learning.maybe_start(startup=True)['reason'],'waiting_for_new_approved_data');spawn.assert_not_called()

if __name__=='__main__':unittest.main()
