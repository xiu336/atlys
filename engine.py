"""Transparent requirements, exclusions and ranking; no fabricated model work."""
from __future__ import annotations
from copy import deepcopy
import math
import re
from urllib.parse import urlsplit
from catalog import CATALOG, BASE, scenarios

KINDS={"laptop","monitor","keyboard","charger","cable","hub","dock","other"}
STATUSES={"owned","ordered","returned","gifted","unknown"}
RESOLUTION_LEVELS={"1080p":1,"4K":2,"8K":3}


def _requested_resolution(text, fallback=None):
    """Return the unique requested resolution, or flag conflicting mentions."""
    mentions=[]
    pattern=re.compile(r"(?<![a-z0-9])(?:1080p?|4k|8k)(?![a-z0-9])",re.I)
    for match in pattern.finditer(text):
        value="1080p" if match.group(0).lower().startswith("1080") else match.group(0).upper()
        before=text[max(0,match.start()-18):match.start()]
        after=text[match.end():match.end()+12]
        # A lower resolution can be explicitly accepted as sufficient (for
        # example, "4K不是必须，1080p就可以").  Treat the rejected
        # higher target as a non-requirement and keep the accepted value.
        if re.search(r"(?:不是|并非|不需要|无需|不要|不支持|低于|达不到)\s*$",before) or re.match(
            r"\s*(?:不行|不需要|并非|不(?:是)?(?:必须|必需|强制)|不是(?:硬性要求|硬要求|强制要求)|不必|无需|不用|不要|没必要|不一定(?:要|需要)|不强求)",
            after,
        ):
            continue
        explicit=bool(re.search(r"(?:需要|要求|目标|想要|希望|至少|达到|连接(?:一台|这个|该)?)[^，。；;]{0,12}$",before))
        # Phrases such as "1080p就可以/也可以/即可" explicitly state
        # that this resolution is sufficient.  This does not override a
        # separate explicit target (which remains a conflict).
        accepted=bool(re.match(r"\s*(?:就可以|也可以|即可|够用|可以了|都行|就够了)", after))
        explicit = explicit or accepted
        capability=bool(
            re.search(r"(?:只(?:能)?|最高|上限|最多|不超过|限制|仅支持|无法达到)\s*$",before)
            or re.search(r"^\s*(?:输出上限|输出能力上限|最高|上限)",after)
            or (re.search(r"(?:电脑|笔记本|主机)",before) and re.search(r"(?:只(?:能)?|最高|上限|不超过|输出|支持)",before) and not explicit)
        )
        if capability:
            continue
        mentions.append((value,explicit,accepted))
    if not mentions:
        return fallback,False
    # A concrete display target (e.g. "连接4K屏") wins over a later
    # capability/acceptance phrase ("1080p也可以").  The latter is only
    # used as the target when no stronger target was stated.
    target_values={value for value,is_explicit,accepted in mentions if is_explicit and not accepted}
    explicit_values={value for value,is_explicit,accepted in mentions if is_explicit}
    all_values={value for value,_,_ in mentions}
    if target_values:
        if len(target_values)>1:
            return fallback,True
        return next(iter(target_values)),False
    if len(explicit_values)>1 or len(all_values)>1:
        return fallback,True
    return next(iter(explicit_values or all_values)),False


def _stated_host_resolution_limit(text):
    """Return the strictest explicit host video-output resolution cap."""
    if not isinstance(text,str):
        return None
    levels=RESOLUTION_LEVELS
    host_pattern=re.compile(r"(?:电脑|笔记本(?:电脑)?|主机|本机)")
    # Match a capability phrase directly attached to the resolution. Keeping
    # the phrase local prevents "电脑只能输出 1080p，但目标是 4K" from
    # treating the 4K target as another host limit.
    cap_pattern=re.compile(
        r"(?:只能(?:输出)?|仅支持(?:输出)?|只支持(?:输出)?|最高(?:支持|输出)?|"
        r"(?:输出)?(?:分辨率)?上限(?:为|是)?|最大分辨率(?:为|是)?|"
        r"仅能(?:输出)?|分辨率(?:为|是)?)\s*"
        r"(?P<resolution>1080p?|4k|8k)(?![a-z0-9])",
        re.I,
    )
    limits=[]
    for sentence in re.split(r"[。；;！？!?\n]",text.lower()):
        for match in cap_pattern.finditer(sentence):
            # The host term must belong to the same sentence and precede the
            # capability phrase; display/target resolutions after a comma are
            # therefore not mistaken for host limits.
            if not host_pattern.search(sentence[:match.start()]):
                continue
            value="1080p" if match.group("resolution").lower().startswith("1080") else match.group("resolution").upper()
            if value in levels:
                limits.append(value)
    return min(limits,key=levels.get) if limits else None


def _number(value, label, maximum=1000000):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not 0<=value<=maximum:
        raise ValueError(f"{label}须为 0–{maximum:g} 之间的有效数字。")
    return value


def normalize_state(state):
    if not isinstance(state,dict): raise ValueError("购物记录应为 JSON 对象。")
    request=state.get("request","")
    if not isinstance(request,str) or not request.strip() or len(request)>2000: raise ValueError("请填写 1–2000 字的本次需求。")
    result=dict(request=request.strip(),budget=_number(state.get("budget"),"预算"),owned=[],browsed=[],answers={},custom_products=[])
    customs=state.get("custom_products",[])
    if not isinstance(customs,list) or len(customs)>30: raise ValueError("主动录入商品最多 30 件。")
    known={p["id"] for p in CATALOG}
    for p in customs:
        if not isinstance(p,dict): raise ValueError("商品资料应为对象。")
        pid=p.get("id")
        if not isinstance(pid,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",pid) or pid in known: raise ValueError("商品编号无效或与已有编号重复。")
        name=p.get("name","")
        if not isinstance(name,str) or not 1<=len(name.strip())<=100: raise ValueError("商品名称须为 1–100 字。")
        kind=p.get("kind")
        if not isinstance(kind,str) or kind not in KINDS: raise ValueError("请选择有效商品类型；其他品类可记录为 other。")
        imported=p.get("import_source")=="order_screenshot"
        url=p.get("source_url","")
        if not isinstance(url,str) or len(url)>2048: raise ValueError("商品来源链接无效。")
        parts=urlsplit(url)
        if not (imported and not url) and (parts.scheme not in ("http","https") or not parts.hostname or parts.username or parts.password): raise ValueError("商品来源须为有效的 HTTP/HTTPS 链接。")
        f=p.get("features",{})
        if not isinstance(f,dict): raise ValueError("商品规格须为对象。")
        features={}
        for key in ("video","usb_c_video","hdmi","displayport","ethernet","video_cable_included","pd_cable_included"):
            if key in f:
                if f[key] is not None and not isinstance(f[key],bool): raise ValueError(f"规格 {key} 须为 true、false 或 null。")
                features[key]=f[key]
        for key in ("refresh_hz","usb_a","pd_w","power_required_w","pd_input_w","pd_output_w","pd_source_min_w","pd_cable_w"):
            if key in f and f[key] is not None: features[key]=_number(f[key],key,1000)
        for key,allowed in (("resolution",{"4K","1080p"}),("input",{"usb_c","hdmi","displayport"}),("output",{"usb_c","hdmi","displayport"})):
            if key in f and f[key] is not None:
                if not isinstance(f[key],str) or f[key] not in allowed: raise ValueError(f"规格 {key} 无效。")
                features[key]=f[key]
        specs=p.get("specs",[])
        if not isinstance(specs,list) or len(specs)>10 or not all(isinstance(s,str) and len(s)<=100 for s in specs): raise ValueError("规格说明须为最多 10 条短文字。")
        price_known=p.get("price_known",True)
        if not isinstance(price_known,bool): raise ValueError("价格确认状态须为 true 或 false。")
        item=dict(id=pid,name=name.strip(),kind=kind,category=str(p.get("category") or "用户录入")[:30],price=_number(p.get("price"),"商品价格"),description=str(p.get("description", "主动录入参数，需自行确认。"))[:300],specs=specs,features=features,consumable=False,source_url=url,source_label="订单截图导入 · 用户核对 · 规格待核实" if imported else "用户主动录入 · 参数待核实",observed_at="用户导入" if imported else "用户录入")
        if imported: item["import_source"]="order_screenshot"
        if not price_known: item["price_known"]=False; item["price"]=0
        result["custom_products"].append(item)
        known.add(pid)
    for key in ("owned","browsed"):
        rows=state.get(key,[])
        if not isinstance(rows,list) or len(rows)>60: raise ValueError("每类购物记录最多 60 件。")
        seen=set()
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get("id"),str) or row["id"] not in known: raise ValueError("记录中包含不存在的商品，请先录入商品资料。")
            if row["id"] in seen:
                if key=="owned": raise ValueError("同一商品存在重复购买状态记录，请先合并或修正状态。")
                continue
            seen.add(row["id"])
            note=row.get("note","")
            if not isinstance(note,str) or len(note)>300: raise ValueError("记录备注须为不超过 300 字的文字。")
            clean={"id":row["id"],"note":note}
            if key=="owned":
                status=row.get("status","owned")
                if not isinstance(status,str) or status not in STATUSES: raise ValueError("请选择有效的购买状态。")
                clean["status"]=status
            result[key].append(clean)
    answers=state.get("answers",{})
    if not isinstance(answers,dict): raise ValueError("澄清回答须为对象。")
    for key,allowed in (("use_case",{"display_only","desk_setup","unknown"}),("laptop_video",{"yes","no"}),("laptop_hdmi",{"yes","no"})):
        if key in answers:
            if not isinstance(answers[key],str) or answers[key] not in allowed: raise ValueError("澄清回答无效。")
            result["answers"][key]=answers[key]
    if "laptop_id" in answers:
        pid=answers["laptop_id"]
        candidates={p["id"]:p for p in get_catalog(result)}
        if not isinstance(pid,str) or pid not in candidates or candidates[pid]["kind"]!="laptop": raise ValueError("请选择记录中的有效笔记本。")
        result["answers"]["laptop_id"]=pid
    if answers.get("monitor_id") not in (None,""):
        pid=answers["monitor_id"]
        candidates={p["id"]:p for p in get_catalog(result)}
        active={r["id"] for r in result["owned"] if r["status"] in ("owned","ordered")}
        if not isinstance(pid,str) or pid not in active or candidates[pid]["kind"]!="monitor": raise ValueError("请选择已拥有或待收货的有效显示器。")
        result["answers"]["monitor_id"]=pid
    if answers.get("monitor_input") not in (None,""):
        value=answers["monitor_input"]
        if not isinstance(value,str) or value not in {"hdmi","displayport","usb_c"}: raise ValueError("请选择有效的显示器输入接口。")
        result["answers"]["monitor_input"]=value
    return result


def get_catalog(state=None):
    return deepcopy(CATALOG)+deepcopy((state or {}).get("custom_products",[]))


def bootstrap():
    return dict(catalog=get_catalog(),scenarios=scenarios(),state=deepcopy(BASE),meta=dict(name="买对",data_note="商品与价格为演示数据；京东入口为搜索链接，尚未接入账户或实时商品接口。"))


def _video_problems(features, needs):
    levels={"1080p":1,"4K":2,"8K":3}
    if (features.get("video") is not True or
        levels.get(features.get("resolution"),0)<levels.get(needs["resolution"],99) or
        (features.get("refresh_hz") or 0)<needs["refresh_hz"]):
        return [f"未确认支持所需 {needs['resolution']} / {needs['refresh_hz']:g} Hz"]
    return []


def _explicit_power(text):
    # User requirement text may establish demand; product names/spec prose never establish capability.
    targeted=re.findall(r"(?:笔记本(?:需要|需|要|额定|功率|供电)?|供电(?:需求|需要|至少|功率|要求)?)[^\d。；，,]{0,8}(\d+(?:\.\d+)?)\s*(?:w|瓦)",text)
    targeted+=re.findall(r"(\d+(?:\.\d+)?)\s*(?:w|瓦)\s*(?:供电|充电功率)",text)
    values=targeted or re.findall(r"(\d+(?:\.\d+)?)\s*(?:w\b|瓦)",text)
    unique={float(v) for v in values if 0<float(v)<=1000}
    return max(unique) if targeted and unique else (next(iter(unique)) if len(unique)==1 else None)


def _missing_accessory(text, item):
    modifiers=r"(?:(?:(?:可用的?|兼容的?|原装的?|合适的?|任何|一[个只台])|(?:usb[ -]?c|type[ -]?c|pd)|\d+(?:\.\d+)?\s*(?:w|瓦))\s*){0,6}"
    for match in re.finditer(r"(?:没有|没带|缺少)\s*"+modifiers+item,text):
        if not re.search(r"(?:不是|并非|并不是|不代表|不|未必)\s*$",text[max(0,match.start()-8):match.start()]):
            return True
    return False


def analyze(state, model_requirements=None):
    state=normalize_state(state)
    products=get_catalog(state); byid={p["id"]:p for p in products}
    active={r["id"]:r["status"] for r in state["owned"] if r["status"] in ("owned","ordered")}
    browsed={r["id"] for r in state["browsed"]}
    text=state["request"].lower(); answers=state["answers"]
    negative_pattern=r"(?:不需要|不用|无需|不要|不接|不连)\s*(?:有线)?(?:键鼠|键盘|网线|网口|供电)(?:[、和及与,， ]+(?:有线)?(?:键鼠|键盘|网线|网口|供电))*"
    negative_parts=re.findall(negative_pattern,text)
    denied={key:any(re.search(words,part) for part in negative_parts) for key,words in (("usb_a","键鼠|键盘"),("ethernet","网线|网口"),("pd_w","供电"))}
    positive=re.sub(negative_pattern,"",text)
    desk=any(word in positive for word in ("键鼠","有线键盘","网线","网口","供电"))
    case="desk_setup" if desk else answers.get("use_case","unknown")
    if not desk and any(word in text for word in ("只连接","只接","仅连接")): case="display_only"
    if case=="unknown" and any(word in text for word in ("显示器","投屏","视频线")): case="display_only"
    if model_requirements is not None:
        if not isinstance(model_requirements,dict) or set(model_requirements)!={"use_case","needs","basis"}:
            raise ValueError("模型需求须包含 use_case、needs 和用户原话 basis。")
        proposed_case=model_requirements["use_case"]; basis=model_requirements["basis"]
        if not isinstance(proposed_case,str) or proposed_case not in ("display_only","desk_setup","unknown"):
            raise ValueError("请选择有效的数码连接用途；其他需求应先澄清。")
        if not isinstance(basis,str) or not 1<=len(basis.strip())<=300 or basis.strip() not in state["request"]:
            raise ValueError("需求依据必须引用当前用户问题中的原话。")
        locked=desk or answers.get("use_case") in ("display_only","desk_setup") or any(word in text for word in ("只连接","只接","仅连接"))
        if locked and proposed_case not in (case,"unknown"):
            raise ValueError("模型不能覆盖用户已明确选择的用途。")
        if not locked and proposed_case!="unknown": case=proposed_case
    laptops=[byid[pid] for pid in active if byid[pid]["kind"]=="laptop" and active[pid]=="owned"]
    monitors=[byid[pid] for pid in active if byid[pid]["kind"]=="monitor"]
    laptop=next((p for p in laptops if p["id"]==answers.get("laptop_id")),None) if "laptop_id" in answers else (laptops[0] if len(laptops)==1 else None)
    monitor=next((p for p in monitors if p["id"]==answers.get("monitor_id")),None) if "monitor_id" in answers else (monitors[0] if len(monitors)==1 else None)
    screen=monitor["features"] if monitor else {}
    resolution,resolution_conflict=_requested_resolution(text,screen.get("resolution"))
    hz=re.search(r"(\d{1,3})\s*(?:hz|赫兹)",text)
    refresh=int(hz.group(1)) if hz else screen.get("refresh_hz")
    named=any(w in positive for w in ("键鼠","有线键盘","网线","网口","供电"))
    full=case=="desk_setup" and not named
    power_needed=(full or (case=="desk_setup" and "供电" in positive)) and not denied["pd_w"]
    recorded_power=laptop["features"].get("power_required_w") if laptop else None
    explicit_power=_explicit_power(positive) if power_needed else None
    confirmed_power=max([v for v in (recorded_power,explicit_power) if v is not None and v>0],default=None)
    needs=dict(display=True,resolution=resolution,refresh_hz=refresh,
               usb_a=2 if (full or (case=="desk_setup" and any(w in positive for w in ("键鼠","有线键盘")))) and not denied["usb_a"] else 0,
               ethernet=(full or (case=="desk_setup" and any(w in positive for w in ("网线","网口")))) and not denied["ethernet"],
               pd_w=confirmed_power if power_needed else 0)
    if model_requirements is not None:
        proposed=model_requirements["needs"]
        if not isinstance(proposed,dict) or set(proposed)-{"resolution","refresh_hz","usb_a","ethernet","pd_w"}:
            raise ValueError("需求包含未支持的字段；预算和设备能力由已确认资料决定。")
        for key in ("refresh_hz","usb_a","pd_w"):
            if key in proposed:
                value=_number(proposed[key],key,1000)
                if value<(needs[key] or 0): raise ValueError("模型不能降低已明确或已核实的需求。")
                needs[key]=value
                if key=="pd_w" and value>0: power_needed=True
        if "resolution" in proposed:
            levels={"1080p":1,"4K":2,"8K":3}; value=proposed["resolution"]
            if not isinstance(value,str) or value not in levels or levels[value]<levels.get(needs["resolution"],0): raise ValueError("模型不能降低已明确或已核实的分辨率需求。")
            needs["resolution"]=value
        if "ethernet" in proposed:
            value=proposed["ethernet"]
            if not isinstance(value,bool) or (needs["ethernet"] and not value): raise ValueError("模型不能删除已明确的网口需求。")
            needs["ethernet"]=value
        for key in denied:
            if needs[key] and denied[key]:
                raise ValueError("模型不能新增用户明确不需要的接口需求。")
    report=dict(status="ready",summary="",plan=None,recommendation=dict(action="wait",title="",explanation="",product_ids=[],plan=None),intent=dict(budget=state["budget"],use_case=case,needs=needs),questions=[],ranked=[],excluded=[],owned_options=[],trace=[],metrics=dict(owned_count=len(active),browsed_count=len(browsed),candidate_count=0,excluded_count=0,novel_count=0),data_source="demo",mode="demo")
    if model_requirements is not None: report["intent"]["model_basis"]=model_requirements["basis"].strip()
    def trace(tool,label,summary,detail=None):
        report["trace"].append(dict(tool=tool,label=label,status="done",summary=summary,detail=detail or {}))
    def pause(summary,title,question=None,status="clarify"):
        report["status"]=status; report["summary"]=summary
        report["recommendation"].update(title=title,explanation=summary)
        report["questions"]=[question] if question else []
        return report
    trace("read_records","读取购物记录",f"{len(active)} 件已拥有/待收货，{len(browsed)} 件浏览商品。",{"active_statuses":active})
    trace("parse_requirements","整理本次需求",f"预算 ¥{state['budget']:g}；需求：{'桌面多设备连接' if case=='desk_setup' else '连接显示器'}。",needs)
    if resolution_conflict:
        return pause("需求中出现多个可能的目标分辨率，且无法确定哪些是目标、哪些是设备限制。为避免降低目标或误判可行性，请明确本次目标分辨率。","先确认目标分辨率",dict(id="resolution",label="这次希望显示器以什么分辨率运行？请在需求中明确写出目标，例如“目标 4K”，再重新核对。",options=[]))
    if re.search(r"双屏|多屏|(?:两|2|多)台显示器|多个显示器|两块屏幕",text):
        trace("check_scope","检查可核验范围","资料只支持单屏方案。")
        return pause("这版资料只核验单屏连接，无法确认多屏方案。","多屏方案需要另行核验",status="no_match")
    if case=="unknown":
        return pause("先确认这次要完成什么，避免根据浏览记录猜测。","先明确用途",dict(id="use_case",label="这次需要哪种连接方案？",options=[dict(value="display_only",label="只连接显示器"),dict(value="desk_setup",label="显示器、键鼠、网线与供电")]))
    if laptop is None:
        summary="记录中有多台笔记本，先确认这次使用哪一台。" if laptops else "先录入并选择本次已拥有的笔记本，才能核对连接链路。"
        return pause(summary,"先选择本次设备",dict(id="laptop_id",label="这次要给哪台笔记本连接显示器？",options=[dict(value=p["id"],label=p["name"]) for p in laptops]))
    if monitor is None:
        summary="记录中有多台显示器，先选择本次单屏连接的目标。" if monitors else "先录入已拥有或待收货的显示器，才能核对输入接口。"
        return pause(summary,"先选择本次显示器",dict(id="monitor_id",label="这次要连接哪台显示器？",options=[dict(value=p["id"],label=p["name"]) for p in monitors]))
    report["intent"].update(laptop_id=laptop["id"],monitor_id=monitor["id"])
    ports={"usb_c":"usb_c_video","hdmi":"hdmi","displayport":"displayport"}
    labels={"usb_c":"USB-C","hdmi":"HDMI","displayport":"DisplayPort"}
    source={port:laptop["features"].get(key) for port,key in ports.items()}
    if source["usb_c"] is None and "laptop_video" in answers: source["usb_c"]=answers["laptop_video"]=="yes"
    if source["hdmi"] is None and "laptop_hdmi" in answers: source["hdmi"]=answers["laptop_hdmi"]=="yes"
    # Keep the existing USB-C/HDMI clarifications while also recognizing explicit DP output.
    if not any(v is True for v in source.values()) and (source["usb_c"] is None or source["hdmi"] is None):
        if source["usb_c"] is None:
            question=dict(id="laptop_video",label="你的电脑 USB-C 支持视频输出（DP Alt Mode/雷电）吗？",options=[dict(value="yes",label="已确认支持"),dict(value="no",label="已确认不支持")])
            summary="USB-C 接口外形相同，功能可能不同；先确认视频输出能力。"
        else:
            question=dict(id="laptop_hdmi",label="你的电脑有可用于视频输出的 HDMI 接口吗？",options=[dict(value="yes",label="已确认有 HDMI 视频输出"),dict(value="no",label="已确认没有 HDMI 视频输出")])
            summary="USB-C 视频输出已确认不可用，电脑的 HDMI 视频输出接口仍未知。"
        trace("check_input","检查设备接口","视频输出能力未确认，暂停推荐。")
        return pause(summary,"先核对电脑接口",question)
    selected_input=answers.get("monitor_input")
    if selected_input:
        if screen.get(ports[selected_input]) is False:
            return pause(f"所选显示器已明确不支持 {labels[selected_input]} 输入，请修正本次输入选择或设备资料。","显示器接口不匹配",status="no_match")
        target_ports={selected_input}
    else:
        target_ports={port for port,key in ports.items() if screen.get(key) is True}
    if not target_ports:
        possible=[port for port,key in ports.items() if screen.get(key) is not False]
        if not possible: return pause("所选显示器没有已确认可用的受支持输入接口。","显示器接口不匹配",status="no_match")
        return pause("显示器输入接口尚未确认，先选择这次实际使用的接口。","先核对显示器输入",dict(id="monitor_input",label="这台显示器本次使用哪个输入接口？",options=[dict(value=p,label=labels[p]) for p in possible]))
    report["intent"]["monitor_input"]=selected_input or (next(iter(target_ports)) if len(target_ports)==1 else None)
    trace("check_input","核对端到端接口",f"已选择 {laptop['name']} → {monitor['name']}；显示器确认输入：{' / '.join(labels[p] for p in sorted(target_ports))}。",{"source_ports":source,"monitor_inputs":sorted(target_ports)})
    levels={"1080p":1,"4K":2,"8K":3}
    if screen.get("resolution") not in levels or not (screen.get("refresh_hz") or 0)>0:
        return pause("显示器可支持的分辨率或刷新率尚未确认，不能默认按 4K / 60 Hz 匹配。","先补充显示器视频规格",dict(id="monitor_specs",label="请在本次显示器资料中填写可支持的分辨率和刷新率，再重新检查。",options=[]))
    if levels[screen["resolution"]]<levels[needs["resolution"]] or screen["refresh_hz"]<needs["refresh_hz"]:
        return pause(f"显示器录入上限 {screen['resolution']} / {screen['refresh_hz']:g} Hz 低于本次要求 {needs['resolution']} / {needs['refresh_hz']:g} Hz；更换连接配件无法补足显示器能力。","显示器规格不满足需求",status="no_match")
    host=laptop["features"]
    stated_host_resolution=_stated_host_resolution_limit(text)
    host_resolution=host.get("resolution") if host.get("resolution") in levels else None
    if stated_host_resolution in levels and (host_resolution is None or levels[stated_host_resolution]<levels[host_resolution]):
        host_resolution=stated_host_resolution
    if ((host_resolution in levels and levels[host_resolution]<levels[needs["resolution"]]) or
        (host.get("refresh_hz") is not None and host["refresh_hz"]<needs["refresh_hz"])):
        return pause("笔记本已录入的视频输出上限低于本次分辨率或刷新率要求；更换连接配件无法补足主机输出能力。","笔记本视频输出上限不足",status="no_match")
    if power_needed and confirmed_power is None:
        needs["pd_w"]=None
        return pause("笔记本所需供电功率未知，不能默认按 65 W 核验供电方案。","先确认笔记本供电需求",dict(id="power_required_w",label="请在本次笔记本资料中填写额定所需功率，或在需求中明确供电 W。",options=[]))
    if power_needed:
        needs["pd_w"]=max(confirmed_power,needs["pd_w"] or 0)
        if host.get("pd_input_w") is not None and host["pd_input_w"]<needs["pd_w"]:
            return pause(f"笔记本已录入的 PD 接收上限 {host['pd_input_w']:g} W 低于本次供电需求 {needs['pd_w']:g} W，无法通过此 PD 方案满足供电。","笔记本 PD 接收能力不足",status="no_match")
        missing_charger=_missing_accessory(text,r"充电器")
        missing_pd=_missing_accessory(text,r"(?:(?:pd|usb[ -]?c|type[ -]?c)\s*(?:pd\s*)?(?:供电|充电|电源)?|供电|充电|电源)线")
        conflicts=[byid[pid]["name"] for pid in active if (missing_charger and byid[pid]["kind"]=="charger") or (missing_pd and byid[pid]["kind"]=="cable" and (byid[pid]["features"].get("pd_cable_w") or 0)>0)]
        if conflicts:
            return pause("需求中说明缺少配件，但购物记录仍标为已拥有/待收货："+"、".join(conflicts)+"。请先修正配件状态，避免误用。","先核对配件记录",dict(id="records_conflict",label="请修正对应配件的购买状态或需求中的缺少说明。",options=[]))
    def accessory_candidates(kind,predicate,used):
        matches=[p for p in products if p["id"] not in used and p["kind"]==kind and predicate(p["features"])]
        usable=[p for p in matches if p["id"] in active or p.get("price_known") is not False]
        usable.sort(key=lambda p:({"owned":0,"ordered":1}.get(active.get(p["id"]),2),p["price"] if p["id"] not in active else 0))
        return usable,any(p["id"] not in active and p.get("price_known") is False for p in matches)
    def accessory(kind,predicate,used):
        usable,unknown_price=accessory_candidates(kind,predicate,used)
        return (usable[0] if usable else None),unknown_price
    def build_plan(p):
        if p["kind"] not in ("cable","hub","dock"): return None,["与本次连接任务无关"]
        f=p["features"]; errors=[]
        if p["id"] not in active and p.get("price_known") is False: errors.append("商品价格未知，无法核对预算")
        incoming=f.get("input"); outgoing=f.get("output")
        if incoming not in ports: errors.append("输入接口资料不足，无法核对")
        elif source[incoming] is not True: errors.append(f"电脑 {labels[incoming]} 视频输出{'不支持' if source[incoming] is False else '尚未确认'}")
        if outgoing not in ports: errors.append("输出接口资料不足，无法核对显示器输入")
        elif outgoing not in target_ports: errors.append(f"输出 {labels[outgoing]} 与显示器本次已确认输入不匹配")
        errors+=_video_problems(f,needs)
        if (f.get("usb_a") or 0)<needs["usb_a"]: errors.append("USB-A 数量不足以连接有线键鼠")
        if needs["ethernet"] and f.get("ethernet") is not True: errors.append("没有已确认的网口")
        if power_needed:
            minimum=max(f.get("pd_source_min_w") or 0,f.get("pd_output_w") or 0)
            if incoming!="usb_c": errors.append("PD 回传供电需要已确认的 USB-C 主机连接，HDMI/DisplayPort 视频连接不能承载此供电路径")
            if (f.get("pd_output_w") or 0)<needs["pd_w"]: errors.append("PD 输出供电能力不足或未确认；PD 输入功率不代表输出功率")
            if not (f.get("pd_source_min_w") or 0)>0: errors.append("所需 PD 电源最低输出功率未确认")
            if f.get("pd_input_w") is not None and minimum>f["pd_input_w"]: errors.append("覆盖 PD 输出和最低源功率所需的电源功率超过已录入的 PD 输入上限")
        if errors: return None,errors
        components=[]; used=set(); steps=[]; checks=[]
        def add(item,role):
            status=active.get(item["id"],"buy")
            components.append(dict(id=item["id"],role=role,status=status,price=item["price"],additional_cost=item["price"] if status=="buy" else 0))
            used.add(item["id"])
        add(laptop,"host"); add(monitor,"monitor"); add(p,"primary")
        checks.append(f"主机 {labels[incoming]} 输出 → 主件 {labels[incoming]} 输入；主件 {labels[outgoing]} 输出 → 显示器确认输入")
        checks.append(f"视频主件录入规格不低于 {needs['resolution']} / {needs['refresh_hz']:g} Hz")
        checks.append(f"显示器录入上限 {screen['resolution']} / {screen['refresh_hz']:g} Hz 满足本次视频需求")
        if host_resolution in levels: checks.append(f"主机已核对的 {host_resolution} 视频输出上限满足分辨率要求")
        if host.get("refresh_hz") is not None: checks.append(f"主机已录入的 {host['refresh_hz']:g} Hz 视频输出上限满足刷新率要求")
        if p["kind"] in ("hub","dock"):
            steps.append(f"将 {laptop['name']} 的 {labels[incoming]} 视频输出连接至 {p['name']} 的主机输入。")
            if f.get("video_cable_included") is True:
                steps.append(f"用主件明确附带的视频线连接其 {labels[outgoing]} 输出和 {monitor['name']} 的对应输入。")
                checks.append("主件已明确包含视频线")
            else:
                video_cable,unknown_price=accessory("cable",lambda v:v.get("input")==outgoing and v.get("output")==outgoing and not _video_problems(v,needs),used)
                if not video_cable: return None,["缺少已确认兼容的视频连接线"+("；匹配配件价格未知" if unknown_price else "")]
                add(video_cable,"video_cable")
                steps.append(f"用 {video_cable['name']} 连接主件 {labels[outgoing]} 输出与 {monitor['name']} 的对应输入。")
                checks.append(f"独立视频线两端均为 {labels[outgoing]}，录入视频规格满足需求")
        else:
            steps.append(f"用 {p['name']} 将 {laptop['name']} 的 {labels[incoming]} 视频输出连接到 {monitor['name']} 的 {labels[outgoing]} 输入。")
        if needs["usb_a"]: steps.append(f"把有线键鼠接入主件的 {needs['usb_a']:g} 个 USB-A 接口。")
        if needs["ethernet"]: steps.append("将网线插入主件已确认的网口。")
        if power_needed:
            chargers,unknown_price=accessory_candidates("charger",lambda v:(v.get("pd_output_w") or 0)>=minimum,used)
            if not chargers: return None,[f"缺少 PD 输出至少 {minimum:g} W 的已确认充电器"+("；匹配电源价格未知" if unknown_price else "")]
            pd_cable,unknown_cable_price=accessory("cable",lambda v:v.get("input")=="usb_c" and v.get("output")=="usb_c" and (v.get("pd_cable_w") or 0)>=minimum,used)
            bundles=[]
            for candidate in chargers:
                included=next((item for item in (p,candidate) if item["features"].get("pd_cable_included") is True and (item["features"].get("pd_cable_w") or 0)>=minimum),None)
                cable=None if included is not None else pd_cable
                if included is None and cable is None: continue
                items=[candidate]+([cable] if cable is not None else [])
                key=(round(sum(item["price"] for item in items if item["id"] not in active),2),
                     sum(item["id"] not in active for item in items),
                     sum(active.get(item["id"])=="ordered" for item in items))
                bundles.append((key,candidate,cable,included))
            if not bundles: return None,[f"缺少额定功率至少 {minimum:g} W 的 USB-C PD 线"+("；匹配线缆价格未知" if unknown_cable_price else "")]
            _,charger,pd_cable,included=min(bundles,key=lambda bundle:bundle[0])
            add(charger,"pd_source")
            if included is not None:
                steps.append(f"用 {included['name']} 明确附带的 PD 线，将 {charger['name']} 连接到主件 PD 输入。")
                checks.append(f"{included['name']} 附带 PD 线额定功率 {included['features']['pd_cable_w']:g} W ≥ 电源需求 {minimum:g} W")
            else:
                add(pd_cable,"pd_cable")
                steps.append(f"用 {pd_cable['name']} 将 {charger['name']} 连接到主件 PD 输入。")
                checks.append(f"独立 PD 线额定功率 {pd_cable['features']['pd_cable_w']:g} W ≥ 电源需求 {minimum:g} W")
            checks.append(f"充电器 PD 输出 {charger['features']['pd_output_w']:g} W ≥ 主件电源需求 {minimum:g} W；主件 PD 输出 {f['pd_output_w']:g} W ≥ 笔记本需求 {needs['pd_w']:g} W")
            checks.append(f"电源需求 {minimum:g} W 覆盖主件 PD 输出 {f['pd_output_w']:g} W 与所录最低源功率 {f['pd_source_min_w']:g} W")
            if host.get("pd_input_w") is not None: checks.append(f"笔记本 PD 接收上限 {host['pd_input_w']:g} W ≥ 本次供电需求 {needs['pd_w']:g} W")
        total=round(sum(c["additional_cost"] for c in components),2)
        if total>state["budget"]: return None,[f"完整方案新增支出 ¥{total:g}，超过预算 ¥{total-state['budget']:g}"]
        checks.append(f"完整方案新增支出 ¥{total:g} ≤ 预算 ¥{state['budget']:g}；已拥有/已下单组件不重复计费")
        limitations=["仅依据录入规格匹配，未核验真实型号资料；主机端实际输出上限、协议兼容与实际显示/供电效果仍需型号资料或实连核验。"]
        if power_needed and host.get("pd_input_w") is None: limitations.append("笔记本 USB-C PD 接收能力尚未录入，需核对实际型号能否通过本次 USB-C 连接接收所需供电。")
        waiting=[c["id"] for c in components if c["status"]=="ordered"]
        if waiting: limitations.append("方案包含待收货组件："+"、".join(byid[pid]["name"] for pid in waiting)+"；到齐后才能连接并核验实际效果。")
        plan=dict(primary_id=p["id"],components=components,purchase_ids=[c["id"] for c in components if c["status"]=="buy"],owned_ids=[c["id"] for c in components if c["status"]=="owned"],ordered_ids=waiting,total_cost=total,connection_steps=steps,checks=checks,limitations=limitations)
        return plan,[]
    choices=[]
    for p in products:
        plan,errors=build_plan(p)
        if plan is not None:
            extra=case=="display_only" and p["kind"]!="cable"
            score=round(100-25*plan["total_cost"]/max(state["budget"],1)-(8 if extra else 0),1)
            reasons=["按录入参数核对了主机输出、连接链路和显示器输入",f"视频规格达到所需 {needs['resolution']} / {needs['refresh_hz']:g} Hz",f"完整方案新增 ¥{plan['total_cost']:g}，在预算内"]
            if power_needed: reasons.append("已逐项核对 PD 输出、电源最低功率和 PD 线")
            if plan["ordered_ids"]: reasons.append("包含待收货组件，到齐后再连接核验")
            if p["id"] not in browsed: reasons.append("来自浏览记录之外的候选")
            row=dict(id=p["id"],price=p["price"],total_cost=plan["total_cost"],score=score,reasons=reasons,plan=plan,tradeoff="额外接口对本次单屏需求并非必需" if extra else ("依据录入规格形成整套方案，实际效果需核验" if power_needed else "仅解决本次视频连接需求"))
            if p["id"] in active:
                row["status"]=active[p["id"]]; report["owned_options"].append(row)
            else: report["ranked"].append(row)
            choices.append(row)
        if p["id"] in active:
            errors.insert(0,"主件已拥有，按完整方案检查是否仍需补购配件" if active[p["id"]]=="owned" else "主件已下单待收货，避免重复下单")
        if errors: report["excluded"].append(dict(id=p["id"],reasons=errors,code="owned" if p["id"] in active else "constraints"))
    report["ranked"].sort(key=lambda r:(-r["score"],r["total_cost"]))
    report["owned_options"].sort(key=lambda r:(bool(r["plan"]["purchase_ids"]),r["total_cost"],bool(r["plan"]["ordered_ids"]),-r["score"]))
    report["metrics"].update(candidate_count=len(report["ranked"]),excluded_count=len(report["excluded"]),novel_count=sum(r["id"] not in browsed for r in report["ranked"]))
    trace("check_owned","核对已有完整方案",f"发现 {len(report['owned_options'])} 个以已购主件为基础且在预算内的完整方案；是否补购由组件清单决定。")
    trace("filter_products","检查全部候选",f"{len(products)} 件资料中，{len(report['ranked'])} 个新主件完整方案通过录入规格与总预算检查。",{"excluded":report["excluded"]})
    if choices:
        choices.sort(key=lambda row:(bool(row["plan"]["purchase_ids"]),row["total_cost"],bool(row["plan"]["ordered_ids"]),-row["score"]))
        selected=choices[0]; p=byid[selected["id"]]; plan=selected["plan"]
        report["plan"]=plan; report["recommendation"]["plan"]=plan
        waiting="包含待收货组件，需到齐后再连接核验。" if plan["ordered_ids"] else "实际效果仍需型号资料或实连核验。"
        if plan["purchase_ids"]:
            report["summary"]=f"按录入规格，以 {p['name']} 组成的完整方案需补购 {len(plan['purchase_ids'])} 件，新增 ¥{plan['total_cost']:g}。{waiting}"
            action="buy"; title=p["name"]
        else:
            report["status"]="no_purchase"
            report["summary"]=("整套所需组件均已拥有或已下单，本次无需新增购买。" if plan["ordered_ids"] else "整套所需组件均已拥有，本次无需新增购买。")+waiting
            action="wait" if plan["ordered_ids"] else "use_owned"; title="等现有订单收货" if plan["ordered_ids"] else "这次，不用再买"
        report["recommendation"].update(action=action,title=title,explanation="；".join(selected["reasons"])+"。"+waiting,product_ids=[p["id"]])
    else:
        pause("当前资料中没有同时满足端到端接口、完整组件、已确认规格与总预算的方案。","暂时没有合适候选",status="no_match")
    trace("rank_choices","形成可核对的决策",report["summary"],{"action":report["recommendation"]["action"],"product_ids":report["recommendation"]["product_ids"],"plan":report["plan"]})
    return report
