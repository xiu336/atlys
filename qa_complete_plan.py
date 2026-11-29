"""Browser checks for complete connection plans; uses only local fictional data."""
from __future__ import annotations

import copy
import json
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from app import create_app
from engine import bootstrap

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "qa"
OUT.mkdir(exist_ok=True)
checks, errors, screenshots, analysis_requests = [], [], [], []


def check(name, value):
    checks.append(dict(name=name, passed=bool(value)))
    if not value:
        raise AssertionError(name)


def scene_state(name="connect"):
    return copy.deepcopy(next(s["state"] for s in bootstrap()["scenarios"] if s["id"] == name))


def submit(page):
    page.locator("#mode-select").select_option("demo")
    page.locator("#analyze-btn").click()
    page.wait_for_function("!document.getElementById('analyze-btn').disabled")
    page.wait_for_function("report != null")
    return page.evaluate("report")


def import_records(page, state):
    with page.expect_response("**/api/analyze") as response:
        page.locator("#records-file").set_input_files(dict(
            name="complete-plan-fixture.json", mimeType="application/json",
            buffer=json.dumps(state, ensure_ascii=False).encode("utf-8")))
    check("record_import_http_ok", response.value.ok)
    page.wait_for_function("report === null")
    page.wait_for_function("expected => state.request === expected", arg=state["request"])


def screenshot(page, name):
    path = OUT / name
    page.locator("#result-panel").screenshot(path=str(path))
    screenshots.append(str(path))


server = make_server("127.0.0.1", 0, create_app(), threaded=True)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=1000))
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: analysis_requests.append(request.url)
                if "/api/analyze" in request.url else None)
        page.goto(f"http://127.0.0.1:{server.server_port}/")
        page.wait_for_function("typeof state !== 'undefined' && state !== null")
        check("default_does_not_call_model", page.locator("#mode-select").input_value() == "model" and page.evaluate("report == null") and not analysis_requests)
        page.get_by_role("button", name="免配置体验", exact=False).click()
        page.wait_for_function("report != null && !document.getElementById('analyze-btn').disabled")
        result = page.evaluate("report")
        check("explicit_demo_without_api_setup", result["mode"] == "demo" and result["plan"]["total_cost"] == 79)
        check("primary_button_consistent_label", page.locator("#analyze-btn").inner_text() == "开始核对")

        page.locator("[data-scene=desk]").click()
        result = submit(page)
        plan = result["plan"]
        check("desk_has_complete_purchase_list", set(plan["purchase_ids"]) == {"hub60", "hdmi60", "charger100", "pd100"})
        check("desk_prices_all_required_purchases", plan["total_cost"] == 476 and sum(c["additional_cost"] for c in plan["components"]) == 476)
        text = page.locator("#result-panel").inner_text()
        check("full_cost_and_steps_visible", "476" in text and all(page.evaluate("id => catalogMap.get(id).name", pid) in text for pid in plan["purchase_ids"]) and bool(plan["connection_steps"]))
        check("decision_summary_precedes_details", text.index("先看结论") < text.index("完整连接方案") and "虚构商品与价格" in text)
        check("local_record_action_is_explicit", "记入本地已购记录" in text and "不会下单" in text)
        screenshot(page, "complete-plan-desktop.png")
        for width in (390, 320):
            page.set_viewport_size(dict(width=width, height=844))
            check(f"complete_plan_no_overflow_{width}", page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        screenshot(page, "complete-plan-mobile.png")
        page.set_viewport_size(dict(width=1440, height=1000))
        before = page.evaluate("state.owned")
        page.locator("#adopt-btn").click()
        after = page.evaluate("state.owned")
        additions = {row["id"] for row in after} - {row["id"] for row in before}
        check("adopt_records_every_purchase", additions == set(plan["purchase_ids"]))
        result = submit(page)
        check("purchased_setup_reuses_at_zero_cost", result["recommendation"]["action"] == "use_owned" and result["plan"]["total_cost"] == 0)

        state = scene_state()
        screen = copy.deepcopy(next(p for p in bootstrap()["catalog"] if p["id"] == "screen27"))
        screen.update(id="dp_monitor", name="仅有 DisplayPort 输入的显示器")
        screen["features"].update(hdmi=False, displayport=True, usb_c_video=False)
        state["custom_products"] = [screen]
        state["owned"] = [dict(id="dp_monitor", status="owned") if r["id"] == "screen27" else r for r in state["owned"]]
        state["request"] += " 本次显示器只有 DisplayPort 输入。"
        import_records(page, state)
        result = submit(page)
        check("displayport_only_screen_blocks_hdmi_plan", result["recommendation"]["action"] == "wait" and not result["recommendation"]["product_ids"] and page.locator("#adopt-btn").count() == 0)
        reasons = next(row for row in result["excluded"] if row["id"] == "cable60")["reasons"]
        check("monitor_mismatch_explained", any("显示器" in reason for reason in reasons))

        screen["features"] = dict(resolution="4K", refresh_hz=60)
        state["custom_products"] = [screen]
        state["request"] = scene_state()["request"] + " 显示器接口还没确认。"
        import_records(page, state)
        result = submit(page)
        check("unknown_monitor_input_requests_confirmation", result["status"] == "clarify" and any(q["id"] == "monitor_input" for q in result["questions"]) and page.locator("#adopt-btn").count() == 0)
        page.locator("[data-answer=monitor_input][data-value=hdmi]").click()
        result = submit(page)
        check("confirmed_monitor_input_unblocks", result["recommendation"]["product_ids"] == ["cable60"])
        page.reload()
        page.wait_for_function("typeof state !== 'undefined' && state !== null")
        check("monitor_confirmation_persists", page.evaluate("state.answers.monitor_input") == "hdmi")

        state = scene_state("desk")
        state["owned"] = [r for r in state["owned"] if r["id"] != "charger"]
        state["request"] += " 没有 USB-C 充电器，也没有 PD 线。"
        import_records(page, state)
        result = submit(page)
        plan = result["plan"]
        check("missing_power_equipment_is_explicit_purchase", {"charger100", "pd100"} <= set(plan["purchase_ids"]) and "charger" not in plan["owned_ids"] and plan["total_cost"] == 476)
        state["budget"] = 219
        state["request"] += " 本次新增支出上限 219 元。"
        import_records(page, state)
        result = submit(page)
        check("primary_in_budget_but_setup_over_budget_blocks", result["recommendation"]["action"] == "wait" and page.locator("#adopt-btn").count() == 0)

        state = scene_state("desk")
        state["owned"].append(dict(id="hub60", status="owned"))
        state["request"] += " 已有扩展坞，核对需要补什么。"
        import_records(page, state)
        result = submit(page)
        check("owned_primary_only_buys_supplements", result["recommendation"]["product_ids"] == ["hub60"] and result["recommendation"]["action"] == "buy" and set(result["plan"]["purchase_ids"]) == {"hdmi60", "charger100", "pd100"} and result["plan"]["total_cost"] == 257)
        before = page.evaluate("state.owned")
        page.locator("#adopt-btn").click()
        after = page.evaluate("state.owned")
        check("supplement_adoption_preserves_owned_primary", sum(r["id"] == "hub60" for r in after) == 1 and len(after) - len(before) == 3)

        state = scene_state("enough")
        next(r for r in state["owned"] if r["id"] == "screen27")["status"] = "ordered"
        state["request"] += " 显示器还在运输中。"
        import_records(page, state)
        result = submit(page)
        check("ordered_monitor_is_readable_but_not_actionable", result["recommendation"]["action"] == "wait" and "screen27" in result["plan"]["ordered_ids"] and "待收货" in page.locator("#result-panel").inner_text() and page.locator("#adopt-btn").count() == 0)

        page.locator(".record-tools > summary").click()
        page.locator("#custom-open").click()
        page.locator("#custom-name").fill("QA 仅 DP 输入显示器")
        page.locator("#custom-kind").select_option("monitor")
        page.locator("#custom-price").fill("100")
        page.locator("#custom-url").fill("https://example.com/qa-monitor")
        page.locator("#custom-resolution").select_option("4K")
        page.locator("#custom-refresh").fill("60")
        page.locator("#custom-hdmi").select_option("no")
        page.locator("#custom-displayport").select_option("yes")
        page.locator("#custom-video").select_option("no")
        with page.expect_response("**/api/analyze") as response:
            page.locator("#custom-form button[type=submit]").click()
        check("custom_monitor_http_ok", response.value.ok)
        page.locator("#custom-dialog").wait_for(state="hidden")
        page.reload()
        page.wait_for_function("typeof state !== 'undefined' && state !== null")
        features = page.evaluate("state.custom_products.find(p => p.name === 'QA 仅 DP 输入显示器').features")
        check("monitor_port_form_persists_after_refresh", features["hdmi"] is False and features["displayport"] is True and features["usb_c_video"] is False)

        page.locator(".record-tools > summary").click()
        page.locator("#custom-open").click()
        page.locator("#custom-name").fill("QA 供电规格扩展坞")
        page.locator("#custom-kind").select_option("hub")
        page.locator("#custom-price").fill("200")
        page.locator("#custom-url").fill("https://example.com/qa-hub")
        page.locator("#custom-input").select_option("usb_c")
        page.locator("#custom-output").select_option("hdmi")
        page.locator("#custom-resolution").select_option("4K")
        page.locator("#custom-refresh").fill("60")
        page.locator("#custom-pd-input").fill("100")
        page.locator("#custom-pd-output").fill("85")
        page.locator("#custom-pd-source-min").fill("100")
        page.locator("#custom-pd-cable-w").fill("100")
        page.locator("#custom-video-cable").select_option("no")
        page.locator("#custom-pd-cable").select_option("no")
        with page.expect_response("**/api/analyze") as response:
            page.locator("#custom-form button[type=submit]").click()
        check("custom_power_features_http_ok", response.value.ok)
        page.locator("#custom-dialog").wait_for(state="hidden")
        page.reload()
        page.wait_for_function("typeof state !== 'undefined' && state !== null")
        features = page.evaluate("state.custom_products.find(p => p.name === 'QA 供电规格扩展坞').features")
        check("directional_power_and_inclusion_form_persist", features["pd_input_w"] == 100 and features["pd_output_w"] == 85 and features["pd_source_min_w"] == 100 and features["pd_cable_w"] == 100 and features["output"] == "hdmi" and features["video_cable_included"] is False and features["pd_cable_included"] is False)

        # Repair an existing screenshot record through the same form.
        state = scene_state()
        screen.update(id="qa_imported_monitor", name="QA 截图显示器", price=0,
                      price_known=False, source_url="", import_source="order_screenshot",
                      specs=["截图原始说明：显示规格待核对"])
        screen["features"] = dict(hdmi=True, displayport=False, usb_c_video=False)
        state["custom_products"] = [screen]
        state["owned"] = [dict(id=screen["id"], status="owned", note="已拥有，保留此记录")
                          if r["id"] == "screen27" else r for r in state["owned"]]
        state["browsed"].append(dict(id=screen["id"], note="保留浏览记录"))
        state["answers"].update(monitor_id=screen["id"], monitor_input="hdmi")
        import_records(page, state)
        result = submit(page)
        check("missing_monitor_specs_explain_what_to_edit", result["status"] == "clarify" and any(q["id"] == "monitor_specs" for q in result["questions"]))
        page.evaluate("""async id => {
            const canvas = document.createElement('canvas');
            canvas.width = 240; canvas.height = 160;
            const drawing = canvas.getContext('2d');
            drawing.fillStyle = '#eef0f3'; drawing.fillRect(0, 0, 240, 160);
            drawing.fillStyle = '#444b55'; drawing.fillRect(30, 20, 180, 105);
            drawing.fillStyle = '#d7dce4'; drawing.fillRect(38, 28, 164, 89);
            drawing.fillStyle = '#a04d48'; drawing.fillRect(55, 45, 70, 8);
            drawing.fillStyle = '#969fab'; drawing.fillRect(111, 125, 18, 18);
            drawing.fillRect(85, 143, 70, 6);
            const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg'));
            await ProductImages.saveBatch([{id,blob}]);
            renderRecords();
        }""", screen["id"])
        before = page.evaluate("({owned:state.owned,browsed:state.browsed,count:state.custom_products.length})")
        page.locator('[data-edit-product=qa_imported_monitor]').click()
        check("edit_form_preserves_unknown_price_and_blank_link", page.locator("#custom-price").input_value() == "" and page.locator("#custom-url").input_value() == "" and not page.locator("#custom-url").evaluate("el=>el.required") and not page.locator("#custom-price").evaluate("el=>el.required"))
        page.locator("#custom-resolution").select_option("4K")
        page.locator("#custom-refresh").fill("60")
        for width in (390, 320):
            page.set_viewport_size(dict(width=width, height=844))
            check(f"edit_form_no_overflow_{width}", page.locator("#custom-dialog").evaluate("el=>el.scrollWidth<=el.clientWidth && el.getBoundingClientRect().right<=innerWidth"))
        page.locator("#custom-dialog").screenshot(path=str(OUT / "complete-plan-edit-mobile.png"))
        screenshots.append(str(OUT / "complete-plan-edit-mobile.png"))
        page.set_viewport_size(dict(width=1440, height=1000))
        page.route("**/api/analyze", lambda route: route.fulfill(status=400, content_type="application/json", body=json.dumps(dict(error="QA 保存失败，稍后重试"), ensure_ascii=False)))
        with page.expect_response("**/api/analyze") as response:
            page.locator("#custom-submit").click()
        check("edit_failure_is_reported", response.value.status == 400)
        page.wait_for_function("!document.getElementById('custom-submit').disabled")
        check("edit_failure_keeps_form_and_state", page.locator("#custom-dialog").is_visible() and page.locator("#custom-resolution").input_value() == "4K" and page.locator("#custom-refresh").input_value() == "60" and page.evaluate("!state.custom_products.find(p=>p.id==='qa_imported_monitor').features.resolution && report.status==='clarify'"))
        page.unroute("**/api/analyze")
        with page.expect_response("**/api/analyze") as response:
            page.locator("#custom-submit").click()
        check("edit_existing_product_http_ok", response.value.ok)
        page.locator("#custom-dialog").wait_for(state="hidden")
        after = page.evaluate("({owned:state.owned,browsed:state.browsed,count:state.custom_products.length})")
        check("edit_keeps_id_status_and_record_counts", before == after)
        check("edit_invalidates_previous_result_and_device_answers", page.evaluate("report === null && !state.answers.monitor_id && !state.answers.monitor_input"))
        product = page.evaluate("state.custom_products.find(p=>p.id==='qa_imported_monitor')")
        check("edit_keeps_import_source_and_unknown_price", product["import_source"] == "order_screenshot" and product["price_known"] is False and product["source_url"] == "" and product["features"]["resolution"] == "4K" and product["features"]["refresh_hz"] == 60)
        check("edit_keeps_original_screenshot_specs", "截图原始说明：显示规格待核对" in product["specs"] and len(product["specs"]) <= 10)
        page.reload()
        page.wait_for_function("typeof state !== 'undefined' && state !== null")
        check("edit_keeps_photo_after_refresh", page.evaluate("ProductImages.html(state.custom_products.find(p=>p.id==='qa_imported_monitor')).includes('你的商品照片')"))
        result = submit(page)
        check("edited_specs_unblock_the_original_monitor", result["recommendation"]["product_ids"] == ["cable60"] and "qa_imported_monitor" in result["plan"]["owned_ids"])
        page.locator(".record-tools > summary").click()
        page.locator("#custom-open").click()
        check("new_form_resets_edit_context", page.locator("#custom-dialog-title").inner_text() == "录入一件商品" and page.locator("#custom-name").input_value() == "" and page.locator("#custom-url").evaluate("el=>el.required") and page.locator("#custom-price").evaluate("el=>el.required"))
        check("no_browser_errors", not errors)
        browser.close()
finally:
    server.shutdown()
    (OUT / "complete-plan-report.json").write_text(json.dumps(dict(
        checks=checks, errors=errors, screenshots=screenshots,
        evidence="Local Flask HTTP and Chromium, fictional catalog, no external model or hardware."
    ), ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(dict(passed=len(checks), errors=errors, report=str(OUT / "complete-plan-report.json")), ensure_ascii=False))
