# 买对 Demo 接口与数据约定

技术栈为 Flask + 原生 HTML/CSS/JavaScript，默认本机端口为 8031。

## API

- `GET /api/bootstrap`：`{catalog: Product[], scenarios: [{id,name,description,state}], state: State, meta: {name,data_note}}`。
- `POST /api/analyze`：请求 `{state: State, mode: "demo"|"model", model?: {base_url, model, api_key}, reviewer_model?: {base_url,model,api_key}}`；返回 Report。省略 reviewer_model 时，两个 Agent 使用同一连接、不同系统提示与独立质检上下文；指定时须为该服务提供自己的密钥。错误 `{error: string}` 和非 2xx 状态码。
- `POST /api/analyze/stream`：请求同上。返回 NDJSON，逐行 `{type:"progress",stage,label,summary,attempt,decision_step?:DecisionStep}`；stage 包含 advisor/reviewer/revision/complete/rules 及 plan/context/comparison/self_review。阶段意见来自实际 `record_decision_step` 调用；最终 `{type:"result",report:Report}` 或 `{type:"error",error:string}`。中间可出现 `{type:"heartbeat"}`。输入错误在流开始前返回 HTTP 400；上游错误在流内返回 error。进度来自实际执行节点，不展示隐藏推理。
- `POST /api/model/test`：请求 `{base_url, model, api_key}`，返回 `{ok: true, model, message}`；错误格式同上。按钮主动请求工具调用测试，不能验证图片支持。
- `POST /api/orders/extract`：请求 `{image_data_url,model:{base_url,model,api_key}}`，所有模型字段必须显式提供，不沿用环境配置。图片为 JPG/PNG/WebP 的 base64 data URL，解码最多 2 MB、单帧、最多 2000 万像素。路由请求体上限 3 MB，其余 API 仍为 512 KB。真实调用带 `image_url` 的 Chat Completions，不要求工具调用；返回 `{items:[{name,kind,status,price:number|null,source_url,specs:string[],thumbnail_bbox:[x,y,w,h]|null}],warnings:string[],summary,model_info:{calls,elapsed_seconds},image_size:{width,height}}`。小图坐标为整张输入图的归一化位置；最多 20 件。未识别价格为 null，未知状态为 unknown，未验证接口能力不产生 features；未知/个人字段及模型原始警告不透传。识别不保存图片或修改 State。
- `POST /api/records/validate`：请求 `{state:State}`，返回 `{state:State}` 的规范化结果，仅校验，不调用模型、不保存记录。
- `GET /api/health`：`{ok:true,name:"buyright",version:"0.4.0"}`。

## State

`{request: string, budget: number, owned: [{id,status,note?}], browsed: [{id,note?}], answers: {}, custom_products?: Product[]}`。

status 为 `owned`（已拥有）、`ordered`（已下单待收货）、`returned`（已退货）、`gifted`（送给别人）、`unknown`（状态待确认）。已拥有与待收货的耐用品去重；退货/赠送/待确认不自动当本人拥有。主动录入商品最多 30 件，owned/browsed 各最多 60 条。

`answers.use_case`: `display_only` / `desk_setup` / `unknown`；`answers.laptop_video`、`answers.laptop_hdmi`: `yes` / `no`；`answers.laptop_id` 为本次使用的笔记本编号，检查时仅采用已拥有的笔记本。`answers.monitor_id` 为本次已拥有或待收货的显示器编号；`answers.monitor_input`: `hdmi` / `displayport` / `usb_c`，表示用户明确确认使用的显示器输入。显示器选择与输入回答可用空串或 null 清除。澄清回答后保留 State，重新调用 analyze；切换电脑时清除之前的电脑接口回答，切换显示器时清除之前的显示器输入回答。

## Product

`{id,name,kind,category,price,price_known?:boolean,description,specs:string[],features:{},source_label,source_url,observed_at,consumable?:boolean,import_source?:"order_screenshot"}`。

kind: laptop / monitor / keyboard / charger / cable / hub / dock / other。其他品类可记录为 other，数码连接引擎仍只处理已实现的需求场景。
features 仅保留下列结构化参数；缺省或 null 代表未知，自由文字 specs 不能代替这些参数。

- 接口能力 `usb_c_video`、`hdmi`、`displayport`: `true|false|null`；对笔记本表示视频输出，对显示器表示视频输入。
- 连接产品：`video:true|false|null`，`input`、`output`: `usb_c|hdmi|displayport`；input 是电脑侧输入，output 是显示器侧输出。`resolution`: `4K|1080p`，`refresh_hz`、`usb_a` 为 0–1000 的有效数字；`ethernet:true|false|null`。
- 供电：电脑 `power_required_w`；扩展坞 `pd_input_w`（PD 输入上限）、`pd_output_w`（向电脑输出）、`pd_source_min_w`（要实现所录输出所需的电源功率）；充电器 `pd_output_w`（PD 输出）；线材 `pd_cable_w`（PD 承载额定功率）。单位 W，数值范围 0–1000。旧 `pd_w` 可保存，不用于证明电脑实际获得的功率。
- `video_cable_included`、`pd_cable_included`: `true|false|null`，表示明确是否附带所需线材；附带 PD 线仍须有 `pd_cable_w` 额定参数。不能把未知当作附带。

source_url 使用京东搜索链接或用户主动填写的商品链接，必须为不含账号密码的 HTTP/HTTPS 地址；仅 `import_source="order_screenshot"` 的商品允许留空。内置条目为明确标注的虚构演示商品、示例价格，不能声称实时抓取/已获京东授权。

`price_known` 默认 true；false 表示未知，规范化后的内部 price 为 0，界面显示“价格待确认”，不能作为免费商品或可购买预算证据。已确认拥有且接口满足要求的商品可不依赖原购买价复用。截图导入前端保存时固定 features={}，specs 仅是可核对文字。来源固定为“订单截图导入 · 用户核对 · 规格待核实”，不冒充平台校验。照片独立保存到浏览器 IndexedDB，不进入 State。

## Report

完整方案供电检查：主件电源最低需求为 max(pd_output_w, pd_source_min_w)；选用的充电器 PD 输出与 PD 线额定功率都必须覆盖该需求。主件 PD 输入上限、向电脑 PD 输出、笔记本接收上限彼此独立；若已录入的主机视频输出或供电接收上限不足，更换配件不能绕过该限制。USB-C 视频能力确认必须在用户原话中明确涉及 USB-C/Type-C/雷电视频输出或 DP Alt Mode；充电、数据传输或只有 USB-C 接口不足以证明视频输出。

`{status:"ready"|"clarify"|"no_purchase"|"no_match",summary,recommendation:{action:"buy"|"use_owned"|"wait",title,explanation,product_ids:string[],plan?:Plan},plan:Plan|null,intent:{budget,needs:{},use_case},questions:[{id,label,options:[{value,label}]}],ranked:[{id,score,reasons:string[],tradeoff,price,total_cost,plan:Plan}],excluded:[{id,reasons:string[],code}],trace:[{tool,label,status,summary,detail?}],metrics:{owned_count,browsed_count,candidate_count,excluded_count,novel_count},data_source:"demo",mode:"demo"|"model"}`。

ranked 保留可购买的主产品候选；当选中其中一项时，第一项为首选。已拥有主产品的补购方案可来自 owned_options。展示产品时按 id 在 catalog + custom_products 中查找。trace 是可核对的工具/规则执行记录，不展示或伪造模型隐藏思考。原型不代用户下单。

`Plan` 包含 `primary_id`、`components:[{id,role,status:"owned"|"ordered"|"buy",price:number|null,additional_cost:number}]`、`purchase_ids`、`owned_ids`、`ordered_ids`、`total_cost`、`connection_steps:string[]`、`checks:string[]`、`limitations:string[]`。components 包括电脑、显示器、主产品及实际所需配件；role 包括 host、monitor、primary、video_cable、pd_source、pd_cable。

`total_cost` 是本次全部新增支出，不是整套物品的历史购买价。owned/ordered 的 additional_cost 为 0；buy 按已知价格计费，价格未知的必需新购件不能组成可批准方案。row.price 保留主产品价格，row.total_cost 用于完整预算及排序。补购清单包括视频线、适配的 PD 充电器及 PD 线，附带与复用均须有明确参数；PD 输入和电脑所得输出分别检查。

`recommendation.product_ids` 至多一个，表示方案主产品；action=buy 时该主产品也可能已拥有，真正需要新增记录的是 Plan.purchase_ids。action=use_owned 仅适用于完整方案无需补购且没有待收货组件；引用待收货设备时显示尚不能立即使用。questions 中 `power_required_w`、`monitor_specs` 为无预设选项的资料补充提示，分别要求补充电脑需求功率、显示器分辨率与刷新率，不作为 answers 的数值字段保存；用户应更新对应商品的结构化参数后重新核对。结果仅表示所录参数通过当前已实现的检查，未覆盖协议版本、带宽、系统/固件和硬件实测。

模型模式额外返回：

- `advisor: {answer:string,evidence_ids:string[],selection_reason:string,follow_up_questions:[{question,why}]}`：模型通过 finish_decision 实际撰写的客户回答、最终取舍依据和最多3个具体问题，不由规则文案代替。
- `decision_steps: DecisionStep[]`，每步为 `{stage:"plan"|"context"|"comparison"|"self_review"|"revision",opinion,reasons:string[],evidence_ids:string[],unknowns:string[],next_step,attempt:1|2}`。这些是模型提交的公开意见，不是隐藏推理。计划和记录洞察可引用已读取记录，比较/复核/修订只能引用已查验商品。新搜索、查验、需求设定或检查使旧比较/自我复核失效；提交前必须更新。质检退回须 revision 后重新 self_review。
- `owned_options:[{id,status,price,total_cost,plan:Plan}]` 为已拥有/待收货主产品的完整方案，可能仍需补购物品。模型可选择通过条件的购买候选或已有主产品补购方案；必须查验最终所选完整方案组件并提供证据，改选时同步替换 plan 及整套成本。复用只能选择零新增支出且全部已到手的方案；wait 可主动暂缓而无需复述规则默认动作。模型提出问题时页面优先展示其问题，用户补充的文字追加到 request，预算保留，不自动请求模型。
- `set_shopping_requirements` 仅在模型工具循环使用，输入 `{use_case:"display_only"|"desk_setup"|"unknown",needs:{resolution?,refresh_hz?,usb_a?,ethernet?,pd_w?},basis}`；basis 必须是当前用户 request 中的原话。需求可补充自然表达，不能改预算、已购记录或设备能力，不能降低明确的最低条件或覆盖用户已选用途。成功后须重新 evaluate_choices；实际 intent 包含 model_basis。它不写入购物记录或修改原始 request。
- `apply_user_confirmation` 仅在本次模型循环解释用户明确补充的事实，输入 `{field:"laptop_video"|"laptop_hdmi"|"laptop_id",value,basis}`。basis 必须为当前 request 的原话；两种视频能力仅 yes/no，含不确定词或与值矛盾的引用拒绝；电脑须为已确认拥有的笔记本，多台电脑先选定对象。切换电脑时清除本次原设备的 USB-C 和 HDMI 视频确认。结果通过 intent.user_confirmations 保留来源，独立质检核对原话及上下文；不写入本地商品参数或原始 State。成功后须重新检查和更新意见。显示器选择与输入通过 State.answers 明确填写，不由该工具猜测。
- `quality: {status:"passed"|"rejected"|"error",summary,dimensions:[{id,label,score,reason}],issues:[{severity:"blocker"|"improvement",message,suggestion}],rounds:[{attempt,answer,verdict,summary,dimensions,issues}],revisions:number,reviewer_model:string}`。
- 四个维度为 relevance（回应需求）、constraints（预算/已购/兼容）、grounding（证据与不确定性）、actionability（下一步），评分 0–5。通过要求所有分数至少 4、无 blocker 且满足规则约束。
- 质检收到原始需求、商品证据、规则结果及待审回答，以独立模型请求调用 submit_quality_review。第一次未通过最多退回重写一次，重写再独立审查。模型主动 wait 时顶层与 recommendation 的 plan 均为空；最终未通过或质检服务失败时 `status:"review_failed"`，recommendation.action 为 wait，product_ids 为空，两处 plan 为空，ranked、owned_options 与 questions 清空。页面可以查看未通过草稿，但不得显示采纳/购买按钮。演示规则引用待收货设备的无补购方案可保留 plan 供核对，仍不允许采纳或宣称已可使用。
- `model_info` 保留总调用次数、工具数、模型、用量、耗时，新增 `agents:{advisor:{model,calls,tool_calls,usage},reviewer:{model,calls,tool_calls,usage}}`。仅展示服务返回的用量。
- 密钥仅在页面内存与当前请求期间使用，不写入记录、日志、执行详情或报告。演示模式不返回模拟的 Agent 质检。
- 模型流程保留180秒总时限，每稿最多12轮顾问请求、总计72次顾问工具调用；提交回答须为当轮最后一个工具且只提交一次。质检同时查看阶段意见和最终回答，自我复核不能替代独立质检。

## 工作分工

- 引擎负责 catalog.py、engine.py、test_engine.py：`bootstrap()`，`analyze(state)`，`normalize_state(state)`，`get_catalog(state)`。
- 页面负责 static/index.html、static/style.css、static/app.js、static/pricing.html 和 DESIGN.md。
- 当前升级：后端代理负责 agent_runtime.py/quality_agent.py；页面代理负责界面；验收代理负责真实 HTTP 模拟上游及测试；主代理负责 app.py、协议、启动入口、文档与集成。
