"""Bounded screenshot rounds for the order-import interface, without external requests."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--round', default='1')
args = parser.parse_args()
out = ROOT / 'qa'
out.mkdir(exist_ok=True)
fixture = out / 'order-design-fixture.jpg'
photo_fixture = out / 'order-keyboard-fixture.png'
def product_fixture(kind):
    # Original raster fixtures keep upload tests independent of display assets.
    image = Image.new('RGB', (160,160), '#f2f4f7')
    ink = ImageDraw.Draw(image)
    if kind == 'keyboard':
        ink.rounded_rectangle((12,46,148,116),8,fill='#c2c9d2')
        for row in range(4):
            for col in range(10):
                x,y=20+col*12,55+row*13
                ink.rounded_rectangle((x,y,x+8,y+8),2,fill='#fafafa')
        ink.rectangle((21,55,28,62),fill='#a04d48')
    elif kind == 'hub':
        ink.rounded_rectangle((18,51,133,110),10,fill='#c2c9d2')
        ink.line((132,73,149,73,149,40),fill='#9aa4b1',width=6)
        for x in (30,57,84):
            ink.rounded_rectangle((x,95,x+18,102),2,fill='#454d59')
        ink.ellipse((115,62,120,67),fill='#a04d48')
    else:
        ink.rectangle((62,24,69,49),fill='#98a2ae')
        ink.rectangle((92,24,99,49),fill='#98a2ae')
        ink.rounded_rectangle((43,46,118,136),13,fill='#dce1e8',outline='#b4bcc7',width=2)
        ink.rounded_rectangle((61,69,100,80),4,fill='#454d59')
        ink.rectangle((67,73,94,76),fill='#a04d48')
    return image
product_fixture('keyboard').save(photo_fixture)
im = Image.new('RGB', (720,1100), '#f5f5f5')
draw = ImageDraw.Draw(im)
draw.text((32,24), 'MY ORDERS  |  DEMONSTRATION FIXTURE', fill='#333')
for i,kind in enumerate(('keyboard','hub','charger')):
    top=110+i*300
    draw.rounded_rectangle((20,top,700,top+260),12,fill='white')
    im.paste(product_fixture(kind),(40,top+48))
    draw.text((228,top+56),kind.upper()+'  /  PRODUCT INFORMATION',fill='#333')
    draw.text((228,top+112),'STATUS TO CONFIRM  |  PRICE UNKNOWN',fill='#666')
im.save(fixture, quality=85)
shots, checks, errors = [], [], []
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True)
    for width,height in ((1440,1000),(768,1024),(390,844),(320,720)):
        page=browser.new_page(viewport={'width':width,'height':height})
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto('http://127.0.0.1:8031/')
        page.wait_for_function('document.querySelectorAll(".record").length>0')
        page.locator('#order-import-open').click()
        page.locator('#order-screenshot-file').set_input_files(str(fixture))
        page.wait_for_function('!document.getElementById("order-extract").disabled')
        path=out/f'orders-round{args.round}-upload-{width}.png'
        page.screenshot(path=str(path));shots.append(path)
        checks.append({'name':f'upload_fits_{width}','passed':page.locator('#order-import-dialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1')})
        page.locator('#order-manual').click()
        page.locator('.order-name').fill('京东订单中的无线键盘 · 用户核对')
        page.locator('.order-kind').select_option('keyboard')
        page.locator('.order-status').select_option('unknown')
        page.locator('[data-photo-row]').set_input_files(str(photo_fixture))
        page.wait_for_function('document.querySelector(".order-crop-image") && !document.getElementById("order-confirm").disabled')
        path=out/f'orders-round{args.round}-review-{width}.png'
        page.screenshot(path=str(path));shots.append(path)
        checks.append({'name':f'review_fits_{width}','passed':page.locator('#order-import-dialog').evaluate('e=>e.scrollWidth<=e.clientWidth+1')})
        checks.append({'name':f'page_fits_{width}','passed':page.evaluate('document.documentElement.scrollWidth<=innerWidth')})
        page.keyboard.press('Escape')
        checks.append({'name':f'focus_returns_{width}','passed':page.locator('#order-import-open').evaluate('e=>document.activeElement===e')})
        page.close()
    browser.close()
thumbs=[]
for path in shots:
    with Image.open(path) as img:
        img=img.convert('RGB');img.thumbnail((400,330));thumbs.append((path.name,img.copy()))
contact=Image.new('RGB',(4*420,2*365),'#e2e3e5');draw=ImageDraw.Draw(contact)
for i,(name,img) in enumerate(thumbs):
    # Pair upload and review for each device in one column.
    x=(i//2)*420;y=(i%2)*365
    draw.text((x+10,y+8),name,fill='#333');contact.paste(img,(x+10,y+30))
path=out/f'orders-round{args.round}-contact.jpg';contact.save(path,quality=85)
(out/f'orders-round{args.round}-design.json').write_text(json.dumps({'checks':checks,'errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':sum(c['passed'] for c in checks),'failed':[c['name'] for c in checks if not c['passed']],'errors':errors,'contact':str(path)},ensure_ascii=False))
assert all(c['passed'] for c in checks) and not errors
