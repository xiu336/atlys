"""Actual public model steps, autonomous questions and supplemental-user flow."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from mock_llm import MockLLM

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument('--round',default='1');args=parser.parse_args()
out=ROOT/'qa';out.mkdir(exist_ok=True)
checks=[];errors=[];shots=[]
def check(name,condition):
    checks.append({'name':name,'passed':bool(condition)})
    if not condition:raise AssertionError(name)
def configure(page,provider,model):
    page.locator('#model-open').click();page.locator('#model-base').fill(provider.base_url)
    page.locator('#model-name').fill(model);page.locator('#model-key').fill('autonomy-fixture-key')
    page.locator('#save-model').click()
def submit(page):
    page.locator('#analyze-btn').click();page.wait_for_function('!document.getElementById("analyze-btn").disabled')
with MockLLM() as provider,sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    page=browser.new_page(viewport={'width':1440,'height':1000})
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto('http://127.0.0.1:8031/');page.wait_for_function('document.querySelectorAll(".record").length>0')
    configure(page,provider,'reject_once')
    check('configuration_not_auto_run',not provider.captured)
    submit(page)
    check('six_real_model_opinions_visible',page.locator('.journey-item').count()==6)
    check('actual_revision_visible','根据质检改进' in page.locator('.agent-journey').inner_text())
    check('stream_contains_actual_model_opinions',page.evaluate('progressRows.some(row=>row.decision_step?.opinion.includes("核对"))'))
    check('steps_are_separate_model_requests',sum(any(call['function']['name']=='record_decision_step' for call in row['payload']['messages'][-2].get('tool_calls',[])) for row in provider.captured)>=4)
    page.locator('.journey-note>summary').nth(2).click()
    check('comparison_shows_evidence_and_unknowns','仍需确认' in page.locator('.journey-note').nth(2).inner_text() and page.locator('.journey-note').nth(2).locator('.evidence-chip').count()>0)
    for width,height in ((1440,1000),(768,1024),(390,844),(320,720)):
        page.set_viewport_size({'width':width,'height':height})
        check(f'journey_no_overflow_{width}',page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        path=out/f'autonomy-round{args.round}-journey-{width}.png';page.locator('.agent-journey').screenshot(path=str(path));shots.append(path)
    page.set_viewport_size({'width':1440,'height':1000})
    configure(page,provider,'advisor_wait');submit(page)
    check('model_pause_hides_purchase_action',page.locator('#adopt-btn').count()==0 and page.locator('.agent-follow-up').count()==1)
    check('specific_question_explains_effect','这决定是否值得' in page.locator('.agent-follow-up').inner_text())
    before=len(provider.captured);budget=page.evaluate('state.budget')
    page.locator('#agent-follow-up-input').fill('近期会连接网线，不需要供电。')
    page.locator('#agent-follow-up-form button').click()
    check('supplement_does_not_auto_call_model',len(provider.captured)==before)
    check('supplement_preserves_budget_and_literal_text',page.evaluate('state.budget')==budget and '补充信息：近期会连接网线，不需要供电。' in page.locator('#request-input').input_value())
    check('supplement_returns_focus_to_analysis',page.locator('#analyze-btn').evaluate('e=>document.activeElement===e'))
    submit(page)
    check('supplement_reaches_model_request',any('补充信息' in json.dumps(row['payload'],ensure_ascii=False) for row in provider.captured[before:]))
    for width,height in ((1440,1000),(390,844)):
        page.set_viewport_size({'width':width,'height':height})
        check(f'questions_no_overflow_{width}',page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        path=out/f'autonomy-round{args.round}-questions-{width}.png';page.locator('.agent-follow-up').screenshot(path=str(path));shots.append(path)
    page.set_viewport_size({'width':1440,'height':1000})
    page.locator('[data-scene=connect]').click()
    configure(page,provider,'advisor_autonomous');submit(page)
    check('model_can_choose_alternative_to_rule_ranking',page.locator('.recommendation h2').inner_text()==page.evaluate('catalogMap.get("hub60").name'))
    check('model_selection_reason_in_recommendation','已对照当前需求' in page.locator('.recommendation .reasons').inner_text())
    page.locator('[data-scene=clarify]').click()
    page.locator('#request-input').fill(page.locator('#request-input').input_value()+'\n补充信息：电脑 USB-C 已确认支持视频输出。')
    configure(page,provider,'advisor_confirm_video');submit(page)
    check('literal_user_confirmation_resolves_interface_question',page.locator('#adopt-btn').count()==1 and page.evaluate('report.intent.user_confirmations[0].value')=='yes')
    check('confirmation_not_saved_as_product_capability',page.evaluate('!state.answers.laptop_video'))
    # Probe text escaping with an isolated model-style field, without another request.
    page.evaluate('()=>{report.decision_steps[0].opinion="<img src=x onerror=alert(1)>";renderResult();}')
    check('model_opinion_html_escaped',page.locator('.agent-journey img').count()==0 and '<img' in page.locator('.journey-opinion').first.inner_text())
    check('no_browser_errors',not errors)
    browser.close()
contact=Image.new('RGB',(1440,860),'#e2e3e5');draw=ImageDraw.Draw(contact)
for i,path in enumerate(shots):
    with Image.open(path) as im:
        im=im.convert('RGB');im.thumbnail((460,390))
        x=(i%3)*480;y=(i//3)*430;draw.text((x+10,y+10),path.name,fill='#333');contact.paste(im,(x+10,y+32))
contact_path=out/f'autonomy-round{args.round}-contact.jpg';contact.save(contact_path,quality=85)
(out/f'autonomy-round{args.round}-report.json').write_text(json.dumps({'checks':checks,'errors':errors,'screenshots':[str(path) for path in shots]},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':len(checks),'errors':errors,'contact':str(contact_path)},ensure_ascii=False))
