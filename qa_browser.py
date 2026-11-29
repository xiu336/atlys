"""Reproducible local UI checks; screenshots stay on disk, compact contact sheet for review."""
from pathlib import Path
import argparse
import json
from playwright.sync_api import sync_playwright
from PIL import Image, ImageOps, ImageDraw

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument("--round",default="1");parser.add_argument("--url",default="http://127.0.0.1:8031");args=parser.parse_args()
out=ROOT/"qa";out.mkdir(exist_ok=True)
errors=[];checks=[];shots=[]

def check(name, value):
    checks.append({"name":name,"passed":bool(value)})
    if not value:raise AssertionError(name)

def submit(page):
    with page.expect_response("**/api/analyze/stream"):
        page.locator("#analyze-btn").click()
    page.wait_for_function("!document.getElementById('analyze-btn').disabled")

def scene(page, name):
    page.locator("[data-scene="+name+"]").click()
    submit(page)

with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.on("console",lambda m:errors.append(m.text) if m.type=="error" else None)
    page.goto(args.url+"/")
    page.locator("#request-input").wait_for()
    check("默认模型模式不自动调用", page.locator("#mode-select").input_value()=="model" and page.locator("#adopt-btn").count()==0)
    page.locator("#mode-select").select_option("demo")
    submit(page)
    page.locator("#adopt-btn").wait_for()
    check("默认首选线缆",page.locator("#result-panel").inner_text().find("直连 C1")>=0)
    for width,height in ((1440,1000),(768,1024),(390,844)):
        context=browser.new_context(viewport={"width":width,"height":height},device_scale_factor=1)
        mobile=context.new_page();mobile.on("pageerror",lambda e:errors.append(str(e)))
        mobile.goto(args.url+"/");mobile.locator("#request-input").wait_for()
        mobile.locator("#mode-select").select_option("demo");submit(mobile);mobile.locator("#adopt-btn").wait_for()
        check("无横向溢出_"+str(width),mobile.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        shot=out/("round"+args.round+"-"+str(width)+".png");mobile.screenshot(path=str(shot));shots.append(shot);context.close()
    for width in (320,360,960,1024,1920):
        page.set_viewport_size({"width":width,"height":1000})
        check("补充宽度无溢出_"+str(width),page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    page.set_viewport_size({"width":1440,"height":1000})
    scene(page,"enough")
    page.get_by_text("这次，不用再买",exact=True).wait_for()
    check("已有够用不再购买",page.locator("#adopt-btn").count()==0)
    scene(page,"clarify")
    page.locator("[data-answer=laptop_video][data-value=yes]").wait_for()
    check("未知接口先澄清",page.locator("#adopt-btn").count()==0)
    page.locator("[data-answer=laptop_video][data-value=yes]").click()
    submit(page)
    page.locator("#adopt-btn").wait_for()
    scene(page,"desk")
    page.locator("#adopt-btn").wait_for()
    check("多设备需求改变推荐",page.locator(".recommendation h2").inner_text().find("桌伴 H6")>=0)
    page.locator("#budget-input").fill("100")
    check("编辑后旧结果失效",page.locator("#adopt-btn").count()==0)
    submit(page)
    # The result page now repeats the conclusion in the compact summary and
    # the detailed result card; scope the assertion to the summary so the
    # check remains deterministic under Playwright strict locators.
    page.locator(".decision-summary").get_by_text("暂时没有合适候选",exact=True).wait_for()
    scene(page,"connect")
    page.locator("#adopt-btn").wait_for()
    page.locator("#adopt-btn").click()
    submit(page)
    page.get_by_text("这次，不用再买",exact=True).wait_for()
    check("记为已购后避免重复推荐",True)
    page.locator(".record-tools>summary").click()
    with page.expect_download() as download:page.locator("#export-btn").click()
    path=out/"export-test.json";download.value.save_as(str(path))
    exported=json.loads(path.read_text(encoding="utf-8"))
    check("导出无模型密钥", "api_key" not in json.dumps(exported))
    with page.expect_response("**/api/analyze"):page.locator("#records-file").set_input_files(str(path))
    submit(page)
    page.get_by_text("这次，不用再买",exact=True).wait_for()
    check("导入导出往返保留状态",True)
    page.locator("#custom-open").click()
    page.locator("#custom-name").fill("用户录入测试线缆")
    page.locator("#custom-kind").select_option("cable")
    page.locator("#custom-price").fill("69")
    page.locator("#custom-url").fill("https://item.jd.com/123.html")
    page.locator("#custom-input").select_option("usb_c")
    page.locator("#custom-resolution").select_option("4K")
    page.locator("#custom-refresh").fill("60")
    with page.expect_response("**/api/analyze"):page.locator("#custom-form button[type=submit]").click()
    page.locator("#custom-dialog").wait_for(state="hidden")
    check("录入商品链接可用","用户录入测试线缆" in page.locator("#records-list").inner_text())
    page.locator("#model-open").click();page.locator("#model-key").fill("test-never-store")
    page.locator("#model-base").fill("https://example.com/v1");page.locator("#model-name").fill("test-model")
    page.locator("#save-model").click()
    stored=page.evaluate("localStorage.getItem('buyright.records.v1')")
    check("模型密钥不进localStorage","test-never-store" not in stored)
    page.locator("#mode-select").select_option("demo")
    page.goto(args.url+"/pricing.html")
    check("定价为试价无支付", "试价" in page.locator("main").inner_text())
    check("无页面脚本报错",not errors)
    browser.close()

contact=Image.new("RGB",(1240,860),"#edf1f7")
draw=ImageDraw.Draw(contact)
for i,shot in enumerate(shots):
    im=Image.open(shot).convert("RGB")
    limit=(570,790) if i==0 else (315,790)
    im.thumbnail(limit)
    x=(16,610,938)[i];y=45
    contact.paste(im,(x,y));draw.text((x,16),shot.stem,fill="#14233e")
contact_path=out/("round"+args.round+"-contact.jpg");contact.save(contact_path,quality=85)
if args.round=="2":
    compact=Image.new("RGB",(1240,860),"#edf1f7")
    desktop=Image.open(shots[0]).convert("RGB").crop((380,220,1440,1000))
    desktop.thumbnail((810,780));compact.paste(desktop,(10,40))
    phone=Image.open(shots[2]).convert("RGB");phone.thumbnail((390,805));compact.paste(phone,(840,40))
    ImageDraw.Draw(compact).text((10,12),"Desktop decision area / Mobile viewport",fill="#14233e")
    compact.save(contact_path,quality=85)
report={"round":args.round,"checks":checks,"console_errors":errors,"screenshots":[str(s) for s in shots],"contact_sheet":str(contact_path),"external_model_test":"local mock only","jd_account_connected":False}
(out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps({"passed":len(checks),"errors":errors,"contact":str(contact_path)},ensure_ascii=False))
