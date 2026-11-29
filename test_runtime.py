import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
import urllib.error
import agent_runtime
from app import create_app
from engine import analyze, bootstrap
from mock_llm import MockLLM, qa_payload, note_payload

ANSWER = "建议选择满足显示器分辨率刷新率的直连线缆，继续使用已有键盘和充电器。这里价格为示例信息，购买前请核对电脑接口、显示器输入与真实商品规格。"


def tool(name, args, tid):
    if name=='finish_decision': args={"selection_reason":"根据已购记录和已查验接口比较方案，并说明实际核验步骤。","follow_up_questions":[],**args}
    return {"id":tid,"type":"function","function":{"name":name,"arguments":json.dumps(args)}}


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.app=create_app().test_client()
        self.state=bootstrap()["state"]

    def rejected_choice(self, state, primary_id, inspected, action='buy'):
        responses = iter([
            {'tool_calls':[tool('read_shopping_context',{},'read')]},
            {'tool_calls':[tool('record_decision_step',note_payload('plan'),'plan')]},
            {'tool_calls':[tool('search_products',{'query':'连接'},'search'),tool('inspect_products',{'product_ids':inspected},'inspect')]},
            {'tool_calls':[tool('record_decision_step',note_payload('context',[primary_id]),'context')]},
            {'tool_calls':[tool('evaluate_choices',{},'evaluate')]},
            {'tool_calls':[tool('record_decision_step',note_payload('comparison',[primary_id]),'compare')]},
            {'tool_calls':[tool('record_decision_step',note_payload('self_review',[primary_id]),'review')]},
            {'tool_calls':[tool('finish_decision',{'action':action,'product_ids':[primary_id],'answer':ANSWER,'evidence_ids':[primary_id]},'submitted-choice')]},
            {'tool_calls':[tool('finish_decision',{'action':'wait','product_ids':[],'answer':ANSWER,'evidence_ids':[]},'safe-wait')]},
            {'tool_calls':[tool('submit_quality_review',qa_payload(),'qa')]},
        ])
        errors = []
        def chat(_client, messages, _tools):
            errors.extend(json.loads(row['content'])['error'] for row in messages
                          if row.get('tool_call_id')=='submitted-choice' and 'error' in json.loads(row['content']))
            return next(responses)
        with patch.object(agent_runtime.ModelClient,'chat',chat):
            result=agent_runtime.run_agent(state,{'base_url':'https://example.com/v1','model':'test','api_key':'unit-only'})
        self.assertTrue(errors, 'the proposed choice must fail before the model recovers with wait')
        self.assertEqual(result['recommendation']['action'],'wait')
        self.assertIsNone(result['plan'])
        self.assertIsNone(result['recommendation']['plan'])
        return errors[0]

    def test_api_modes_and_bad_input(self):
        self.assertTrue(self.app.get("/api/health").json["ok"])
        for path in ("/","/pricing.html"):
            with self.app.get(path) as response:self.assertEqual(response.status_code,200)
        self.assertEqual(self.app.post("/api/analyze",data="bad",content_type="application/json").status_code,400)
        with patch("app.run_agent",side_effect=AssertionError("demo called model")):
            self.assertEqual(self.app.post("/api/analyze",json={"state":self.state,"mode":"demo"}).json["mode"],"demo")
        self.assertEqual(self.app.post("/api/analyze",json={"state":self.state,"mode":"model"}).status_code,400)

    def test_native_loop_and_final_checks(self):
        responses=[
            {"tool_calls":[tool("read_shopping_context",{},"a")]},
            {"tool_calls":[tool("record_decision_step",note_payload('plan'),"plan")]},
            {"tool_calls":[tool("search_products",{"query":"连接"},"b"),tool("inspect_products",{"product_ids":["air14","screen27","cable60"]},"c")]},
            {"tool_calls":[tool("record_decision_step",note_payload('context',['cable60']),"context")]},
            {"tool_calls":[tool("evaluate_choices",{},"d")]},
            {"tool_calls":[tool("record_decision_step",note_payload('comparison',['cable60']),"comparison")]},
            {"tool_calls":[tool("record_decision_step",note_payload('self_review',['cable60']),"self-review")]},
            {"tool_calls":[tool("finish_decision",{"action":"buy","product_ids":["cable60"],"answer":ANSWER,"evidence_ids":["cable60"]},"e")]},
            {"tool_calls":[tool("submit_quality_review",qa_payload(),"qa")]},
        ]
        with patch.object(agent_runtime.ModelClient,"chat",side_effect=responses):
            r=agent_runtime.run_agent(self.state,{"base_url":"https://example.com/v1","model":"test","api_key":"unit-only"})
        self.assertEqual(r["mode"],"model")
        self.assertEqual(r["recommendation"]["product_ids"],["cable60"])
        self.assertEqual(r["advisor"]["answer"],ANSWER)
        self.assertEqual(r["quality"]["status"],"passed")
        self.assertEqual([note['stage'] for note in r['decision_steps']],['plan','context','comparison','self_review'])

    def test_invalid_or_uninspected_choice_cannot_finish(self):
        initial=[
            {"tool_calls":[tool("read_shopping_context",{},"a"),tool("search_products",{"query":""},"b"),tool("evaluate_choices",{},"c")]},
            {"tool_calls":[tool("finish_decision",{"action":"buy","product_ids":["dockpro"],"answer":ANSWER,"evidence_ids":["dockpro"]},"d")]},
        ]
        with patch.object(agent_runtime.ModelClient,"chat",side_effect=initial+[{"content":"I recommend the dock"}]):
            with self.assertRaises(agent_runtime.ModelError):agent_runtime.run_agent(self.state,{"base_url":"https://example.com/v1","model":"test","api_key":"unit-only"})

    def test_plain_reply_cannot_impersonate_a_finished_agent(self):
        with patch.object(agent_runtime.ModelClient,"chat",return_value={"content":"买线缆"}):
            with self.assertRaises(agent_runtime.ModelError):agent_runtime.run_agent(self.state,{"base_url":"https://example.com/v1","model":"test","api_key":"unit-only"})

    def test_credentials_do_not_cross_origins(self):
        with patch.dict("os.environ",{"BUYRIGHT_LLM_BASE_URL":"https://provider-a.example/v1","BUYRIGHT_LLM_MODEL":"test","BUYRIGHT_LLM_API_KEY":"private-key"}):
            with self.assertRaises(ValueError):agent_runtime.model_config({"base_url":"https://provider-b.example/v1"})

    def test_transport_probe_on_local_http(self):
        captured=[]
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                captured.append(data)
                reply={"choices":[{"message":{"role":"assistant","tool_calls":[tool("connection_probe",{"value":"buyright"},"probe")]}}]}
                raw=json.dumps(reply).encode()
                self.send_response(200);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
            def log_message(self,*args):pass
        server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            result=agent_runtime.test_connection({"base_url":"http://127.0.0.1:"+str(server.server_port),"model":"probe","api_key":"unit-only"})
            self.assertTrue(result["ok"]);self.assertEqual(captured[0]["tools"][0]["function"]["name"],"connection_probe")
            self.assertNotIn("api_key",result)
        finally:server.shutdown();server.server_close();thread.join()

    def test_real_http_rejection_repair_and_independent_second_review(self):
        events=[]
        with MockLLM() as provider:
            r=agent_runtime.run_agent(self.state,provider.config(),event_callback=events.append)
            requests=provider.captured
        self.assertEqual(r["quality"]["status"],"passed")
        self.assertEqual([row["verdict"] for row in r["quality"]["rounds"]],["rejected","passed"])
        self.assertEqual(r["quality"]["revisions"],1)
        self.assertIn("修订答复",r["advisor"]["answer"])
        self.assertIn("revision",[row["stage"] for row in events])
        self.assertEqual(r["model_info"]["calls"],len(requests))
        self.assertEqual(r["model_info"]["agents"]["reviewer"]["calls"],2)
        qa=[row["payload"] for row in requests if row["payload"]["tools"][0]["function"]["name"]=="submit_quality_review"]
        self.assertEqual([len(row["messages"]) for row in qa],[2,2])
        self.assertNotEqual(qa[0]["messages"][0]["content"],requests[0]["payload"]["messages"][0]["content"])
        context=json.loads(qa[0]["messages"][1]["content"])
        self.assertEqual(context["original_state"]["request"],self.state["request"])
        self.assertTrue(context["product_evidence"])
        self.assertNotIn("fixture-private-key",json.dumps(r,ensure_ascii=False))
        self.assertTrue(all(row["path"]=="/chat/completions" for row in requests))
        self.assertTrue(all(row["authorization"]=="Bearer fixture-private-key" for row in requests))

    def test_final_rejection_and_false_pass_block_purchasing(self):
        for mode in ("qa_reject","qa_false_pass"):
            with self.subTest(mode=mode),MockLLM() as provider:
                r=agent_runtime.run_agent(self.state,provider.config(mode))
            self.assertEqual(r["quality"]["status"],"rejected")
            self.assertEqual(len(r["quality"]["rounds"]),2)
            self.assertEqual(r["status"],"review_failed")
            self.assertEqual(r["recommendation"]["action"],"wait")
            self.assertEqual(r["recommendation"]["product_ids"],[])
            self.assertEqual(r["ranked"],[])
            self.assertEqual(r['owned_options'],[])
            self.assertIsNone(r['plan'])
            self.assertIsNone(r['recommendation']['plan'])

    def test_qa_error_malformed_and_plain_text_are_never_approved(self):
        for mode in ("qa_http_error","qa_malformed","qa_plain"):
            with self.subTest(mode=mode),MockLLM() as provider:
                r=agent_runtime.run_agent(self.state,provider.config(mode))
            self.assertEqual(r["quality"]["status"],"error")
            self.assertEqual(r["status"],"review_failed")
            self.assertTrue(r["advisor"]["answer"])
            self.assertEqual(r["recommendation"]["product_ids"],[])
            self.assertIsNone(r['plan'])
            self.assertIsNone(r['recommendation']['plan'])
            self.assertNotIn("private provider body",json.dumps(r))
            self.assertNotIn("fixture-private-key",json.dumps(r))

    def test_separate_review_model_gets_only_its_own_credentials(self):
        with MockLLM() as advisor,MockLLM() as reviewer:
            r=agent_runtime.run_agent(self.state,advisor.config("key_echo","advisor-only-key"),
                                      reviewer.config("qa_pass","reviewer-only-key"))
            self.assertTrue(all(row["authorization"]=="Bearer advisor-only-key" for row in advisor.captured))
            self.assertTrue(all(row["authorization"]=="Bearer reviewer-only-key" for row in reviewer.captured))
            self.assertNotIn("advisor-only-key",json.dumps([row["payload"] for row in reviewer.captured]))
            self.assertNotIn("reviewer-only-key",json.dumps([row["payload"] for row in advisor.captured]))
        self.assertEqual(r["quality"]["reviewer_model"],"qa_pass")
        self.assertEqual(r["quality"]["status"],"passed")

    def test_model_answer_and_trace_redact_configured_keys(self):
        with MockLLM() as provider:
            # A hostile response echoes the key. Cover answer, draft history and tool argument traces.
            r=agent_runtime.run_agent(self.state,provider.config("key_echo"))
        serialized=json.dumps(r,ensure_ascii=False)
        self.assertNotIn("fixture-private-key",serialized)
        self.assertIn("密钥已隐藏",serialized)

    def test_model_can_choose_other_eligible_product(self):
        with MockLLM() as provider:
            result=agent_runtime.run_agent(self.state,provider.config('advisor_autonomous'))
            review=next(json.loads(row['payload']['messages'][1]['content']) for row in provider.captured if row['payload']['tools'][0]['function']['name']=='submit_quality_review')
            evaluation=next(json.loads(message['content']) for row in provider.captured for message in row['payload']['messages'] if message.get('tool_call_id')=='check')
        self.assertEqual(result['recommendation']['product_ids'],['hub60'])
        self.assertEqual(result['quality']['status'],'passed')
        self.assertEqual(result['ranked'][0]['id'],'hub60')
        expected=next(row['plan'] for row in analyze(self.state)['ranked'] if row['id']=='hub60')
        self.assertEqual(result['plan'],expected)
        self.assertEqual(result['recommendation']['plan'],expected)
        self.assertEqual(review['constraint_check']['plan'],expected)
        self.assertEqual(review['constraint_check']['recommendation']['product_ids'],['hub60'])
        self.assertEqual(review['candidate_answer']['plan'],expected)
        self.assertIn('owned_options',review['constraint_check'])
        self.assertEqual(evaluation['plan']['primary_id'],'cable60')
        self.assertNotEqual(evaluation['plan'],result['plan'])
        inspected={pid for row in result['trace'] if row['tool']=='inspect_products' and row['status']=='done' for pid in row['detail']['arguments']['product_ids']}
        self.assertTrue({item['id'] for item in expected['components']} <= inspected)
        self.assertEqual(result['advisor']['evidence_ids'],['hub60'])

    def test_model_can_pause_despite_available_candidates(self):
        with MockLLM() as provider:
            result=agent_runtime.run_agent(self.state,provider.config('advisor_wait'))
        self.assertEqual(result['recommendation']['action'],'wait')
        self.assertTrue(result['ranked'])
        self.assertEqual(result['advisor']['follow_up_questions'][0]['question'],'你是否近期还需要连接网线和其他外设？')
        self.assertEqual(result['status'],'clarify')
        self.assertIsNone(result['plan'])
        self.assertIsNone(result['recommendation']['plan'])

    def test_model_requirement_interpretation_changes_actual_checks(self):
        state=dict(self.state,request='希望工作台一根线连接全部外设。',answers={})
        with MockLLM() as provider:
            result=agent_runtime.run_agent(state,provider.config('advisor_intent'))
        self.assertEqual(result['intent']['use_case'],'desk_setup')
        self.assertEqual(result['intent']['model_basis'],state['request'])
        self.assertEqual(result['recommendation']['product_ids'],['hub60'])
        self.assertEqual(result['plan']['total_cost'],476)
        self.assertEqual(set(result['plan']['purchase_ids']),{'hub60','hdmi60','charger100','pd100'})

    def test_plan_dependencies_require_inspection_before_submission(self):
        error=self.rejected_choice(self.state,'hub60',['air14','screen27','hub60'])
        self.assertIn('尚未查验：hdmi60',error)

    def test_model_cannot_bypass_monitor_input_mismatch(self):
        state=dict(self.state,custom_products=[dict(id='dp_only',name='仅 DP 显示器',kind='monitor',price=0,
            features={'resolution':'4K','refresh_hz':60,'hdmi':False,'displayport':True,'usb_c_video':False},
            specs=[],source_url='https://example.com/monitor')],
            owned=[dict(row,id='dp_only') if row['id']=='screen27' else row for row in self.state['owned']])
        exclusion=next(row for row in analyze(state)['excluded'] if row['id']=='cable60')
        self.assertIn('显示器',str(exclusion['reasons']))
        error=self.rejected_choice(state,'cable60',['air14','dp_only','cable60'])
        self.assertIn('完整连接、供电与整套预算检查',error)

    def test_model_cannot_treat_pd_input_as_output(self):
        state=dict(self.state,request='希望工作台一根线连接全部外设，同时给电脑供电。',answers={'use_case':'desk_setup'},
            custom_products=[dict(id='input100',name='只确认输入功率的扩展坞',kind='hub',price=100,
                features={'video':True,'resolution':'4K','refresh_hz':60,'input':'usb_c','output':'hdmi',
                    'usb_a':2,'ethernet':True,'pd_w':100,'pd_input_w':100,'pd_source_min_w':100,
                    'video_cable_included':True,'pd_cable_included':True},specs=[],source_url='https://example.com/hub')])
        exclusion=next(row for row in analyze(state)['excluded'] if row['id']=='input100')
        self.assertIn('PD 输出',str(exclusion['reasons']))
        error=self.rejected_choice(state,'input100',['air14','screen27','input100'])
        self.assertIn('完整连接、供电与整套预算检查',error)

    def test_buy_can_complete_a_plan_with_an_owned_primary(self):
        state=dict(self.state,request='希望工作台一根线连接全部外设，同时给电脑供电。',answers={'use_case':'desk_setup'},
            owned=self.state['owned']+[{'id':'hub60','status':'owned'}])
        with MockLLM() as provider:
            result=agent_runtime.run_agent(state,provider.config('qa_pass'))
        self.assertEqual(result['recommendation']['action'],'buy')
        self.assertEqual(result['recommendation']['product_ids'],['hub60'])
        self.assertEqual(set(result['plan']['purchase_ids']),{'hdmi60','charger100','pd100'})
        self.assertEqual(result['plan']['total_cost'],257)
        self.assertEqual(result['recommendation']['plan'],result['plan'])

    def test_use_owned_requires_all_dependencies_owned(self):
        for status in ('buy','ordered'):
            with self.subTest(dependency_status=status):
                owned=self.state['owned']+[{'id':'hub60','status':'owned'}]
                if status=='ordered': owned.append({'id':'hdmi60','status':'ordered'})
                state=dict(self.state,owned=owned)
                error=self.rejected_choice(state,'hub60',['air14','screen27','hub60','hdmi60'],action='use_owned')
                self.assertIn('没有待购买或待收货组件',error)

    def test_complete_owned_plan_and_waiting_plan_have_distinct_actions(self):
        for status,action in (('owned','use_owned'),('ordered','wait')):
            with self.subTest(dependency_status=status):
                state=dict(self.state,owned=self.state['owned']+[{'id':'hub60','status':'owned'},{'id':'hdmi60','status':status}])
                with MockLLM() as provider:
                    result=agent_runtime.run_agent(state,provider.config('qa_pass'))
                self.assertEqual(result['recommendation']['action'],action)
                self.assertEqual(result['status'],'no_purchase')
                if action=='use_owned':
                    self.assertEqual(result['plan']['purchase_ids'],[])
                    self.assertEqual(result['plan']['ordered_ids'],[])
                    self.assertEqual(result['plan']['total_cost'],0)
                    self.assertEqual(result['recommendation']['plan'],result['plan'])
                else:
                    self.assertIsNotNone(analyze(state)['plan'])
                    self.assertIsNone(result['plan'])
                    self.assertIsNone(result['recommendation']['plan'])

    def test_buy_preserves_ordered_dependency_without_claiming_ready_to_use(self):
        state=dict(self.state,request='希望工作台一根线连接全部外设，同时给电脑供电。',answers={'use_case':'desk_setup'},
            owned=self.state['owned']+[{'id':'hdmi60','status':'ordered'}])
        with MockLLM() as provider:
            result=agent_runtime.run_agent(state,provider.config('qa_pass'))
        self.assertEqual(result['recommendation']['action'],'buy')
        self.assertEqual(result['plan']['ordered_ids'],['hdmi60'])
        self.assertNotIn('hdmi60',result['plan']['purchase_ids'])
        self.assertIn('等待到齐后再核验使用',result['advisor']['answer'])

    def test_explicit_user_confirmation_resolves_unknown_interface(self):
        state=next(scene['state'] for scene in bootstrap()['scenarios'] if scene['id']=='clarify')
        state=dict(state,request=state['request']+'\n补充信息：电脑 USB-C 已确认支持视频输出。')
        with MockLLM() as provider:
            result=agent_runtime.run_agent(state,provider.config('advisor_confirm_video'))
        self.assertEqual(result['recommendation']['action'],'buy')
        self.assertEqual(result['intent']['user_confirmations'][0]['value'],'yes')
        self.assertNotIn('laptop_video',state['answers'])

    def test_explicit_hdmi_confirmation_resolves_unknown_hdmi_after_usb_c_no(self):
        state=next(scene['state'] for scene in bootstrap()['scenarios'] if scene['id']=='clarify')
        state['custom_products']=[dict(id='laptop_hdmi_unknown',name='待核对笔记本',kind='laptop',price=0,
            features={'usb_c_video':False,'hdmi':None},specs=[],source_url='https://example.com/laptop')]
        state['owned'][0]['id']='laptop_hdmi_unknown'
        state['request']+='\n补充信息：电脑 HDMI 视频输出接口已确认可用。'
        with MockLLM() as provider:
            result=agent_runtime.run_agent(state,provider.config('advisor_confirm_hdmi'))
        self.assertEqual(result['recommendation']['action'],'buy')
        self.assertEqual(result['recommendation']['product_ids'],['hdmi60'])
        self.assertEqual(result['intent']['user_confirmations'][0]['field'],'laptop_hdmi')
        self.assertEqual(result['intent']['user_confirmations'][0]['value'],'yes')

    def test_conditional_or_question_cannot_confirm_hdmi(self):
        state=next(scene['state'] for scene in bootstrap()['scenarios'] if scene['id']=='clarify')
        state['custom_products']=[dict(id='laptop_hdmi_unknown',name='待核对笔记本',kind='laptop',price=0,
            features={'usb_c_video':False,'hdmi':None},specs=[],source_url='https://example.com/laptop')]
        state['owned'][0]['id']='laptop_hdmi_unknown'
        state['request']+='\n如果电脑有 HDMI 接口，能否用 HDMI 线连接？'
        responses=[
            {'tool_calls':[tool('read_shopping_context',{},'r')]},
            {'tool_calls':[tool('record_decision_step',note_payload('plan'),'p')]},
            {'tool_calls':[tool('apply_user_confirmation',{'field':'laptop_hdmi','value':'yes','basis':'如果电脑有 HDMI 接口，能否用 HDMI 线连接？'},'c')]},
            {'content':'电脑可能有接口'}
        ]
        with patch.object(agent_runtime.ModelClient,'chat',side_effect=responses):
            with self.assertRaises(agent_runtime.ModelError):
                agent_runtime.run_agent(state,{'base_url':'https://example.com/v1','model':'test','api_key':'unit-only'})

    def test_uncertain_words_cannot_become_hardware_confirmation(self):
        state=dict(self.state,request=self.state['request']+'\n我不确定是否支持视频输出。')
        responses=[
            {'tool_calls':[tool('read_shopping_context',{},'r')]},
            {'tool_calls':[tool('record_decision_step',note_payload('plan'),'p')]},
            {'tool_calls':[tool('apply_user_confirmation',{'field':'laptop_video','value':'yes','basis':'我不确定是否支持视频输出'},'c')]},
            {'content':'supports video'},
        ]
        with patch.object(agent_runtime.ModelClient,'chat',side_effect=responses):
            with self.assertRaises(agent_runtime.ModelError):agent_runtime.run_agent(state,{'base_url':'https://example.com/v1','model':'test','api_key':'unit-only'})

    def test_usb_c_charging_does_not_confirm_video_output(self):
        state=dict(self.state,request=self.state['request']+'\n补充信息：电脑 USB-C 支持充电。')
        responses=[
            {'tool_calls':[tool('read_shopping_context',{},'r')]},
            {'tool_calls':[tool('record_decision_step',note_payload('plan'),'p')]},
            {'tool_calls':[tool('apply_user_confirmation',{'field':'laptop_video','value':'yes','basis':'补充信息：电脑 USB-C 支持充电。'},'c')]},
            {'content':'电脑支持 USB-C 视频输出'}
        ]
        with patch.object(agent_runtime.ModelClient,'chat',side_effect=responses):
            with self.assertRaises(agent_runtime.ModelError):
                agent_runtime.run_agent(state,{'base_url':'https://example.com/v1','model':'test','api_key':'unit-only'})

    def test_complete_self_review_cannot_bypass_budget(self):
        state=dict(self.state,budget=300,request='希望工作台一根线连接全部外设，同时给电脑供电。',answers={'use_case':'desk_setup'})
        exclusion=next(row for row in analyze(state)['excluded'] if row['id']=='hub60')
        self.assertIn('476',str(exclusion['reasons']))
        error=self.rejected_choice(state,'hub60',['air14','screen27','hub60','hdmi60','charger100','pd100'])
        self.assertIn('完整连接、供电与整套预算检查',error)

    def test_reviewer_receives_opinions_and_revisions_are_visible(self):
        with MockLLM() as provider:
            result=agent_runtime.run_agent(self.state,provider.config())
            requests=provider.captured
        contexts=[json.loads(row['payload']['messages'][1]['content']) for row in requests if row['payload']['tools'][0]['function']['name']=='submit_quality_review']
        self.assertIn('decision_steps',contexts[0]['candidate_answer'])
        self.assertEqual(result['decision_steps'][-2]['stage'],'revision')
        self.assertEqual(result['decision_steps'][-1]['stage'],'self_review')
        self.assertEqual(result['decision_steps'][-1]['attempt'],2)


if __name__=="__main__":unittest.main()
