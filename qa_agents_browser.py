"""Actual browser -> Flask -> local HTTP model fixture; no external model quality claims."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from mock_llm import MockLLM

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument("--url",default="http://127.0.0.1:8031");parser.add_argument("--round",default="1");args=parser.parse_args()
out=ROOT/"qa";out.mkdir(exist_ok=True)
checks=[];errors=[];shots=[]

def check(name, ok):
    checks.append({"name":name,"passed":bool(ok)})
    if not ok:raise AssertionError(name)

def submit(page):
    page.locator("#analyze-btn").click()
    page.wait_for_function("!document.getElementById('analyze-btn').disabled")

with MockLLM() as provider,sync_playwright() as playwright:
    browser=playwright.chromium.launch(headless=True)
    page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.on("console",lambda event:errors.append(event.text) if event.type=="error" else None)
    page.goto(args.url);page.wait_for_function("document.getElementById('record-select').options.length>0")
    check("打开页面不自动请求模型",not provider.captured)
    check("默认双Agent模式",page.locator("#mode-select").input_value()=="model")
    page.locator("#model-open").click()
    check("当前DeepSeek预设",page.locator("#model-name").input_value()=="deepseek-flash")
    page.locator("#model-base").fill(provider.base_url);page.locator("#model-name").fill("reject_once");page.locator("#model-key").fill("fixture-private-key")
    page.locator("#test-model").click();page.wait_for_function("!document.getElementById('test-model').disabled")
    check("测试按钮发起真实HTTP请求",len(provider.captured)==1 and "connection_probe" in str(provider.captured[0]["payload"]["tools"]))
    page.locator("#save-model").click()
    check("保存不自动运行购物模型",len(provider.captured)==1)
    submit(page)
    check("真实模型文案可见","修订答复" in page.locator(".answer-text").inner_text())
    check("第一次退回第二次通过",page.locator(".quality-panel .qa-verdict").inner_text()=="通过" and page.locator(".review-round").count()==2)
    check("质检四维具体依据",page.locator(".quality-dimension").count()==4 and "核实" in page.locator(".quality-dimensions").inner_text())
    check("通过后允许采纳",page.locator("#adopt-btn").count()==1)
    qa=[row["payload"] for row in provider.captured if row["payload"]["tools"][0]["function"]["name"]=="submit_quality_review"]
    check("质检使用两次独立上下文",len(qa)==2 and all(len(row["messages"])==2 for row in qa))
    page.locator(".review-history>summary").click();page.locator(".review-round>summary").first.click()
    check("能查看原始草稿和退回原因","HTTP 测试答复" in page.locator(".review-round").first.inner_text() and "缺少具体" in page.locator(".review-round").first.inner_text())
    page.locator(".review-history>summary").click()
    for width,height in ((1440,1000),(768,1024),(390,1000)):
        page.set_viewport_size({"width":width,"height":height})
        page.locator(".agent-answer" if width>760 else ".quality-panel").scroll_into_view_if_needed()
        if width>760:page.evaluate("document.querySelector('.agent-answer').scrollIntoView({block:'start'})")
        else:page.evaluate("document.querySelector('.quality-panel').scrollIntoView({block:'start'})")
        check("模型结果无横向溢出_"+str(width),page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        shot=out/("agents-round"+args.round+"-"+str(width)+".png");page.screenshot(path=str(shot));shots.append(shot)
    for width in (320,360,960,1024,1920):
        page.set_viewport_size({"width":width,"height":1000})
        check("长回答与质检无溢出_"+str(width),page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
    page.set_viewport_size({"width":1440,"height":1000})
    stored=page.evaluate("localStorage.getItem('buyright.records.v1')")
    check("密钥不写入购物记录","fixture-private-key" not in stored)
    page.locator(".record-tools>summary").click()
    with page.expect_download() as download:page.locator("#export-btn").click()
    export=out/("agents-export-round"+args.round+".json");download.value.save_as(str(export))
    check("导出不包含密钥","fixture-private-key" not in export.read_text(encoding="utf-8"))
    count=len(provider.captured);page.locator("#adopt-btn").click()
    check("采纳只更新记录不自动计费",len(provider.captured)==count and page.locator("#adopt-btn").count()==0)
    page.locator("[data-scene=connect]").click()
    check("切换场景不自动计费",len(provider.captured)==count)
    page.locator("#model-open").click();page.locator("#model-name").fill("qa_pass")
    page.locator("#reviewer-separate").check();page.locator("#reviewer-base").fill(provider.base_url);page.locator("#reviewer-name").fill("qa_http_error");page.locator("#reviewer-key").fill("reviewer-private-key")
    page.locator("#save-model").click();submit(page)
    check("质检失败明确标注",page.locator(".quality-panel .qa-verdict").inner_text()=="质检未完成")
    check("质检失败保留未通过草稿","待审草稿" in page.locator(".agent-answer").inner_text())
    check("失败禁止采纳及购买入口",page.locator("#adopt-btn").count()==0 and page.locator(".rec-actions a").count()==0)
    check("独立质检使用自己的密钥",provider.captured[-1]["authorization"]=="Bearer reviewer-private-key")
    page.locator("#model-open").click();page.locator("#reviewer-name").fill("qa_reject");page.locator("#save-model").click();submit(page)
    check("重写仍未通过时停止推荐",page.locator(".quality-panel .qa-verdict").inner_text()=="未通过" and page.locator(".review-round").count()==2 and page.locator("#adopt-btn").count()==0)
    check("无页面脚本及控制台错误",not errors)
    browser.close()

contact=Image.new("RGB",(1240,940),"#edf1f7")
for index,shot in enumerate(shots):
    im=Image.open(shot).convert("RGB")
    if index==0:im=im.crop((370,0,1440,1000))
    im.thumbnail((600,880) if index==0 else (300,880))
    x=(12,626,938)[index];contact.paste(im,(x,40));ImageDraw.Draw(contact).text((x,12),shot.stem,fill="#14233e")
contact_path=out/("agents-round"+args.round+"-contact.jpg");contact.save(contact_path,quality=84)
report={"checks":checks,"console_errors":errors,"screenshots":[str(s) for s in shots],"contact_sheet":str(contact_path),"upstream":"local HTTP fixture; no real DeepSeek key provided"}
(out/("agents-report-round"+args.round+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"passed":len(checks),"errors":errors,"contact":str(contact_path)},ensure_ascii=False))
