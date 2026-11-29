"""Local HTTP test fixture. Never a production model or a DeepSeek quality claim."""
import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DIMENSION_IDS = ("relevance", "constraints", "grounding", "actionability")


def tool_call(name, arguments, ident="fixture"):
    return {"id": ident, "type": "function", "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)}}


def note_payload(stage,ids=()):
    opinions={"plan":"先核对已购和接口，再比较适合当前需求的连接方案。","context":"键盘和充电器可以继续保留，待确认商品不直接当成已拥有。","comparison":"比较直连与扩展功能的取舍，优先满足当前明确需求。","self_review":"核对选择的预算、已购状态和接口证据，保留示例价格与实际核验边界。","revision":"补充质检指出的核实步骤，明确下单前的接口和真实价格检查。"}
    return {"stage":stage,"opinion":opinions[stage],"reasons":["依据当前需求、记录和已查验资料形成公开意见。"],"evidence_ids":list(ids),"unknowns":["示例价格不是实时价格。"],"next_step":"继续核查资料，并将最终建议交独立质检。"}


def qa_payload(passed=True):
    return {"verdict": "passed" if passed else "rejected",
            "summary": "回答解释了已有物品和候选的取舍，说明示例信息与核实步骤。" if passed else "第一稿缺少可执行的核实步骤，需要补充下单前的具体检查。",
            "dimensions": [{"id": ident, "score": 4 if passed or ident != "actionability" else 2,
                            "reason": "回答对照当前需求和已购记录，给出具体解释与核实步骤。" if passed else "需要明确说明如何核对电脑接口与商品规格。"} for ident in DIMENSION_IDS],
            "issues": [] if passed else [{"severity": "blocker", "message": "缺少具体核实步骤。", "suggestion": "补充电脑接口、显示器输入和实际价格的检查步骤。"}]}


class MockLLM:
    def __init__(self, port=0):
        self.captured = []
        self.review_count = 0
        fixture = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fixture.captured.append({"path": self.path, "authorization": self.headers.get("Authorization"), "payload": payload})
                names = [entry["function"]["name"] for entry in payload["tools"]]
                model = payload["model"]
                if "submit_quality_review" in names:
                    fixture.review_count += 1
                    if model == "qa_http_error":
                        return self.reply(503, {"error": "private provider body: " + self.headers.get("Authorization", "")})
                    context = json.loads(payload["messages"][1]["content"])
                    revised = "修订答复" in context["candidate_answer"]["answer"]
                    passed = model != "qa_reject" and (model != "reject_once" or revised)
                    review = qa_payload(passed)
                    if model == "qa_malformed":
                        review["dimensions"][0]["score"] = True
                    if model == "qa_false_pass":
                        review = qa_payload(False); review["verdict"] = "passed"
                    if model == "qa_plain":
                        return self.completion({"role": "assistant", "content": "这份回答不错，我认可。"})
                    call = tool_call("submit_quality_review", review, "review-"+str(fixture.review_count))
                    return self.completion({"role": "assistant", "tool_calls": [call]})
                if "connection_probe" in names:
                    return self.completion({"role": "assistant", "tool_calls": [tool_call("connection_probe", {"value": "buyright"})]})
                if model == "advisor_plain":
                    return self.completion({"role": "assistant", "content": "直接买扩展坞吧。"})
                history = [call['function'] for message in payload['messages'] for call in message.get('tool_calls', [])]
                calls = [call["name"] for call in history]
                notes = [json.loads(call['arguments']) for call in history if call['name']=='record_decision_step']
                stages=[note['stage'] for note in notes]
                revised = any(message["role"] == "user" and "review_feedback" in message.get("content", "") for message in payload["messages"])
                if "read_shopping_context" not in calls:
                    answer_calls = [tool_call("read_shopping_context", {}, "context")]
                elif "plan" not in stages:
                    answer_calls = [tool_call('record_decision_step',note_payload('plan'),'plan')]
                elif "search_products" not in calls:
                    answer_calls = [tool_call("search_products", {"query": "4K 60Hz 连接"}, "search"),
                                    tool_call("inspect_products", {"product_ids": ["air14", "screen27", "keyboard", "charger", "cable60", "hdmi60", "hub60", "dockpro"]}, "inspect")]
                elif "context" not in stages:
                    answer_calls=[tool_call('record_decision_step',note_payload('context',['air14','keyboard','charger']),'insights')]
                elif model=='advisor_intent' and 'set_shopping_requirements' not in calls:
                    request=json.loads(payload['messages'][1]['content'])['request']
                    answer_calls=[tool_call('set_shopping_requirements',{'use_case':'desk_setup','needs':{},'basis':request},'requirements')]
                elif model=='advisor_confirm_video' and 'apply_user_confirmation' not in calls:
                    answer_calls=[tool_call('apply_user_confirmation',{'field':'laptop_video','value':'yes','basis':'电脑 USB-C 已确认支持视频输出'},'confirmed-video')]
                elif model=='advisor_confirm_hdmi' and 'apply_user_confirmation' not in calls:
                    answer_calls=[tool_call('apply_user_confirmation',{'field':'laptop_hdmi','value':'yes','basis':'电脑 HDMI 视频输出接口已确认可用'},'confirmed-hdmi')]
                elif "evaluate_choices" not in calls:
                    answer_calls = [tool_call("evaluate_choices", {}, "check")]
                else:
                    report = next(json.loads(message["content"]) for message in reversed(payload["messages"])
                                  if message["role"] == "tool" and "\"ranked\"" in message.get("content", ""))
                    action = report["recommendation"]["action"]
                    ids = report["recommendation"]["product_ids"][:1]
                    if model=='advisor_autonomous' and any(row['id']=='hub60' for row in report['ranked']):
                        action='buy';ids=['hub60']
                    if model=='advisor_wait': action='wait';ids=[]
                    selected = next((row for row in report['ranked'] + report.get('owned_options', []) if ids and row['id']==ids[0]), None)
                    plan = selected.get('plan') if selected else report.get('plan')
                    inspected = {pid for call in history if call['name']=='inspect_products' for pid in json.loads(call['arguments'])['product_ids']}
                    missing = [item['id'] for item in (plan or {}).get('components', []) if item['id'] not in inspected]
                    if missing:
                        answer_calls=[tool_call('inspect_products',{'product_ids':list(dict.fromkeys(missing))[:12]},'inspect-dependencies')]
                        return self.completion({'role':'assistant','tool_calls':answer_calls})
                    changes = {'search_products','inspect_products','evaluate_choices','set_shopping_requirements','apply_user_confirmation'}
                    latest_change = max((index for index,call in enumerate(history) if call['name'] in changes or (call['name']=='record_decision_step' and json.loads(call['arguments'])['stage'] in ('plan','context'))),default=-1)
                    latest_comparison = max((index for index,call in enumerate(history) if call['name']=='record_decision_step' and json.loads(call['arguments'])['stage']=='comparison'),default=-1)
                    latest_review = max((index for index,call in enumerate(history) if call['name']=='record_decision_step' and json.loads(call['arguments'])['stage']=='self_review'),default=-1)
                    if latest_comparison < latest_change:
                        answer_calls=[tool_call('record_decision_step',note_payload('comparison',ids),'compare')]
                        return self.completion({'role':'assistant','tool_calls':answer_calls})
                    if revised and 'revision' not in stages:
                        answer_calls=[tool_call('record_decision_step',note_payload('revision',ids),'revise-note')]
                        return self.completion({'role':'assistant','tool_calls':answer_calls})
                    if latest_review < latest_comparison or (revised and stages[-1]=='revision'):
                        answer_calls=[tool_call('record_decision_step',note_payload('self_review',ids),'self-review-'+str(int(revised)+1))]
                        return self.completion({'role':'assistant','tool_calls':answer_calls})
                    answer = ("【修订答复】" if revised else "【HTTP 测试答复】") + "根据你已有的键盘和充电器，这次只连接显示器时优先考虑直连线缆，避免为不需要的扩展功能花钱。"
                    if action == "use_owned":
                        answer += "你已有合适的线缆，建议先继续使用，暂时不用购买。"
                    elif action == "wait":
                        answer += "当前信息还不足或没有满足全部要求的候选，建议先补充接口信息。"
                    else:
                        answer += "候选符合已核对的连接需求，低价低规格线缆和昂贵扩展坞都存在取舍。"
                    if plan:
                        answer += '完整方案新增支出为 ' + str(plan['total_cost']) + ' 元，需按清单准备全部必需配件。'
                        if plan.get('ordered_ids'):
                            answer += '其中有待收货组件，须等待到齐后再核验使用。'
                    answer += "这里的价格和商品资料是示例信息。下单前请核对电脑视频输出、显示器输入、商品的分辨率刷新率和实际售价。"
                    if model == "key_echo":
                        answer += " " + self.headers.get("Authorization", "").removeprefix("Bearer ")
                    answer_calls = [tool_call("finish_decision", {"action": action, "product_ids": ids, "answer": answer,
                                                                 "evidence_ids": ids,
                                                                 "selection_reason":"已对照当前需求与已购记录比较方案，明确示例价格和实际核验步骤。",
                                                                 "follow_up_questions":[{"question":"你是否近期还需要连接网线和其他外设？","why":"这决定是否值得为扩展功能付费。"}] if model=='advisor_wait' else []}, "draft-"+str(int(revised)+1))]
                return self.completion({"role": "assistant", "tool_calls": answer_calls})

            def completion(self, message):
                self.reply(200, {"choices": [{"message": message}], "usage": {"prompt_tokens": 100, "completion_tokens": 60}})

            def reply(self, status, data):
                raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(status); self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base_url(self):
        return "http://127.0.0.1:"+str(self.server.server_port)

    def config(self, model="reject_once", key="fixture-private-key"):
        return {"base_url": self.base_url, "model": model, "api_key": key}

    def __enter__(self):
        self.thread.start(); return self

    def __exit__(self, *args):
        self.server.shutdown(); self.server.server_close(); self.thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(); parser.add_argument("--port", type=int, default=8030); args = parser.parse_args()
    with MockLLM(args.port) as server:
        print("Local HTTP fixture: "+server.base_url, flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            pass
