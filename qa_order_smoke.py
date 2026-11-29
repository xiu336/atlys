"""Browser -> Flask -> local vision HTTP fixture, plus persistence and cancel checks."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'qa'
OUT.mkdir(exist_ok=True)
photo_fixture=OUT/'order-charger-fixture.png'
photo=Image.new('RGB',(160,160),'#f2f4f7')
ink=ImageDraw.Draw(photo)
ink.rectangle((62,24,69,49),fill='#98a2ae')
ink.rectangle((92,24,99,49),fill='#98a2ae')
ink.rounded_rectangle((43,46,118,136),13,fill='#dce1e8',outline='#b4bcc7',width=2)
ink.rounded_rectangle((61,69,100,80),4,fill='#454d59')
ink.rectangle((67,73,94,76),fill='#a04d48')
photo.save(photo_fixture)
requests=[]
secret='vision-fixture-key-only-for-tests'
items=[
    {'name':'无线键盘','kind':'keyboard','status':'owned','price':199,'specs':[], 'thumbnail_bbox':[40/720,158/1100,160/720,160/1100],'customer_name':'PRIVATE NAME','order_id':'PRIVATE ORDER'},
    {'name':'Type-C 多口扩展坞','kind':'hub','status':'ordered','price':None,'specs':[], 'thumbnail_bbox':[40/720,458/1100,160/720,160/1100]},
    {'name':'充电器','kind':'charger','status':'unknown','price':None,'specs':[], 'thumbnail_bbox':[40/720,758/1100,160/720,160/1100]},
]
class Vision(BaseHTTPRequestHandler):
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        requests.append({'path':self.path,'body':body,'authorization':self.headers.get('Authorization')})
        if self.path.startswith('/slow/'):
            time.sleep(.9)
        if self.path.startswith('/fail/'):
            self.send_response(401);self.end_headers();self.wfile.write(('PRIVATE NAME '+secret).encode());return
        result={'choices':[{'message':{'content':json.dumps({'items':items,'warnings':['PRIVATE NAME '+secret]},ensure_ascii=False)},'finish_reason':'stop'}]}
        self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers()
        try:self.wfile.write(json.dumps(result,ensure_ascii=False).encode('utf-8'))
        except (BrokenPipeError,ConnectionResetError):pass
    def log_message(self,*args):pass
server=ThreadingHTTPServer(('127.0.0.1',0),Vision)
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{server.server_port}'
checks=[];errors=[]
def check(name,condition):
    checks.append({'name':name,'passed':bool(condition)})
    if not condition:raise AssertionError(name)
def config(page,path=''):
    page.locator('#order-vision-base').fill(base+path)
    page.locator('#order-vision-name').fill('vision-fixture')
    page.locator('#order-vision-key').fill(secret)
def upload(page):
    page.locator('#order-screenshot-file').set_input_files(str(OUT/'order-design-fixture.jpg'))
    page.wait_for_function('!document.getElementById("order-extract").disabled')
def open_dialog(page):
    page.locator('#order-import-open').click()
def loaded(page):
    page.wait_for_function('document.querySelectorAll("#records-list .record").length>0')

try:
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        context=browser.new_context(viewport={'width':1440,'height':1000})
        page=context.new_page();page.on('pageerror',lambda error:errors.append(str(error)))
        page.goto('http://127.0.0.1:8031/');loaded(page)
        before=page.evaluate('state.owned.length')
        open_dialog(page);upload(page);config(page)
        check('upload_and_config_do_not_call_model',len(requests)==0)
        page.locator('#order-extract').click()
        page.wait_for_selector('.order-draft')
        page.wait_for_function('!document.getElementById("order-confirm").disabled')
        check('actual_vision_http_request',len(requests)==1 and requests[0]['authorization']=='Bearer '+secret)
        body=requests[0]['body']
        check('vision_gets_image_url_without_tools',body['messages'][1]['content'][1]['image_url']['url'].startswith('data:image/jpeg;base64,') and 'tools' not in body)
        check('no_state_or_filename_in_model_payload','state' not in body and 'order-design-fixture' not in json.dumps(body))
        check('three_review_rows',page.locator('.order-draft').count()==3)
        check('recognition_not_saved',page.evaluate('state.owned.length')==before)
        check('private_model_fields_not_rendered','PRIVATE' not in page.locator('#order-review-step').inner_text() and secret not in page.locator('#order-review-step').inner_text())
        check('real_crops_displayed',page.locator('.order-crop-image').count()==3)
        check('status_and_price_conservative',page.locator('.order-status').nth(2).input_value()=='unknown' and page.locator('.order-price').nth(1).input_value()=='')
        page.locator('.order-name').nth(0).fill('已核对无线键盘')
        page.locator('[data-remove-row]').nth(2).click()
        page.locator('#order-add-row').click()
        check('edit_survives_add_and_remove',page.locator('.order-name').nth(0).input_value()=='已核对无线键盘')
        page.locator('.order-name').nth(2).fill('保温杯')
        page.locator('.order-status').nth(2).select_option('unknown')
        page.screenshot(path=str(OUT/'orders-http-review.png'))
        page.locator('#order-confirm').click();page.wait_for_function('!document.getElementById("order-import-dialog").open')
        check('confirmed_records_saved',page.evaluate('state.owned.length')==before+3)
        imported=page.evaluate('state.custom_products.filter(p=>p.import_source==="order_screenshot")')
        check('fields_only_no_features',len(imported)==3 and all(p['features']=={} and not p['source_url'] for p in imported))
        check('unknown_price_not_free',sum(p.get('price_known') is False for p in imported)==2 and page.locator('.record-price').filter(has_text='价格待确认').count()==2)
        check('photos_saved_to_shelf',page.locator('#records-list .photo-caption').filter(has_text='你的商品照片').count()==2)
        check('no_secrets_or_original_stored',page.evaluate('!localStorage.getItem("buyright.records.v1").includes("data:image") && !localStorage.getItem("buyright.records.v1").includes("vision-fixture")'))
        page.reload();loaded(page)
        check('records_and_crops_survive_refresh',page.evaluate('state.owned.length')==before+3 and page.locator('#records-list .photo-caption').filter(has_text='你的商品照片').count()==2)
        check('unknown_status_survives_refresh',page.evaluate('state.owned.filter(r=>r.status==="unknown").length')==1)
        open_dialog(page);page.locator('#order-manual').click()
        page.locator('.order-name').fill('已核对无线键盘');page.locator('.order-kind').select_option('keyboard');page.locator('.order-status').select_option('gifted');page.locator('.order-price').fill('199')
        page.locator('#order-confirm').click();page.wait_for_function('!document.getElementById("order-import-dialog").open')
        check('manual_import_needs_no_key_or_model',len(requests)==1)
        check('repeat_record_updates_without_duplication',page.evaluate('state.custom_products.length')==3 and page.evaluate('state.owned.filter(r=>r.status==="gifted").length')==1)
        check('dedup_keeps_existing_photo',page.locator('#records-list .photo-caption').filter(has_text='你的商品照片').count()==2)
        open_dialog(page)
        page.locator('#order-screenshot-file').set_input_files({'name':'broken.png','mimeType':'image/png','buffer':b'broken'})
        page.wait_for_function('document.getElementById("order-import-status").textContent.includes("无法读取")')
        check('bad_image_rejected_without_request',page.locator('#order-extract').is_disabled() and len(requests)==1)
        upload(page);config(page,'/fail');page.locator('#order-extract').click()
        page.wait_for_function('document.getElementById("order-import-status").textContent.includes("401")')
        check('provider_error_safe_and_not_saved','PRIVATE' not in page.locator('#order-import-status').inner_text() and secret not in page.locator('#order-import-status').inner_text() and page.evaluate('state.owned.length')==before+3)
        config(page,'/slow');page.locator('#order-extract').click()
        page.wait_for_function('document.getElementById("order-extract").disabled')
        page.wait_for_timeout(150);page.keyboard.press('Escape');open_dialog(page)
        page.wait_for_timeout(1100)
        check('cancelled_result_cannot_mutate_reopened_dialog',page.locator('#order-upload-step').is_visible() and page.locator('.order-draft').count()==0 and page.locator('#order-extract').is_disabled())
        check('original_preview_released_on_close',page.locator('#order-screenshot-image').get_attribute('src') is None)
        page.locator('#order-manual').click();page.locator('.order-name').fill('存储失败测试商品')
        page.evaluate('()=>{window.savedSetItem=Storage.prototype.setItem;Storage.prototype.setItem=function(){throw new DOMException("quota","QuotaExceededError")};}')
        page.locator('#order-confirm').click()
        page.wait_for_function('document.getElementById("order-import-status").textContent.includes("没有保存成功")')
        check('failed_record_save_preserves_draft_and_state',page.locator('#order-import-dialog').is_visible() and page.locator('.order-name').input_value()=='存储失败测试商品' and page.evaluate('state.owned.length')==before+3)
        page.evaluate('()=>{Storage.prototype.setItem=window.savedSetItem;}');page.keyboard.press('Escape')
        open_dialog(page);page.locator('#order-manual').click();page.locator('.order-name').fill('商品小图存储失败测试')
        page.locator('[data-photo-row]').set_input_files(str(photo_fixture))
        page.wait_for_function('document.querySelector(".order-crop-image") && !document.getElementById("order-confirm").disabled')
        page.evaluate('()=>{window.savedBatch=ProductImages.saveBatch;ProductImages.saveBatch=async()=>{throw new Error("fixture storage failure")};}')
        page.locator('#order-confirm').click();page.wait_for_function('!document.getElementById("order-import-dialog").open')
        check('photo_failure_preserves_confirmed_text',page.evaluate('state.owned.length')==before+4)
        check('photo_failure_shows_partial_save_warning','商品文字已保存' in page.locator('#notice').inner_text() and '小图未能保存' in page.locator('#notice').inner_text())
        check('photo_failure_does_not_claim_new_photo',page.locator('#records-list .photo-caption').filter(has_text='你的商品照片').count()==2)
        page.evaluate('()=>{ProductImages.saveBatch=window.savedBatch;}')
        page.locator('.record-tools>summary').click()
        with page.expect_download() as download:page.locator('#export-btn').click()
        export=OUT/'orders-export-test.json';download.value.save_as(str(export));text=export.read_text(encoding='utf-8')
        check('export_has_records_without_images_keys_or_private_fields',all(x not in text for x in ('data:image','blob:','api_key',secret,'PRIVATE')) and 'order_screenshot' in text)
        check('no_browser_errors',not errors)
        with Image.open(OUT/'orders-http-review.png') as img:
            img=img.convert('RGB');img.thumbnail((864,600));img.save(OUT/'orders-http-review-thumb.jpg',quality=85)
        browser.close()
finally:
    server.shutdown();server.server_close()
    (OUT/'orders-http-report.json').write_text(json.dumps({'checks':checks,'errors':errors,'vision_http_calls':len(requests)},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'passed':sum(c['passed'] for c in checks),'errors':errors,'vision_http_calls':len(requests)},ensure_ascii=False))
