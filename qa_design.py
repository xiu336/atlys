"""Compact visual proof for the shopping studio, with no external model requests."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser();parser.add_argument("--round",default="1");parser.add_argument("--url",default="http://127.0.0.1:8031");args=parser.parse_args()
out=ROOT/"qa";out.mkdir(exist_ok=True)
errors=[];checks=[];shots=[]
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    for width,height in ((1440,1000),(768,1024),(390,844)):
        page=browser.new_page(viewport={"width":width,"height":height},device_scale_factor=1)
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.goto(args.url);page.wait_for_function("document.getElementById('record-select').options.length>0")
        checks.append({"name":"overflow_"+str(width),"passed":page.evaluate("document.documentElement.scrollWidth<=innerWidth")})
        checks.append({"name":"submit_visible_"+str(width),"passed":page.locator("#analyze-btn").evaluate("e=>e.getBoundingClientRect().bottom<=innerHeight")})
        checks.append({"name":"scene_image_loaded_"+str(width),"passed":page.locator(".empty-art img").evaluate("e=>e.complete && e.naturalWidth>0")})
        shot=out/("studio-round"+args.round+"-"+str(width)+".png");page.screenshot(path=str(shot));shots.append(shot)
        if width==1440:
            page.locator("#model-open").click();page.locator("#reviewer-separate").check()
            dialog=out/("studio-round"+args.round+"-dialog.png");page.screenshot(path=str(dialog));shots.append(dialog)
            page.keyboard.press("Escape")
            checks.append({"name":"dialog_escape_returns_focus","passed":page.locator("#model-open").evaluate("e=>e===document.activeElement")})
        page.close()
    page=browser.new_page()
    page.goto(args.url);page.wait_for_function("document.getElementById('record-select').options.length>0")
    for width in (320,360,960,1024,1280,1920):
        page.set_viewport_size({"width":width,"height":1000})
        checks.append({"name":"overflow_"+str(width),"passed":page.evaluate("document.documentElement.scrollWidth<=innerWidth")})
    browser.close()
contact=Image.new("RGB",(1240,970),"#f6f5f1")
positions=((12,35,800,560),(12,620,800,310),(830,35,390,450),(830,515,390,430))
for shot,(x,y,w,h) in zip(shots,positions):
    im=Image.open(shot).convert("RGB")
    if "dialog" in shot.stem:im=im.crop((400,0,1040,1000))
    im.thumbnail((w,h));contact.paste(im,(x,y));ImageDraw.Draw(contact).text((x,y-20),shot.stem,fill="#263e35")
path=out/("studio-round"+args.round+"-contact.jpg");contact.save(path,quality=84)
report={"checks":checks,"errors":errors,"contact":str(path),"shots":[str(s) for s in shots]}
(out/("studio-round"+args.round+"-report.json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(report,ensure_ascii=False))
if errors or any(not item["passed"] for item in checks):raise SystemExit(1)
