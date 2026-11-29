"""Fictional, explicitly labeled products for a repeatable prototype."""
from copy import deepcopy
from urllib.parse import quote


def product(pid, name, kind, price, specs, features, description=""):
    return dict(id=pid, name=name, kind=kind, category={"laptop":"笔记本", "monitor":"显示器", "keyboard":"键盘", "charger":"充电器", "cable":"连接线", "hub":"扩展坞", "dock":"桌面坞"}[kind], price=price,
                description=description, specs=specs, features=features, consumable=False,
                source_label="内置演示商品 · 示例价格", source_url="https://search.jd.com/Search?keyword="+quote(" ".join(specs[:2])+" "+{"cable":"连接线","hub":"扩展坞","dock":"扩展坞"}.get(kind, name)), observed_at="演示快照")


CATALOG = [
    product("air14", "轻羽 Air 14 笔记本", "laptop", 5299, ["USB-C 视频输出", "65 W 供电"], {"usb_c_video": True, "hdmi": False, "displayport":False, "power_required_w":65}, "这是用户主动录入的已有设备信息。"),
    product("screen27", "清视 27 英寸显示器", "monitor", 1699, ["4K / 60 Hz", "HDMI 输入"], {"resolution":"4K", "refresh_hz":60, "hdmi":True, "displayport":False, "usb_c_video":False}),
    product("keyboard", "简键 K2 蓝牙键盘", "keyboard", 129, ["蓝牙连接", "多设备切换"], {}, "已购耐用品不再重复推荐。"),
    product("charger", "随行 65 W 充电器", "charger", 99, ["65 W PD 输出", "不含 PD 线"], {"pd_output_w":65,"pd_cable_included":False}),
    product("charger100", "随行 P100 充电器", "charger", 149, ["100 W PD 输出", "不含 PD 线"], {"pd_output_w":100,"pd_cable_included":False}),
    product("pd100", "供电 P100 · USB-C PD 线", "cable", 59, ["100 W PD 额定功率", "USB-C → USB-C"], {"input":"usb_c","output":"usb_c","pd_cable_w":100,"video":False}),
    product("cable60", "直连 C1 · USB-C 视频线", "cable", 79, ["4K / 60 Hz", "USB-C → HDMI"], {"video":True,"resolution":"4K","refresh_hz":60,"usb_a":0,"ethernet":False,"pd_w":0,"input":"usb_c","output":"hdmi"}, "按录入规格提供 USB-C 到 HDMI 的单屏连接候选，实际效果需核验。"),
    product("cable30", "轻连 C0 · 基础视频线", "cable", 39, ["4K / 30 Hz", "USB-C → HDMI"], {"video":True,"resolution":"4K","refresh_hz":30,"usb_a":0,"ethernet":False,"pd_w":0,"input":"usb_c","output":"hdmi"}),
    product("hdmi60", "直连 H1 · HDMI 视频线", "cable", 49, ["4K / 60 Hz", "HDMI → HDMI"], {"video":True,"resolution":"4K","refresh_hz":60,"usb_a":0,"ethernet":False,"pd_w":0,"input":"hdmi","output":"hdmi"}),
    product("hub60", "桌伴 H6 · 六合一扩展坞", "hub", 219, ["4K / 60 Hz", "双 USB-A / 千兆网口", "100 W PD 输入 / 85 W PD 输出"], {"video":True,"resolution":"4K","refresh_hz":60,"usb_a":2,"ethernet":True,"pd_w":100,"pd_input_w":100,"pd_output_w":85,"pd_source_min_w":100,"input":"usb_c","output":"hdmi","video_cable_included":False,"pd_cable_included":False}, "视频线、100 W PD 充电器与 PD 线分别核对；仅按录入规格形成方案。"),
    product("hub30", "轻扩 H4 · 四合一扩展坞", "hub", 119, ["4K / 30 Hz", "双 USB-A", "65 W PD 输入 / 45 W PD 输出"], {"video":True,"resolution":"4K","refresh_hz":30,"usb_a":2,"ethernet":False,"pd_w":65,"pd_input_w":65,"pd_output_w":45,"pd_source_min_w":65,"input":"usb_c","output":"hdmi","video_cable_included":False,"pd_cable_included":False}),
    product("hubcompact", "便携 H3 · 紧凑扩展坞", "hub", 159, ["4K / 60 Hz", "单 USB-A", "65 W PD 输入 / 45 W PD 输出"], {"video":True,"resolution":"4K","refresh_hz":60,"usb_a":1,"ethernet":False,"pd_w":65,"pd_input_w":65,"pd_output_w":45,"pd_source_min_w":65,"input":"usb_c","output":"hdmi","video_cable_included":False,"pd_cable_included":False}),
    product("dockpro", "全能 D12 · 桌面扩展坞", "dock", 799, ["4K / 60 Hz", "四 USB-A / 千兆网口", "100 W PD 输入 / 85 W PD 输出"], {"video":True,"resolution":"4K","refresh_hz":60,"usb_a":4,"ethernet":True,"pd_w":100,"pd_input_w":100,"pd_output_w":85,"pd_source_min_w":100,"input":"usb_c","output":"hdmi","video_cable_included":False,"pd_cable_included":False}),
    product("laptopunknown", "我的另一台笔记本", "laptop", 0, ["USB-C 功能待确认", "无 HDMI 接口"], {"usb_c_video":None,"hdmi":False}),
]

BASE = dict(request="我的笔记本要连接一台 4K 60Hz 显示器，只连接显示器，预算 500 元。帮我挑合适的连接方案。", budget=500,
            owned=[{"id":pid,"status":"owned"} for pid in ("air14","screen27","keyboard","charger")],
            browsed=[{"id":pid} for pid in ("keyboard","hub30","dockpro")], answers={"use_case":"display_only"}, custom_products=[])


def scenarios():
    result=[]
    for sid,name,description in [
        ("connect","只连接显示器","从浏览记录之外找到合适线缆。"),
        ("enough","已有物品够用","已经有合适线缆，可以不用再买。"),
        ("clarify","接口需要确认","先核对 USB-C 是否支持视频输出。"),
        ("desk","桌面多设备连接","显示器、键鼠、网线和供电一起考虑。"),
    ]:
        state=deepcopy(BASE)
        if sid=="enough": state["owned"].append({"id":"cable60","status":"owned"})
        if sid=="clarify": state["owned"][0]["id"]="laptopunknown"
        if sid=="desk":
            state["request"]="要连接 4K 60Hz 显示器、有线键鼠、网线，还要给笔记本供电，预算 500 元。"
            state["answers"]["use_case"]="desk_setup"
        result.append(dict(id=sid,name=name,description=description,state=state))
    return result
