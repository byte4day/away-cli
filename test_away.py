import unittest, asyncio, io, json
from types import SimpleNamespace
from away import Session

class Tests(unittest.IsolatedAsyncioTestCase):
    def session(self,name):
        s=Session(SimpleNamespace(agent=name,call_after=0,timeout=900,task=''))
        s.agent=SimpleNamespace(stdin=io.BytesIO())
        s.bridge=SimpleNamespace(stdin=io.BytesIO())
        s.ready=True
        return s

    async def test_tool_input_ids_are_visible_and_part_of_the_rule(self):
        s=self.session('claude')
        def request(rid,session,item):
            s.handle(dict(type='control_request',request_id=rid,request=dict(
                subtype='can_use_tool',tool_name='Lookup',
                input={'sessionId':session,'target':{'itemId':item}})))
        request('a','first','one')
        token=next(iter(s.pending))
        self.assertIn('first',s.cards[token])
        s.command('/always '+token)
        request('b','first','two')
        request('c','second','one')
        self.assertEqual(len(s.pending),2)

    async def test_no_reusable_rule_for_unspecified_actions(self):
        for method,params in [
            ('item/fileChange/requestApproval',{'itemId':'file-1'}),
            ('item/commandExecution/requestApproval',{'reason':'run'}),
            ('session/request_permission',dict(toolCall={'title':'run'},
                options=[dict(kind='allow_once',optionId='one')]))]:
            s=self.session('cursor' if method.startswith('session/') else 'codex')
            s.handle(dict(id=1,method=method,params=params))
            token=next(iter(s.pending))
            s.command('/always '+token)
            self.assertIn(token,s.pending)
            self.assertFalse(s.always)

    async def test_codex_rule_ignores_only_transport_ids(self):
        s=self.session('codex')
        def request(n,target):
            s.handle(dict(id=n,method='item/commandExecution/requestApproval',
                params=dict(command='run',itemId=str(n),extra={'itemId':target})))
        request(1,'same')
        s.command('/always '+next(iter(s.pending)))
        request(2,'same')
        self.assertFalse(s.pending)
        request(3,'different')
        self.assertTrue(s.pending)

    async def test_cancelled_acp_prompt_is_not_a_success(self):
        s=self.session('opencode')
        s.command('/prompt test')
        s.handle(dict(id=s.seq,result=dict(stopReason='cancelled')))
        self.assertFalse(s.busy)
        self.assertIn(b'Ended with a problem',s.bridge.stdin.getvalue())

    async def test_malformed_prompt_reply_releases_session(self):
        s=self.session('cursor')
        s.command('/prompt test')
        s.receive_event(dict(id=s.seq,result=None))
        self.assertFalse(s.busy)
        self.assertIsNone(s.push_handle)
        self.assertFalse(s.requests)

    async def test_startup_requires_a_session_id_before_prompting(self):
        for name,method,result in [('codex','thread/start',{'thread':{}}),
                                   ('cursor','session/new',{'sessionId':''})]:
            s=self.session(name)
            s.ready=False
            s.args.task='review'
            s.requests[1]=method
            with self.assertRaisesRegex(RuntimeError,'No prompt sent'):
                s.receive_event(dict(id=1,result=result))
            self.assertFalse(s.ready)
            self.assertFalse(s.agent.stdin.getvalue())

    async def test_codex_turn_error_includes_reason(self):
        s=self.session('codex')
        s.handle(dict(method='turn/completed',params=dict(
            turn=dict(status='failed',error=dict(message='model unavailable')))))
        self.assertIn('model unavailable',s.last_answer)

    async def test_claude(self):
        s=self.session('claude')
        s.handle(dict(type='control_request',request_id='a',request=dict(subtype='can_use_tool',tool_name='Bash',input={'command':'ls'})))
        token=next(iter(s.pending))
        s.command('/approve wrong')
        s.command('/approve '+token)
        s.command('/deny '+token)
        r=json.loads(s.agent.stdin.getvalue())
        self.assertEqual(r['response']['response'],{'behavior':'allow','updatedInput':{'command':'ls'}})

    async def test_codex(self):
        s=self.session('codex')
        s.handle(dict(id=3,method='item/commandExecution/requestApproval',params={'command':'test'}))
        s.command('/deny '+next(iter(s.pending)))
        self.assertEqual(json.loads(s.agent.stdin.getvalue())['result'],{'decision':'decline'})

    async def test_cursor(self):
        s=self.session('cursor')
        s.handle(dict(id=2,method='session/request_permission',params=dict(toolCall={'title':'run'},options=[dict(kind='allow_once',optionId='one')])))
        s.command('/approve '+next(iter(s.pending)))
        self.assertEqual(json.loads(s.agent.stdin.getvalue())['result']['outcome']['optionId'],'one')

    async def test_timeout_call(self):
        s=self.session('codex')
        s.args.call_after=.01
        s.args.timeout=.04
        s.ask(1,'test',{'decision':'accept'},{'decision':'decline'})
        await asyncio.sleep(.08)
        self.assertFalse(s.pending)
        self.assertEqual(json.loads(s.agent.stdin.getvalue())['result']['decision'],'decline')
        self.assertEqual([json.loads(x)['type'] for x in s.bridge.stdin.getvalue().splitlines()],['text','poll','call','cancel','text'])

    async def test_cancel(self):
        s=self.session('codex')
        s.args.call_after=.01
        s.ask(7,'test',{'decision':'accept'},{'decision':'decline'})
        s.command('/approve '+next(iter(s.pending)))
        await asyncio.sleep(.04)
        self.assertNotIn(b'"call"',s.bridge.stdin.getvalue())

    async def test_prompts(self):
        for name in ('codex','cursor','claude'):
            s=self.session(name)
            s.command('/prompt testing')
            s.command('/prompt ignored')
            self.assertIn('testing',str(json.loads(s.agent.stdin.getvalue())))

    async def test_delayed_timer(self):
        import time
        s=self.session('codex')
        s.args.timeout=.01
        s.ask(9,'pwd',{'decision':'accept'},{'decision':'decline'})
        token=next(iter(s.pending))
        time.sleep(.02)  # Simulate a stalled event loop with a queued reply.
        s.command('/approve '+token)
        self.assertEqual(json.loads(s.agent.stdin.getvalue())['result']['decision'],'decline')

    async def test_stop_is_final(self):
        s=self.session('claude')
        s.command('/stop')
        s.command('/prompt ignored')
        self.assertFalse(s.agent.stdin.getvalue())

    async def test_duplicate_request(self):
        s=self.session('codex')
        for _ in range(2):
            s.ask(12,'pwd',{'decision':'accept'},{'decision':'decline'})
        self.assertEqual(len(s.pending),1)

    async def test_other_thread(self):
        s=self.session('codex')
        s.sid='ours'
        s.busy=True
        s.answer='current'
        s.handle(dict(method='turn/completed',params=dict(threadId='other',turn=dict(status='completed'))))
        self.assertTrue(s.busy)

    async def test_error_clears_partial(self):
        s=self.session('cursor')
        s.answer='stale'
        s.requests[7]='session/prompt'
        s.handle(dict(id=7,error=dict(message='failed')))
        self.assertEqual(s.answer,'')

    async def test_cancel_before_reply(self):
        s=self.session('codex')
        s.ask(42,'pwd',{'decision':'accept'},{'decision':'decline'})
        token=next(iter(s.pending))
        s.handle(dict(method='serverRequest/resolved',params=dict(requestId=42)))
        s.command('/approve '+token)
        self.assertFalse(s.agent.stdin.getvalue())
        self.assertFalse(s.deadlines)

    async def test_cursor_foreign_request(self):
        s=self.session('cursor')
        s.sid='our-session'
        s.handle(dict(id=45,method='session/request_permission',params=dict(sessionId='foreign')))
        self.assertIn('error',json.loads(s.agent.stdin.getvalue()))
        self.assertFalse(s.pending)

    async def test_protocol_noise(self):
        from away import events
        reader=asyncio.StreamReader()
        reader.feed_data(b'noise\nnull\n[]\n{"type":"ready"}\n')
        reader.feed_eof()
        stream=events(SimpleNamespace(stdout=reader))
        self.assertEqual(await anext(stream),{'type':'ready'})
        await stream.aclose()

    async def test_cursor_startup_recovers(self):
        s=self.session('cursor')
        s.ready=False
        s.new_cursor_session()
        s.handle(dict(id=1,error=dict(data=dict(message='Failed to initialize session services'))))
        self.assertFalse(s.ready)
        s.retry_handle.cancel()
        s.new_cursor_session()
        s.handle(dict(id=2,result=dict(sessionId='ok')))
        self.assertTrue(s.ready)
        self.assertFalse(s.busy)
        self.assertEqual(s.sid,'ok')
        self.assertNotIn(b'session/prompt',s.agent.stdin.getvalue())

    async def test_cursor_retries_bounded(self):
        s=self.session('cursor')
        s.ready=False
        s.retries=2
        s.new_cursor_session()
        with self.assertRaisesRegex(RuntimeError,'3 attempts'):
            s.handle(dict(id=1,error=dict(data=dict(message='Failed to initialize session services'))))
        self.assertFalse(s.ready)
        self.assertIsNone(s.retry_handle)

    async def test_malformed_messages_are_not_fatal(self):
        s=self.session('codex')
        s.busy=True
        s.receive_event(dict(id=5,method='item/permissions/requestApproval',params={}))
        self.assertEqual(json.loads(s.agent.stdin.getvalue())['error']['code'],-32602)
        self.assertFalse(s.pending)
        s.receive_event(dict(method='item/completed',params={'item':{}}))
        s.receive_event(dict(method='turn/completed',params={}))
        self.assertFalse(s.busy)
        c=self.session('claude')
        c.receive_event(dict(type='control_request',request_id='x',request={}))
        self.assertEqual(json.loads(c.agent.stdin.getvalue())['response']['subtype'],'error')
        self.assertIn(b'malformed',c.bridge.stdin.getvalue())

    async def test_bare_answer_explains(self):
        s=self.session('codex')
        s.command('/approve')
        self.assertIn(b'Nothing is waiting',s.bridge.stdin.getvalue())
        s.handle(dict(id=3,method='item/commandExecution/requestApproval',params={'command':'test'}))
        token=next(iter(s.pending))
        self.assertTrue(token.isalpha() and len(token)==12)
        s.command('/deny')
        self.assertIn(token,s.pending)
        self.assertIn(b'Not sure which request',s.bridge.stdin.getvalue())

    async def test_readable_card_hides_nothing(self):
        s=self.session('claude')
        s.handle(dict(type='control_request',request_id='c',request=dict(subtype='can_use_tool',tool_name='Bash',
            input={'command':'ls\u202e','description':'List','extra':'surprise'})))
        card=next(iter(s.cards.values()))
        self.assertIn('*Run a command · Bash*',card)
        self.assertIn('`ls\\u202e`',card)
        self.assertIn('surprise',card)
        self.assertNotIn('\u202e',card)

    async def test_always_rule(self):
        s=self.session('claude')
        req=lambda rid,cmd:dict(type='control_request',request_id=rid,request=dict(subtype='can_use_tool',tool_name='Bash',input={'command':cmd}))
        s.handle(req('a','npm test'))
        token=next(iter(s.pending))
        self.assertIn(b'Always allow this',s.bridge.stdin.getvalue())
        s.command('/always '+token)
        s.handle(req('b','npm test'))
        self.assertFalse(s.pending)
        self.assertIn(b'Auto-approved by always-rule',s.bridge.stdin.getvalue())
        s.handle(req('c','npm test -- --update'))
        self.assertEqual(len(s.pending),1)
        s.command('/forget')
        s.command('/deny '+next(iter(s.pending)))
        s.handle(req('d','npm test'))
        self.assertEqual(len(s.pending),1)
        for t in list(s.pending): s.retire(t)

    async def test_no_always_for_permission_grants(self):
        s=self.session('codex')
        s.handle(dict(id=4,method='item/permissions/requestApproval',params={'permissions':{'network':True}}))
        token=next(iter(s.pending))
        self.assertNotIn(b'Always allow this',s.bridge.stdin.getvalue())
        s.command('/always '+token)
        self.assertIn(token,s.pending)
        s.retire(token)

    async def test_menu_stop_is_guarded(self):
        s=self.session('codex')
        s.busy=True
        s.command('/stop?')
        self.assertFalse(s.end.is_set())
        s.busy=False
        s.command('/stop?')
        self.assertTrue(s.end.is_set())

    async def test_live_progress_claude(self):
        s=self.session('claude')
        s.command('/prompt fix the tests')
        s.handle(dict(type='assistant',message=dict(content=[
            dict(type='tool_use',id='t1',name='Bash',input={'command':'npm test'}),
            dict(type='tool_use',id='t2',name='Edit',input={'file_path':'src/app.py','old_string':'a','new_string':'b'})])))
        s.handle(dict(type='user',message=dict(content=[
            dict(type='tool_result',tool_use_id='t1',is_error=True),
            dict(type='tool_result',tool_use_id='t2')])))
        s.handle(dict(type='result',subtype='success',result='All green.'))
        jobs=[json.loads(x) for x in s.bridge.stdin.getvalue().splitlines()]
        progress=[j for j in jobs if j['type']=='progress']
        self.assertIn('Working',progress[0]['text'])
        final=progress[-1]
        self.assertTrue(final['final'])
        self.assertIn('*Done* in',final['text'])
        self.assertIn('2 steps · 1 failed',final['text'])
        self.assertIn('✗ Run `npm test`',final['text'])
        self.assertIn('✓ Edit src/app.py',final['text'])
        self.assertIn('_Files changed:_ src/app.py',final['text'])
        self.assertEqual(jobs[-1]['text'].split('] ',1)[1],'All green.')
        self.assertIsNone(s.push_handle)

    async def test_live_progress_codex_and_approval(self):
        s=self.session('codex')
        s.sid='th'
        s.command('/prompt run it')
        item={'type':'commandExecution','id':'c1','command':'make'}
        s.handle(dict(method='item/started',params={'item':item}))
        s.handle(dict(id=9,method='item/commandExecution/requestApproval',params={'command':'make'}))
        s.command('/approve '+next(iter(s.pending)))
        s.handle(dict(method='item/completed',params={'item':{**item,'exitCode':2}}))
        s.handle(dict(method='turn/completed',params={'turn':{'status':'failed'}}))
        final=[json.loads(x) for x in s.bridge.stdin.getvalue().splitlines() if b'"progress"' in x][-1]['text']
        self.assertIn('Ended with a problem',final)
        self.assertIn('✓ Approved: Run a command',final)
        self.assertIn('✗ Run `make`',final)

    async def test_recorded_alert(self):
        import shutil, tempfile, base64
        from pathlib import Path
        from unittest import mock
        import away
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
            self.skipTest('ffmpeg unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            clip=Path(tmp)/'alert.m4a'
            proc=await asyncio.create_subprocess_exec('ffmpeg','-loglevel','error','-f','lavfi','-i','sine=frequency=440:duration=4',str(clip))
            self.assertEqual(await proc.wait(),0)
            with mock.patch.object(away,'STATE',Path(tmp)):
                self.assertEqual(away.recorded_alert(),clip)
            self.assertAlmostEqual(await away.clip_seconds(clip),4,delta=0.2)
            self.assertEqual(base64.b64decode(await away.encode_recording(clip))[:4],b'OggS')
            with self.assertRaisesRegex(RuntimeError,'not found'):
                away.recorded_alert(Path(tmp)/'missing.mp3')
            with mock.patch.object(away,'STATE',Path(tmp)/'empty'):
                self.assertIsNone(away.recorded_alert())
