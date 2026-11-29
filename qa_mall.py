"""Storefront and photo acceptance. Screenshots remain local; no external model calls."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--url', default='http://127.0.0.1:8031')
parser.add_argument('--round', default='1')
args = parser.parse_args()
out = ROOT / 'qa'
out.mkdir(exist_ok=True)
checks, errors, shots = [], [], []

def check(name, passed):
    checks.append({'name': name, 'passed': bool(passed)})
    if not passed:
        raise AssertionError(name)

def loaded(page):
    page.wait_for_function("document.querySelectorAll('#records-list .record').length>0")
    page.wait_for_function("Array.from(document.querySelectorAll('.product-image')).every(e=>e.complete && e.naturalWidth>0)")

def screenshot(page, name):
    path = out / f'mall-round{args.round}-{name}.png'
    if name.startswith('owned-') or name=='browsed':
        page.locator('.records').screenshot(path=str(path))
    elif name=='recommendation':
        page.locator('.recommendation').screenshot(path=str(path))
    else:
        page.screenshot(path=str(path))
    shots.append(path)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    for width, height in ((1440,1000),(768,1024),(390,844)):
        page = browser.new_page(viewport={'width':width,'height':height})
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(args.url)
        loaded(page)
        check(f'no_overflow_{width}', page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
        check(f'submit_first_screen_{width}', page.locator('#analyze-btn').evaluate('e=>e.getBoundingClientRect().bottom<=innerHeight'))
        check(f'owned_photos_{width}', page.locator('#records-list .product-image').count()==4)
        check(f'hero_two_lines_{width}', page.locator('.hero-copy h1').evaluate('e=>e.getBoundingClientRect().height<=parseFloat(getComputedStyle(e).lineHeight)*2+2'))
        screenshot(page, str(width))
        if width in (1440,390):
            page.locator('.records').scroll_into_view_if_needed()
            page.evaluate("document.querySelector('.records').scrollIntoView({block:'start',behavior:'instant'})")
            screenshot(page, f'owned-{width}')
        if width==1440:
            page.locator('#browsed-tab').click()
            check('browsed_photos',page.locator('#records-list .product-image').count()==3)
            check('record_tabs_match_counts', page.locator('#browsed-count').inner_text()=='3' and page.locator('#owned-count').inner_text()=='4')
            screenshot(page,'browsed')
        page.close()

    page=browser.new_page(viewport={'width':1440,'height':1000})
    page.on('pageerror',lambda e:errors.append(str(e)))
    requests=[]
    page.on('request',lambda r:requests.append(r.url) if r.method=='POST' and '/api/analyze' in r.url else None)
    page.goto(args.url); loaded(page)
    for width in (320,360,560,800,960,1024,1280,1920):
        page.set_viewport_size({'width':width,'height':1000})
        check(f'extra_width_{width}',page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
    page.set_viewport_size({'width':1440,'height':1000})
    page.locator('#model-open').click(); page.keyboard.press('Escape')
    check('dialog_focus_returns',page.locator('#model-open').evaluate('e=>document.activeElement===e'))
    fixture=out/'photo-upload-fixture.png'
    im=Image.new('RGB',(1400,1000),'#eee4d7')
    draw=ImageDraw.Draw(im);draw.rounded_rectangle((240,120,1160,780),radius=40,fill='#333b44');draw.text((350,400),'MY OWN LAPTOP',fill='white');im.save(fixture)
    with page.expect_file_chooser() as chooser:
        page.locator('[data-image-edit="air14"]').click()
    chooser.value.set_files(str(fixture))
    page.wait_for_function("document.querySelector('[data-product-id=air14] .photo-caption').textContent==='你的商品照片'")
    check('upload_uses_blob',page.locator('[data-product-id="air14"] .product-image').get_attribute('src').startswith('blob:'))
    check('upload_resized',page.locator('[data-product-id="air14"] .product-image').evaluate('e=>Math.max(e.naturalWidth,e.naturalHeight)<=960'))
    page.reload();loaded(page)
    check('upload_survives_reload',page.locator('[data-product-id="air14"] .photo-caption').inner_text()=='你的商品照片')
    check('upload_no_model_calls',not requests)
    check('photo_excluded_from_state',page.evaluate("!JSON.stringify(cleanState(state)).includes('blob:') && !localStorage.getItem('buyright.records.v1')?.includes('blob:')"))
    before=page.locator('[data-product-id="air14"] .product-image').get_attribute('src')
    with page.expect_file_chooser() as chooser:
        page.locator('[data-image-edit="air14"]').click()
    chooser.value.set_files({'name':'broken.png','mimeType':'image/png','buffer':b'not a real PNG'})
    page.wait_for_function("document.getElementById('notice').textContent.includes('无法读取')")
    check('bad_image_keeps_previous',page.locator('[data-product-id="air14"] .product-image').get_attribute('src')==before)
    with page.expect_file_chooser() as chooser:
        page.locator('[data-image-edit="air14"]').click()
    chooser.value.set_files({'name':'too-big.png','mimeType':'image/png','buffer':b'x'*(5*1024*1024+1)})
    page.wait_for_function("document.getElementById('notice').textContent.includes('5 MB')")
    check('oversized_image_rejected',page.locator('[data-product-id="air14"] .product-image').get_attribute('src')==before)
    page.locator('.record-tools>summary').click()
    with page.expect_download() as download: page.locator('#export-btn').click()
    export=out/f'mall-export-round{args.round}.json'; download.value.save_as(str(export))
    check('export_contains_no_image',all(x not in export.read_text(encoding='utf-8') for x in ['blob:','data:image','api_key','product-photos']))
    page.locator('#mode-select').select_option('demo');page.locator('#analyze-btn').click()
    page.wait_for_function("document.getElementById('adopt-btn') && !document.getElementById('analyze-btn').disabled")
    check('recommendation_has_photo',page.locator('.recommendation .product-image').count()==1)
    check('photo_not_sent_to_analysis',page.evaluate("!JSON.stringify(cleanState(state)).includes('blob:')"))
    page.locator('.recommendation').scroll_into_view_if_needed();screenshot(page,'recommendation')
    blocked=browser.new_page()
    blocked.add_init_script("IDBFactory.prototype.open=()=>{throw new DOMException('Blocked','SecurityError')}")
    blocked.goto(args.url);loaded(blocked)
    with blocked.expect_file_chooser() as chooser:
        blocked.locator('[data-image-edit=air14]').click()
    chooser.value.set_files(str(fixture))
    blocked.wait_for_function("document.getElementById('notice').textContent.includes('无法打开')")
    check('storage_error_no_false_success',blocked.locator('[data-product-id=air14] .photo-caption').inner_text()=='品类参考图')
    blocked.close()
    unavailable=browser.new_page()
    unavailable.route('**/static/products/charger.svg',lambda route:route.abort())
    unavailable.goto(args.url)
    unavailable.wait_for_function("document.querySelector('[data-product-id=charger] .photo-empty-text')")
    check('unavailable_photo_has_fallback',unavailable.locator('[data-product-id=charger] .product-image').count()==0)
    check('unavailable_photo_can_be_replaced',unavailable.locator('[data-image-edit=charger]').is_visible())
    unavailable.close()
    page.goto(args.url+'/pricing.html')
    for width in (1440,390):
        page.set_viewport_size({'width':width,'height':1000})
        check(f'pricing_no_overflow_{width}',page.evaluate('document.documentElement.scrollWidth<=innerWidth'))
    browser.close()

contact=Image.new('RGB',(1440,1260),'#f5f5f5')
positions={'1440':(10,28,890,620),'768':(930,28,260,480),'390':(1210,28,220,480),
           'owned-1440':(10,690,890,420),'owned-390':(930,580,260,630),
           'browsed':(10,1130,680,120),'recommendation':(710,1130,190,120)}
for path in shots:
    name=path.stem.removeprefix(f'mall-round{args.round}-')
    x,y,w,h=positions[name]
    im=Image.open(path).convert('RGB'); im.thumbnail((w,h));contact.paste(im,(x,y))
    ImageDraw.Draw(contact).text((x,y-20),path.stem,fill='#202124')
contact_path=out/f'mall-round{args.round}-contact.jpg';contact.save(contact_path,quality=85)
report={'checks':checks,'errors':errors,'shots':[str(s) for s in shots],'contact':str(contact_path)}
(out/f'mall-round{args.round}-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':len(checks),'errors':errors,'contact':str(contact_path)},ensure_ascii=False))
if errors:raise SystemExit(1)
