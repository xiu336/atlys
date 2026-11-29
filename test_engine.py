import copy
import unittest
from engine import _stated_host_resolution_limit, analyze, bootstrap, normalize_state


class DecisionTests(unittest.TestCase):
    def state(self, scene="connect"):
        return copy.deepcopy(next(s["state"] for s in bootstrap()["scenarios"] if s["id"]==scene))

    def add_product(self, state, source, pid, **changes):
        item=copy.deepcopy(next(p for p in bootstrap()["catalog"] if p["id"]==source))
        item.update(id=pid,source_url="https://example.com/"+pid,**changes)
        state["custom_products"].append(item)
        return item

    def replace_monitor(self, state, features):
        self.add_product(state,"screen27","my_screen",features=features)
        next(row for row in state["owned"] if row["id"]=="screen27")["id"]="my_screen"

    def test_default_finds_unbrowsed_and_excludes_owned(self):
        s=self.state(); r=analyze(s)
        self.assertEqual(r["recommendation"]["product_ids"],["cable60"])
        self.assertNotIn("cable60",{p["id"] for p in s["browsed"]})
        excluded={p["id"]:p for p in r["excluded"]}
        self.assertEqual(excluded["keyboard"]["code"],"owned")
        self.assertTrue(any("预算" in x for x in excluded["dockpro"]["reasons"]))
        self.assertTrue(any("60" in x for x in excluded["hub30"]["reasons"]))

    def test_existing_item_ignores_purchase_budget(self):
        s=self.state("enough");s["budget"]=0
        self.assertEqual(analyze(s)["recommendation"]["action"],"use_owned")

    def test_pending_is_not_claimed_as_available(self):
        s=self.state("enough");s["owned"][-1]["status"]="ordered"
        r=analyze(s)
        self.assertEqual(r["recommendation"]["action"],"wait")
        self.assertIn("收货",r["summary"])

    def test_unknown_purchase_status_is_not_owned(self):
        s=self.state("enough");s["owned"][-1]["status"]="unknown"
        r=analyze(s)
        self.assertEqual(r["recommendation"]["action"],"buy")
        self.assertEqual(r["recommendation"]["product_ids"],["cable60"])

    def test_unknown_price_cannot_win_as_free_purchase(self):
        s=self.state()
        p=copy.deepcopy(next(p for p in bootstrap()["catalog"] if p["id"]=="cable60"))
        p.update(id="order_cable",price=0,price_known=False,import_source="order_screenshot")
        s["custom_products"]=[p]
        r=analyze(s)
        excluded=next(row for row in r["excluded"] if row["id"]=="order_cable")
        self.assertTrue(any("价格未知" in reason for reason in excluded["reasons"]))
        self.assertEqual(r["recommendation"]["product_ids"],["cable60"])

    def test_owned_item_with_unknown_price_can_still_be_reused(self):
        s=self.state();s["budget"]=0
        p=copy.deepcopy(next(p for p in bootstrap()["catalog"] if p["id"]=="cable60"))
        p.update(id="order_cable",price=0,price_known=False,import_source="order_screenshot")
        s["custom_products"]=[p];s["owned"].append({"id":p["id"],"status":"owned"})
        self.assertEqual(analyze(s)["recommendation"]["action"],"use_owned")

    def test_screenshot_spec_words_do_not_establish_compatibility(self):
        s=self.state()
        s["custom_products"]=[dict(id="order_hub",name="已购扩展坞",kind="hub",price=0,price_known=False,import_source="order_screenshot",source_url="",features={},specs=["4K 60Hz","USB-C"])]
        s["owned"].append({"id":"order_hub","status":"owned"})
        r=analyze(s)
        self.assertNotEqual(r["recommendation"]["action"],"use_owned")
        self.assertEqual(normalize_state(s)["custom_products"][0]["features"],{})

    def test_model_can_interpret_natural_workstation_request(self):
        s=self.state();s["request"]="希望工作台一根线连接全部外设。";s["answers"]={}
        self.assertEqual(analyze(s)["status"],"clarify")
        result=analyze(s,model_requirements={"use_case":"desk_setup","needs":{},"basis":"工作台一根线连接全部外设"})
        self.assertEqual(result["intent"]["use_case"],"desk_setup")
        self.assertEqual(result["recommendation"]["product_ids"],["hub60"])
        self.assertEqual(s["request"],"希望工作台一根线连接全部外设。")

    def test_model_cannot_invent_quote_or_override_budget(self):
        s=self.state()
        for requirements in ({"use_case":"desk_setup","needs":{},"basis":"用户想要网口"},{"use_case":"display_only","needs":{"budget":999999},"basis":s["request"][:20]}):
            with self.assertRaises(ValueError): analyze(s,model_requirements=requirements)

    def test_model_cannot_relax_explicit_requirements(self):
        s=self.state();s["request"]="只连接显示器，需要4K 60Hz。"
        for needs in ({"resolution":"1080p"},{"refresh_hz":30}):
            with self.assertRaises(ValueError):analyze(s,model_requirements={"use_case":"display_only","needs":needs,"basis":"需要4K 60Hz"})

    def test_resolution_target_is_not_silently_reduced_by_host_limit(self):
        for request in (
            "连接一台4K 60Hz显示器，但电脑只能输出1080p。只连接显示器。",
            "电脑只能输出1080p，但目标是连接4K 60Hz显示器。只连接显示器。",
        ):
            with self.subTest(request=request):
                s=self.state();s["request"]=request
                host=self.add_product(s,"air14","limited_host")
                host["features"]["resolution"]="1080p"
                next(row for row in s["owned"] if row["id"]=="air14")["id"]="limited_host"
                result=analyze(s)
                self.assertEqual(result["status"],"no_match")
                self.assertIn("输出上限不足",result["recommendation"]["title"])
                self.assertIsNone(result["plan"])
                self.assertNotEqual(result["recommendation"]["action"],"buy")

    def test_stated_host_resolution_limit_is_detected_and_merged_strictly(self):
        self.assertEqual(_stated_host_resolution_limit("电脑只能输出 1080p"),"1080p")
        self.assertEqual(_stated_host_resolution_limit("笔记本最高支持 4K 输出"),"4K")
        self.assertEqual(_stated_host_resolution_limit("主机输出分辨率上限为 1080p"),"1080p")
        self.assertIsNone(_stated_host_resolution_limit("电脑目标是 4K 输出"))

        s=self.state();s["request"]="电脑只能输出 1080p，但目标是连接 4K 60Hz 显示器。只连接显示器。"
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertIn("笔记本视频输出上限不足",r["recommendation"]["title"])
        self.assertIsNone(r["plan"])

        s=self.state();s["request"]="笔记本最高支持 1080p 输出，但目标是连接 4K 显示器。只连接显示器。"
        host=self.add_product(s,"air14","recorded_4k_host")
        host["features"]["resolution"]="4K"
        next(row for row in s["owned"] if row["id"]=="air14")["id"]="recorded_4k_host"
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertIn("笔记本视频输出上限不足",r["recommendation"]["title"])

    def test_negative_resolution_mention_does_not_override_target(self):
        s=self.state();s["request"]="目标4K 60Hz，不是1080p；只连接显示器。"
        result=analyze(s)
        self.assertEqual(result["intent"]["needs"]["resolution"],"4K")

    def test_explicitly_accepted_lower_resolution_becomes_target(self):
        for rejection,acceptance in (("不是必须","就可以"),("不是硬性要求","也可以"),("不强制","即可"),("不必","够用")):
            with self.subTest(rejection=rejection,acceptance=acceptance):
                s=self.state();s["request"]=f"4K{rejection}，1080p{acceptance}。只连接显示器。"
                result=analyze(s)
                self.assertEqual(result["status"],"ready")
                self.assertEqual(result["intent"]["needs"]["resolution"],"1080p")
                self.assertEqual(result["recommendation"]["product_ids"],["cable60"])

    def test_explicit_display_target_and_host_cap_remain_conflicting(self):
        s=self.state();s["request"]="连接4K屏，电脑目前最高只支持1080p，1080p也可以。只连接显示器。"
        result=analyze(s)
        self.assertEqual(result["status"],"no_match")
        self.assertEqual(result["intent"]["needs"]["resolution"],"4K")
        self.assertIn("笔记本视频输出上限不足",result["recommendation"]["title"])

    def test_duplicate_owned_statuses_are_rejected_in_either_order(self):
        for rows in ([{"id":"cable60","status":"owned"},{"id":"cable60","status":"returned"}],
                     [{"id":"cable60","status":"returned"},{"id":"cable60","status":"owned"}]):
            with self.subTest(rows=rows):
                s=self.state();s["owned"]+=rows
                with self.assertRaises(ValueError):normalize_state(s)

    def test_returned_and_gifted_do_not_suppress_personal_purchase(self):
        for status in ("returned","gifted"):
            s=self.state("enough");s["owned"][-1]["status"]=status
            self.assertEqual(analyze(s)["recommendation"]["action"],"buy")

    def test_unknown_interface_requires_confirmation(self):
        s=self.state("clarify")
        self.assertEqual(analyze(s)["status"],"clarify")
        s["answers"]["laptop_video"]="yes"
        self.assertEqual(analyze(s)["status"],"ready")
        s["answers"]["laptop_video"]="no"
        self.assertEqual(analyze(s)["status"],"no_match")

    def test_unknown_hdmi_is_asked_after_usb_c_is_confirmed_unsupported(self):
        s=self.state("clarify")
        s["custom_products"]=[dict(id="laptop_hdmi_unknown",name="待核对笔记本",kind="laptop",price=0,
            features={"usb_c_video":False,"hdmi":None},specs=[],source_url="https://example.com/laptop")]
        s["owned"][0]["id"]="laptop_hdmi_unknown"
        s["answers"]["laptop_video"]="no"
        result=analyze(s)
        self.assertEqual(result["status"],"clarify")
        self.assertEqual(result["questions"][0]["id"],"laptop_hdmi")
        s["answers"]["laptop_hdmi"]="yes"
        self.assertEqual(analyze(s)["recommendation"]["product_ids"],["hdmi60"])
        s["answers"]["laptop_hdmi"]="no"
        self.assertEqual(analyze(s)["status"],"no_match")

    def test_more_devices_change_the_recommendation(self):
        self.assertEqual(analyze(self.state("desk"))["recommendation"]["product_ids"],["hub60"])

    def test_negative_requirements_do_not_create_unwanted_ports(self):
        s=self.state();s["request"]="只连接显示器，不需要网线和供电。"
        self.assertEqual(analyze(s)["recommendation"]["product_ids"],["cable60"])

    def test_explicit_lower_specs_can_reduce_cost(self):
        s=self.state();s["request"]="只连接显示器，1080p 30Hz 就够用。";s["budget"]=40
        self.assertEqual(analyze(s)["recommendation"]["product_ids"],["cable30"])

    def test_multiple_laptops_require_device_selection(self):
        s=self.state();s["owned"].append({"id":"laptopunknown","status":"owned"})
        self.assertEqual(analyze(s)["questions"][0]["id"],"laptop_id")
        s["answers"]["laptop_id"]="laptopunknown"
        self.assertEqual(analyze(s)["questions"][0]["id"],"laptop_video")

    def test_multiple_screens_not_falsely_verified(self):
        s=self.state();s["request"]="我要连接两台显示器。"
        self.assertEqual(analyze(s)["status"],"no_match")

    def test_low_budget_does_not_relax_required_specs(self):
        s=self.state();s["budget"]=40
        self.assertEqual(analyze(s)["status"],"no_match")

    def test_invalid_budgets(self):
        for value in (True,-1,float("nan"),float("inf"),"500",None):
            s=self.state();s["budget"]=value
            with self.assertRaises(ValueError):normalize_state(s)

    def test_state_secrets_not_preserved(self):
        s=self.state();s["api_key"]="never-export"
        self.assertNotIn("api_key",normalize_state(s))

    def test_bad_enum_types_return_validation_errors(self):
        s=self.state();s["owned"][0]["status"]=[]
        with self.assertRaises(ValueError):normalize_state(s)
        s=self.state();s["answers"]["use_case"]={}
        with self.assertRaises(ValueError):normalize_state(s)

    def test_custom_unknown_specs_not_invented(self):
        s=self.state()
        s["custom_products"]=[dict(id="custom_test",name="用户商品",kind="hub",price=10,features={},specs=[],source_url="https://item.jd.com/123.html")]
        r=analyze(s)
        self.assertNotIn("custom_test",{p["id"] for p in r["ranked"]})

    def test_unsafe_product_link_rejected(self):
        s=self.state()
        s["custom_products"]=[dict(id="custom_test",name="用户商品",kind="hub",price=10,features={},specs=[],source_url="javascript:alert(1)")]
        with self.assertRaises(ValueError):normalize_state(s)

    def test_displayport_only_monitor_rejects_hdmi_chain(self):
        s=self.state()
        self.replace_monitor(s,dict(resolution="4K",refresh_hz=60,hdmi=False,displayport=True,usb_c_video=False))
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertIsNone(r["plan"])
        row=next(p for p in r["excluded"] if p["id"]=="cable60")
        self.assertTrue(any("HDMI" in reason and "不匹配" in reason for reason in row["reasons"]))
        cable=self.add_product(s,"cable60","c_to_dp",price=69)
        cable["features"]["output"]="displayport"
        self.assertEqual(analyze(s)["recommendation"]["product_ids"],["c_to_dp"])

    def test_monitor_unknown_input_requires_task_confirmation_and_can_clear(self):
        s=self.state()
        self.replace_monitor(s,dict(resolution="4K",refresh_hz=60,hdmi=None,displayport=None,usb_c_video=None))
        r=analyze(s)
        self.assertEqual(r["questions"][0]["id"],"monitor_input")
        self.assertIsNone(r["plan"])
        s["answers"]["monitor_input"]="hdmi"
        self.assertEqual(analyze(s)["recommendation"]["product_ids"],["cable60"])
        for cleared in (None,""):
            s["answers"]["monitor_input"]=cleared
            self.assertNotIn("monitor_input",normalize_state(s)["answers"])
            self.assertEqual(analyze(s)["questions"][0]["id"],"monitor_input")

    def test_monitor_confirmation_cannot_override_explicitly_unsupported_port(self):
        s=self.state();s["answers"]["monitor_input"]="displayport"
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertIn("不支持",r["summary"])

    def test_multiple_recorded_monitors_require_selection_before_using_specs(self):
        s=self.state()
        self.add_product(s,"screen27","second_screen",features=dict(resolution="1080p",refresh_hz=30,hdmi=False,displayport=True))
        s["owned"].append(dict(id="second_screen",status="ordered"))
        self.assertEqual(analyze(s)["questions"][0]["id"],"monitor_id")
        s["answers"]["monitor_id"]="screen27"
        self.assertEqual(analyze(s)["recommendation"]["product_ids"],["cable60"])
        s["answers"]["monitor_id"]="second_screen"
        self.assertEqual(analyze(s)["status"],"no_match")

    def test_monitor_selection_must_be_active_monitor(self):
        for pid in ("air14","screen27",[]):
            s=self.state();s["owned"]=[r for r in s["owned"] if r["id"]!="screen27"]
            s["answers"]["monitor_id"]=pid
            with self.assertRaises(ValueError):normalize_state(s)

    def test_pd_input_and_legacy_rating_do_not_confirm_output(self):
        s=self.state("desk")
        p=self.add_product(s,"hub60","input_only",price=1)
        p["features"].pop("pd_output_w")
        r=analyze(s)
        self.assertNotIn("input_only",{row["id"] for row in r["ranked"]})
        row=next(row for row in r["excluded"] if row["id"]=="input_only")
        self.assertTrue(any("PD 输入功率不代表输出功率" in reason for reason in row["reasons"]))
        p["features"]["pd_output_w"]=85
        p["features"].pop("pd_source_min_w")
        self.assertNotIn("input_only",{row["id"] for row in analyze(s)["ranked"]})

    def test_desk_plan_supplies_every_component_and_budgets_total(self):
        s=self.state("desk");r=analyze(s);plan=r["plan"]
        self.assertEqual(plan["primary_id"],"hub60")
        self.assertEqual(plan["total_cost"],476)
        self.assertEqual(set(plan["purchase_ids"]),{"hub60","hdmi60","charger100","pd100"})
        self.assertNotIn("charger",{row["id"] for row in plan["components"]})
        self.assertEqual({row["role"] for row in plan["components"]},{"host","monitor","primary","video_cable","pd_source","pd_cable"})
        self.assertEqual(plan["total_cost"],sum(row["additional_cost"] for row in plan["components"]))
        self.assertEqual(r["recommendation"]["plan"],plan)
        self.assertTrue(plan["connection_steps"] and plan["checks"] and plan["limitations"])
        s["budget"]=475
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertIsNone(r["plan"])
        self.assertTrue(any("完整方案" in reason and "预算" in reason for row in r["excluded"] for reason in row["reasons"]))

    def test_owned_hub_still_requires_accessory_purchase_and_budget(self):
        s=self.state("desk");s["owned"].append(dict(id="hub60",status="owned"))
        r=analyze(s)
        self.assertEqual(r["recommendation"]["action"],"buy")
        self.assertEqual(r["recommendation"]["product_ids"],["hub60"])
        self.assertEqual(r["plan"]["total_cost"],257)
        self.assertNotIn("hub60",r["plan"]["purchase_ids"])
        self.assertEqual(next(row for row in r["owned_options"] if row["id"]=="hub60")["plan"],r["plan"])
        s["budget"]=256
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertNotEqual(r["recommendation"]["action"],"use_owned")

    def test_full_owned_plan_is_free_but_ordered_dependency_requires_wait(self):
        s=self.state("desk");s["budget"]=0
        s["owned"] += [dict(id=pid,status="owned") for pid in ("hub60","hdmi60","charger100","pd100")]
        r=analyze(s)
        self.assertEqual(r["recommendation"]["action"],"use_owned")
        self.assertEqual(r["plan"]["purchase_ids"],[])
        self.assertEqual(r["plan"]["total_cost"],0)
        s["owned"][-1]["status"]="ordered"
        r=analyze(s)
        self.assertEqual(r["recommendation"]["action"],"wait")
        self.assertEqual(r["plan"]["ordered_ids"],["pd100"])
        self.assertIn("收货",r["summary"])
        self.assertTrue(any("到齐" in limitation for limitation in r["plan"]["limitations"]))

    def test_buy_plan_may_wait_for_existing_order(self):
        s=self.state("desk");s["owned"].append(dict(id="pd100",status="ordered"))
        r=analyze(s)
        self.assertEqual(r["recommendation"]["action"],"buy")
        self.assertEqual(r["plan"]["ordered_ids"],["pd100"])
        self.assertNotIn("pd100",r["plan"]["purchase_ids"])
        self.assertEqual(r["plan"]["total_cost"],417)
        self.assertIn("到齐",r["summary"])

    def test_accessory_preference_is_owned_then_ordered_then_known_buy_price(self):
        s=self.state("desk")
        cheap=self.add_product(s,"charger100","cheap100",price=10)
        unknown=self.add_product(s,"charger100","unknown100",price=0,price_known=False)
        r=analyze(s)
        self.assertIn("cheap100",r["plan"]["purchase_ids"])
        self.assertNotIn("unknown100",r["plan"]["purchase_ids"])
        s["owned"].append(dict(id="charger100",status="ordered"))
        self.assertIn("charger100",analyze(s)["plan"]["ordered_ids"])
        s["owned"].append(dict(id="unknown100",status="owned"))
        r=analyze(s)
        self.assertIn("unknown100",r["plan"]["owned_ids"])
        self.assertNotIn("cheap100",{row["id"] for row in r["plan"]["components"]})

    def test_unknown_accessory_price_cannot_complete_plan_as_free(self):
        s=self.state("desk")
        hub=self.add_product(s,"hub60","power200",price=1)
        hub["features"].update(pd_input_w=200,pd_source_min_w=200)
        charger=self.add_product(s,"charger100","source200",price=0,price_known=False)
        charger["features"].update(pd_output_w=200,pd_cable_included=True,pd_cable_w=200)
        r=analyze(s)
        self.assertNotIn("power200",{row["id"] for row in r["ranked"]})
        row=next(row for row in r["excluded"] if row["id"]=="power200")
        self.assertTrue(any("价格未知" in reason for reason in row["reasons"]))
        s["owned"].append(dict(id="source200",status="owned"))
        self.assertIn("power200",{row["id"] for row in analyze(s)["ranked"]})

    def test_unknown_laptop_power_pauses_instead_of_defaulting_to_65w(self):
        s=self.state("desk")
        p=self.add_product(s,"air14","no_power")
        p["features"].pop("power_required_w")
        s["owned"][0]["id"]="no_power"
        r=analyze(s)
        self.assertEqual(r["status"],"clarify")
        self.assertEqual(r["questions"][0]["id"],"power_required_w")
        self.assertIsNone(r["plan"])
        self.assertIsNone(r["intent"]["needs"]["pd_w"])
        s["request"] += "笔记本需要 65 W 供电。"
        self.assertEqual(analyze(s)["recommendation"]["product_ids"],["hub60"])

    def test_imported_spec_words_do_not_fill_new_output_or_pd_fields(self):
        s=self.state("desk")
        p=self.add_product(s,"hub60","legacy_hub",price=1,import_source="order_screenshot",specs=["HDMI 输出","100 W PD 输入和输出"])
        for key in ("output","pd_output_w","pd_source_min_w"):
            p["features"].pop(key)
        s["owned"].append(dict(id="legacy_hub",status="owned"))
        normalized=normalize_state(s)["custom_products"][0]["features"]
        self.assertNotIn("output",normalized)
        self.assertNotIn("pd_output_w",normalized)
        self.assertNotIn("legacy_hub",{row["id"] for row in analyze(s)["owned_options"]})

    def test_explicit_included_cables_remove_only_the_corresponding_purchases(self):
        s=self.state("desk")
        p=self.add_product(s,"hub60","included_hub",price=210)
        p["features"].update(video_cable_included=True,pd_cable_included=True,pd_cable_w=100)
        r=analyze(s)
        self.assertEqual(r["recommendation"]["product_ids"],["included_hub"])
        self.assertEqual(set(r["plan"]["purchase_ids"]),{"included_hub","charger100"})
        self.assertEqual(r["plan"]["total_cost"],359)

    def test_missing_accessories_in_request_cannot_silently_reuse_conflicting_records(self):
        s=self.state("desk");s["request"] += "我没有充电器。"
        r=analyze(s)
        self.assertEqual(r["status"],"clarify")
        self.assertEqual(r["questions"][0]["id"],"records_conflict")
        self.assertIsNone(r["plan"])
        s["owned"]=[row for row in s["owned"] if row["id"]!="charger"]
        self.assertIn("charger100",analyze(s)["plan"]["purchase_ids"])
        s=self.state("desk");s["request"] += "没有 PD 线。"
        s["owned"].append(dict(id="pd100",status="owned"))
        self.assertEqual(analyze(s)["questions"][0]["id"],"records_conflict")

    def test_monitor_recorded_video_limit_blocks_unreachable_requirement(self):
        for features in (dict(resolution="1080p",refresh_hz=60,hdmi=True),dict(resolution="4K",refresh_hz=30,hdmi=True)):
            with self.subTest(features=features):
                s=self.state();self.replace_monitor(s,features)
                r=analyze(s)
                self.assertEqual(r["status"],"no_match")
                self.assertIsNone(r["plan"])
                self.assertEqual(r["ranked"],[])
                self.assertIn("显示器录入上限",r["summary"])

    def test_unknown_monitor_video_specs_pause_without_default_capability(self):
        for features in (dict(hdmi=True),dict(resolution="4K",hdmi=True),dict(refresh_hz=60,hdmi=True)):
            with self.subTest(features=features):
                s=self.state();self.replace_monitor(s,features)
                r=analyze(s)
                self.assertEqual(r["status"],"clarify")
                self.assertEqual(r["questions"][0]["id"],"monitor_specs")
                self.assertIsNone(r["plan"])
        s=self.state();s["request"]="连接显示器";self.replace_monitor(s,dict(hdmi=True))
        self.assertIsNone(analyze(s)["intent"]["needs"]["resolution"])
        self.assertIsNone(analyze(s)["intent"]["needs"]["refresh_hz"])

    def test_desk_setup_defaults_respect_each_explicitly_denied_feature(self):
        s=self.state("desk");s["request"]="给桌面连接显示器，不需要键鼠、网线和供电。"
        r=analyze(s)
        self.assertEqual(r["intent"]["use_case"],"desk_setup")
        self.assertEqual(r["intent"]["needs"]["usb_a"],0)
        self.assertFalse(r["intent"]["needs"]["ethernet"])
        self.assertEqual(r["intent"]["needs"]["pd_w"],0)
        self.assertEqual(r["recommendation"]["product_ids"],["cable60"])
        self.assertEqual(r["plan"]["total_cost"],79)
        s["request"]="给桌面连接显示器，不需要网线和供电。"
        r=analyze(s)
        self.assertEqual(r["intent"]["needs"]["usb_a"],2)
        self.assertFalse(r["intent"]["needs"]["ethernet"])
        self.assertEqual(r["intent"]["needs"]["pd_w"],0)
        with self.assertRaises(ValueError):
            analyze(s,model_requirements=dict(use_case="desk_setup",needs=dict(pd_w=65),basis="给桌面连接显示器"))

    def test_pd_passthrough_cannot_use_hdmi_host_connection(self):
        s=self.state("desk")
        laptop=self.add_product(s,"air14","hdmi_host")
        laptop["features"].update(usb_c_video=False,hdmi=True)
        s["owned"][0]["id"]="hdmi_host"
        hub=self.add_product(s,"hub60","hdmi_power_hub",price=1)
        hub["features"]["input"]="hdmi"
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertIsNone(r["plan"])
        row=next(row for row in r["excluded"] if row["id"]=="hdmi_power_hub")
        self.assertTrue(any("PD 回传供电需要" in reason for reason in row["reasons"]))

    def test_host_answer_cannot_override_explicitly_unsupported_output(self):
        s=self.state()
        laptop=self.add_product(s,"air14","no_video_host")
        laptop["features"].update(usb_c_video=False,hdmi=False,displayport=False)
        s["owned"][0]["id"]="no_video_host"
        s["answers"].update(laptop_video="yes",laptop_hdmi="yes")
        self.assertEqual(analyze(s)["status"],"no_match")

    def test_each_included_pd_cable_requires_its_own_sufficient_rating(self):
        for supplier in ("primary","charger"):
            for rating in (None,65,100):
                with self.subTest(supplier=supplier,rating=rating):
                    s=self.state("desk")
                    hub=self.add_product(s,"hub60","included_hub",price=210)
                    charger=self.add_product(s,"charger100","included_charger",price=140)
                    item=hub if supplier=="primary" else charger
                    item["features"]["pd_cable_included"]=True
                    if rating is not None:item["features"]["pd_cable_w"]=rating
                    # An unrelated rating on the other product must never validate this supplied cable.
                    other=charger if supplier=="primary" else hub
                    other["features"]["pd_cable_w"]=240
                    r=analyze(s);plan=r["plan"]
                    self.assertEqual(plan["primary_id"],"included_hub")
                    self.assertEqual("pd100" in plan["purchase_ids"],rating!=100)
                    self.assertEqual(plan["total_cost"],399 if rating==100 else 458)
                    if rating==100:
                        self.assertTrue(any(item["name"] in check and "附带 PD 线额定功率 100 W" in check for check in plan["checks"]))
                    else:
                        self.assertTrue(any("独立 PD 线额定功率 100 W" in check for check in plan["checks"]))

    def test_missing_accessory_modifiers_and_reverse_negation(self):
        for missing in ("没有 USB-C 充电器","没带可用的 USB-C 100 W PD 充电器","缺少一个兼容的 PD 充电器"):
            with self.subTest(missing=missing):
                s=self.state("desk");s["request"]+=missing
                self.assertEqual(analyze(s)["questions"][0]["id"],"records_conflict")
        for present in ("并不是没有 USB-C 充电器","并非没有 PD 充电器","没有必要购买充电器","并不缺少充电器"):
            with self.subTest(present=present):
                s=self.state("desk");s["request"]+=present
                self.assertEqual(analyze(s)["status"],"ready")
        for missing in ("没有 USB-C PD 线","没有 USB-C 充电线","缺少 100W PD 供电线"):
            with self.subTest(missing=missing):
                s=self.state("desk");s["owned"].append(dict(id="pd100",status="owned"))
                s["request"]+=missing
                self.assertEqual(analyze(s)["questions"][0]["id"],"records_conflict")

    def test_insufficient_included_pd_cables_cannot_complete_without_replacement(self):
        s=self.state("desk")
        hub=self.add_product(s,"hub60","power200",price=1)
        hub["features"].update(pd_input_w=200,pd_source_min_w=200,pd_cable_included=True,pd_cable_w=100)
        charger=self.add_product(s,"charger100","source200",price=1)
        charger["features"].update(pd_output_w=200,pd_cable_included=True,pd_cable_w=65)
        r=analyze(s)
        self.assertNotIn("power200",{row["id"] for row in r["ranked"]})
        row=next(row for row in r["excluded"] if row["id"]=="power200")
        self.assertTrue(any("缺少额定功率至少 200 W" in reason for reason in row["reasons"]))

    def test_zero_host_pd_input_blocks_power_plan_but_unknown_stays_limited(self):
        s=self.state("desk")
        s["request"]="顯示器、鍵鼠、網線與供電，筆記本需要 65 W 供電。"
        host=self.add_product(s,"air14","host_rejects_pd")
        host["features"]["pd_input_w"]=0
        s["owned"][0]["id"]="host_rejects_pd"
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertIsNone(r["plan"])
        self.assertIn("PD 接收上限 0 W",r["summary"])
        s=self.state("desk")
        r=analyze(s)
        self.assertEqual(r["status"],"ready")
        self.assertTrue(any("PD 接收能力尚未录入" in limitation for limitation in r["plan"]["limitations"]))

    def test_explicit_host_video_output_limit_blocks_higher_requirement(self):
        s=self.state()
        host=self.add_product(s,"air14","host_1080_30")
        host["features"].update(resolution="1080p",refresh_hz=30)
        s["owned"][0]["id"]="host_1080_30"
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertIsNone(r["plan"])
        self.assertIn("笔记本已录入的视频输出上限",r["summary"])

    def test_capability_only_host_limit_is_checked_against_monitor_default(self):
        s=self.state()
        s["request"]="电脑只能输出1080p，只连接显示器。"
        r=analyze(s)
        self.assertEqual(r["status"],"no_match")
        self.assertEqual(r["intent"]["needs"]["resolution"],"4K")
        self.assertIn("笔记本视频输出上限不足",r["recommendation"]["title"])
        self.assertIsNone(r["plan"])

    def test_pd_source_must_cover_primary_output_as_well_as_declared_minimum(self):
        s=self.state("desk")
        hub=self.add_product(s,"hub60","source_20_hub",price=1)
        hub["features"]["pd_source_min_w"]=20
        charger=self.add_product(s,"charger100","source20",price=1)
        charger["features"]["pd_output_w"]=20
        s["owned"]=[row for row in s["owned"] if row["id"]!="charger"]
        s["owned"].append(dict(id="source20",status="owned"))
        r=analyze(s)
        row=next(row for row in r["ranked"] if row["id"]=="source_20_hub")
        source=next(component for component in row["plan"]["components"] if component["role"]=="pd_source")
        self.assertEqual(source["id"],"charger100")
        self.assertNotIn("source20",row["plan"]["purchase_ids"])
        self.assertTrue(any("充电器 PD 输出 100 W ≥ 主件电源需求 85 W" in check for check in row["plan"]["checks"]))

    def test_pd_source_and_cable_are_ranked_by_complete_bundle_cost(self):
        s=self.state("desk");s["budget"]=400
        self.add_product(s,"charger100","cheap_source",price=100)
        bundled=self.add_product(s,"charger100","bundled_source",price=119)
        bundled["features"].update(pd_cable_included=True,pd_cable_w=100)
        r=analyze(s)
        self.assertEqual(r["status"],"ready")
        self.assertEqual(r["recommendation"]["product_ids"],["hub60"])
        self.assertEqual(r["plan"]["total_cost"],387)
        self.assertIn("bundled_source",r["plan"]["purchase_ids"])
        self.assertNotIn("cheap_source",r["plan"]["purchase_ids"])
        self.assertNotIn("pd100",r["plan"]["purchase_ids"])
        self.assertTrue(any(f"{bundled['name']} 附带 PD 线额定功率 100 W" in check for check in r["plan"]["checks"]))


if __name__=="__main__":unittest.main()
