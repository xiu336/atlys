'use strict';
const $ = id => document.getElementById(id);
const STORAGE = 'buyright.records.v1';
const copy = value => JSON.parse(JSON.stringify(value));
const escapeHTML = value => String(value == null ? '' : value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = value => Number(value || 0).toLocaleString('zh-CN', {maximumFractionDigits:2});
let bootstrap, state, report, tab = 'owned', activeScene = 'connect', busy = false;
let modelConfig = {base_url:'', model:'', api_key:''};
let reviewerConfig = null, progressRows = [];
let catalogMap = new Map();
let customEditId = null, customSaving = false;

function cleanProduct(p) {
  const clean = {};
  for (const key of ['id','name','kind','category','price','price_known','description','specs','source_url','import_source']) if (key in p) clean[key] = p[key];
  clean.features = {};
  for (const key of ['video','usb_c_video','hdmi','displayport','ethernet','video_cable_included','pd_cable_included','refresh_hz','usb_a','pd_w','power_required_w','pd_input_w','pd_output_w','pd_source_min_w','pd_cable_w','resolution','input','output']) if (p.features && key in p.features) clean.features[key] = p.features[key];
  clean.source_label = p.import_source==='order_screenshot' ? '订单截图导入 · 用户核对 · 规格待核实' : '用户主动录入 · 参数待核实';
  clean.observed_at = p.import_source==='order_screenshot' ? '用户导入' : '用户录入';
  return clean;
}
function cleanState(s) {
  return {
    request:s.request, budget:s.budget,
    owned:(s.owned || []).map(r => ({id:r.id,status:r.status || 'owned',note:r.note || ''})),
    browsed:(s.browsed || []).map(r => ({id:r.id,note:r.note || ''})),
    answers:Object.fromEntries(Object.entries(s.answers || {}).filter(([key]) => ['use_case','laptop_video','laptop_hdmi','laptop_id','monitor_id','monitor_input'].includes(key))),
    custom_products:(s.custom_products || []).map(cleanProduct)
  };
}
function saveState() { try { localStorage.setItem(STORAGE, JSON.stringify(cleanState(state))); } catch (_) {} }
function rebuildCatalog() { catalogMap = new Map(bootstrap.catalog.concat(state.custom_products || []).map(p => [p.id,p])); }
function safeURL(url) {
  try { const u = new URL(url); return ['https:','http:'].includes(u.protocol) ? u.href : '#'; } catch (_) { return '#'; }
}
function showNotice(text, error = false) {
  $('notice').textContent = text;
  $('notice').className = 'notice' + (error ? ' error' : '');
  $('notice').hidden = !text;
}
function setBusy(value) {
  busy = value;
  for (const el of document.querySelectorAll('.scenarios button,.category-menu button,.records button,.records select,[data-image-edit],#request-input,#budget-input,#mode-select,#analyze-btn,#demo-experience,#model-open,#order-import-open')) el.disabled = value;
  $('analyze-btn').textContent = value ? '正在核对…' : '开始核对';
}
async function api(path, body) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 200000);
  try {
    const response = await fetch(path, body === undefined ? {signal:controller.signal} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:controller.signal});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || '请求未能完成。');
    return data;
  } catch (error) {
    if (error.name === 'AbortError') throw new Error('请求等待超时，请核对模型连接或稍后重试。');
    if (error instanceof TypeError) throw new Error('无法连接本地服务，请确认 run.bat 的服务窗口仍在运行。');
    throw error;
  } finally { clearTimeout(timer); }
}
async function analyzeStream(body) {
  const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),200000);
  let result, terminal=false;
  function consume(line) {
    if(!line.trim())return;
    const event=JSON.parse(line);
    if(event.type==='progress') {
      const index=progressRows.findIndex(row=>row.stage===event.stage && row.attempt===event.attempt);
      if(index<0)progressRows.push(event);else progressRows[index]=event;
      renderResult();
    } else if(event.type==='result') {result=event.report;terminal=true;}
    else if(event.type==='error')throw new Error(event.error || 'Agent 流程未完成。');
  }
  try {
    const response=await fetch('/api/analyze/stream',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:controller.signal});
    if(!response.ok) {const data=await response.json();throw new Error(data.error || '请求未能完成。');}
    const reader=response.body.getReader(), decoder=new TextDecoder();let buffer='';
    while(!terminal) {
      const {value,done}=await reader.read();
      buffer+=decoder.decode(value || new Uint8Array(),{stream:!done});
      let index;
      while((index=buffer.indexOf('\n'))>=0) {consume(buffer.slice(0,index));buffer=buffer.slice(index+1);}
      if(done){if(buffer.trim())consume(buffer);break;}
    }
    if(!terminal)throw new Error('连接已结束，未收到完整回答和质检结果。');
    await reader.cancel();return result;
  } catch(error) {
    if(error.name==='AbortError')throw new Error('双 Agent 等待超时，请检查模型连接后重试。');
    if(error instanceof TypeError)throw new Error('无法连接服务，请确认本地服务正在运行。');
    throw error;
  } finally {clearTimeout(timer);controller.abort();}
}
function icon(kind, large = false) {
  let paths;
  if (kind === 'laptop') paths = '<rect x="36" y="28" width="108" height="69" rx="5"/><path d="M27 105h126l-9 10H37z"/><path d="M71 104h38"/>';
  else if (kind === 'monitor') paths = '<rect x="28" y="23" width="124" height="79" rx="5"/><path d="M90 102v18M62 123h56"/>';
  else if (kind === 'keyboard') paths = '<rect x="24" y="48" width="132" height="55" rx="7"/><path d="M37 61h107M37 74h107M53 89h76"/>';
  else if (kind === 'charger') paths = '<rect x="48" y="44" width="76" height="62" rx="9"/><path d="M73 44V26M98 44V26M80 73h14M106 107c18 0 35 2 35 18"/>';
  else if (kind === 'hub' || kind === 'dock') paths = '<rect x="37" y="55" width="105" height="46" rx="10"/><path d="M52 75h17v8H52zM77 75h17v8H77zM110 72h17v13h-17zM37 74C5 74 11 29 42 29h47"/><rect x="88" y="22" width="27" height="14" rx="4"/>';
  else paths = '<path d="M45 36v18c0 28 92 16 92 44v7c0 23-27 27-36 8"/><rect x="31" y="14" width="28" height="24" rx="5"/><path d="M38 14V7h14v7"/><rect x="87" y="99" width="28" height="24" rx="5"/><path d="M94 123v8h14v-8"/>';
  return '<svg viewBox="0 0 180 140" width="' + (large ? '180' : '38') + '" height="' + (large ? '140' : '38') + '" fill="none" stroke="currentColor" stroke-width="' + (large ? '3' : '5') + '" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + paths + '</svg>';
}
function renderScenes() {
  const descriptions=['只连接一台显示器','先用好已经拥有的','参数未知，先问清楚','兼顾键鼠、网口与供电'];
  const kinds=['monitor','cable','laptop','hub'];
  $('scenarios').innerHTML = bootstrap.scenarios.map((s,i) => '<button class="scene' + (activeScene===s.id ? ' active' : '') + '" data-scene="' + escapeHTML(s.id) + '" title="' + escapeHTML(s.description) + '" aria-pressed="' + (activeScene===s.id) + '"><span class="scene-icon" aria-hidden="true">'+icon(kinds[i])+'</span><span class="scene-copy"><strong>'+escapeHTML(s.name)+'</strong><small>'+descriptions[i]+'</small></span><span class="scene-arrow" aria-hidden="true">↗</span></button>').join('');
}
function productPhoto(p, options = {}) {
  return window.ProductImages ? ProductImages.html(p,options) : '<div class="product-photo photo-placeholder">'+icon(p.kind,true)+'<span>商品图片待载入</span></div>';
}
function renderHero() {
  const el=$('hero-products'); if(!el || !bootstrap)return;
  const items=[['screen27','清晰视界'],['air14','轻盈随行'],['hub60','桌面连接']];
  el.innerHTML=items.map(([id,label],i)=>'<div class="hero-product hero-product-'+i+'">'+productPhoto(catalogMap.get(id),{large:true})+'<span class="hero-product-label">'+label+'</span></div>').join('');
}
function renderRecords() {
  rebuildCatalog();
  $('owned-count').textContent = state.owned.length;
  $('browsed-count').textContent = state.browsed.length;
  $('owned-tab').setAttribute('aria-selected',String(tab==='owned'));
  $('browsed-tab').setAttribute('aria-selected',String(tab==='browsed'));
  const statuses = [['owned','已拥有'],['ordered','已下单待收货'],['returned','已退货'],['gifted','送给别人'],['unknown','状态待确认']];
  $('records-list').innerHTML = state[tab].map(r => {
    const p=catalogMap.get(r.id);
    if (!p) return '';
    const status=tab==='owned' ? (statuses.find(([value])=>value===r.status)||statuses[0])[1] : '浏览过 · 待决定';
    return '<article class="record" data-product-id="'+escapeHTML(r.id)+'"><span class="record-badge '+(tab==='owned' && ['owned','ordered'].includes(r.status)?'owned':'')+'">'+escapeHTML(status)+'</span>'+productPhoto(p,{editable:true})+'<div class="record-content"><div class="record-name">' + escapeHTML(p.name) + '</div><p class="record-specs">'+escapeHTML((p.specs || []).slice(0,2).join(' · ') || (p.import_source==='order_screenshot'?'截图导入 · 规格待核实':''))+'</p><div class="record-price">'+(p.price_known===false?'价格待确认':'¥' + money(p.price)) + '<small>'+(p.price_known===false?'未识别为免费商品':p.import_source==='order_screenshot'?'截图 / 用户确认价':'示例 / 录入价')+'</small></div>' +
      (tab==='owned' ? '<label class="record-status">购买状态<select data-status="' + escapeHTML(r.id) + '" aria-label="' + escapeHTML(p.name) + '的购买状态">' + statuses.map(([value,label]) => '<option value="' + value + '"' + (r.status===value ? ' selected' : '') + '>' + label + '</option>').join('') + '</select></label>' : '<button class="button secondary mark-owned" data-mark-owned="'+escapeHTML(r.id)+'">记为已购</button>') +
      (state.custom_products.some(item=>item.id===r.id) ? '<button class="text-button" data-edit-product="'+escapeHTML(r.id)+'">补充 / 修改参数</button>' : '') +
      '</div><button class="remove-record" data-remove="' + escapeHTML(r.id) + '" aria-label="移除' + escapeHTML(p.name) + '">×</button></article>';
  }).join('') || '<p class="list-empty">还没有这类记录。可以添加商品或导入 JSON。</p>';
  $('record-select').innerHTML = Array.from(catalogMap.values()).filter(p=>!state[tab].some(r=>r.id===p.id)).map(p=>'<option value="' + escapeHTML(p.id) + '">' + escapeHTML(p.name) + '</option>').join('');
  $('add-record').disabled = busy || !$('record-select').value;
  if(busy)for(const el of $('records-list').querySelectorAll('button,select'))el.disabled=true;
}
function renderInputs() {
  $('request-input').value = state.request;
  $('budget-input').value = state.budget;
}
function invalidate(message='记录已更改，重新核对后会更新结论。') {
  report=null; progressRows=[];activeScene=''; saveState(); renderScenes(); renderResult(); showNotice(message);
}
function invalidateDevice(id, targetState=state, product=catalogMap.get(id)) {
  if ((product || {}).kind==='laptop') {
    delete targetState.answers.laptop_id; delete targetState.answers.laptop_video; delete targetState.answers.laptop_hdmi;
  }
  if ((product || {}).kind==='monitor' && (!targetState.answers.monitor_id || targetState.answers.monitor_id===id)) {
    delete targetState.answers.monitor_id; delete targetState.answers.monitor_input;
  }
}
function resultDetails() {
  const rows = report.excluded || [];
  const trace = report.trace || [];
  return '<details class="detail-panel panel" id="excluded-details"><summary>哪些商品没有推荐 <span>' + rows.length + ' 件 · 展开依据 ＋</span></summary>' +
    (rows.map(row=>'<div class="excluded-row"><strong>' + escapeHTML((catalogMap.get(row.id)||{}).name || row.id) + '</strong><p>' + row.reasons.map(escapeHTML).join('；') + '</p></div>').join('') || '<p class="list-empty">当前还没有进入商品筛选阶段。</p>') + '</details>' +
    '<details class="detail-panel panel" id="trace-details"><summary>' + (report.mode==='model' ? 'Agent 工具记录' : '决策执行记录') + '<span>' + trace.length + ' 步 · 实际执行 ＋</span></summary>' +
    trace.map((row,i)=>'<details class="trace-row"><summary>' + String(i+1).padStart(2,'0') + ' · ' + escapeHTML(row.label) + (row.status==='error' ? ' · 未通过' : ' · 完成') + '</summary><p>' + escapeHTML(row.summary) + '</p><pre>' + escapeHTML(JSON.stringify(row.detail || {},null,2)) + '</pre></details>').join('') + '</details>';
}
function progressView() {
  if(!progressRows.length)return '';
  return '<div class="agent-progress panel" role="status"><div class="agent-progress-title">' + (busy?'双 Agent 正在协作':'本次实际执行') + '</div>' + progressRows.map((row,i)=>'<div class="progress-step '+(busy && i===progressRows.length-1?'current':'')+'"><span class="progress-dot"></span><div><strong>'+escapeHTML(row.label)+'</strong><p>'+escapeHTML(row.summary)+'</p></div><small>第 '+escapeHTML(row.attempt || 1)+' 稿</small></div>').join('')+'</div>';
}
function usageLine(info) {
  if(!info)return '';
  const tokens=info.usage ? ' · '+Number(info.usage.prompt_tokens+info.usage.completion_tokens).toLocaleString('zh-CN')+' tokens' : ' · 服务未提供用量';
  return '<p class="agent-usage">'+escapeHTML(info.model)+' · '+Number(info.calls || 0)+' 次真实请求'+tokens+'</p>';
}
function agentAnswer() {
  if(!report.advisor)return '';
  const q=report.quality || {}, passed=q.status==='passed', agents=(report.model_info || {}).agents || {};
  return '<article class="agent-answer panel"><div class="agent-heading"><span class="agent-avatar">购</span><div><span class="agent-role">购物顾问的建议</span><h2>给你的回答</h2></div><span class="qa-verdict '+(passed?'passed':'rejected')+'">'+(passed?'✓ 质检已通过':'尚未通过 · 待审草稿')+'</span></div><div class="answer-text">'+escapeHTML(report.advisor.answer)+'</div>'+((report.advisor.evidence_ids || []).length ? '<div class="answer-evidence"><span>参考商品</span>'+report.advisor.evidence_ids.map(id=>'<span class="evidence-chip">'+escapeHTML((catalogMap.get(id)||{}).name || id)+'</span>').join('')+'</div>' : '')+usageLine(agents.advisor)+'</article>';
}
function qualityView() {
  const q=report.quality;if(!q)return '';
  const passed=q.status==='passed', agents=(report.model_info || {}).agents || {};
  const dims=(q.dimensions || []).map(d=>'<div class="quality-dimension"><div><strong>'+escapeHTML(d.label)+'</strong><span>'+Number(d.score)+'/5</span></div><div class="score-track"><span style="width:'+Math.max(0,Math.min(100,Number(d.score)*20))+'%"></span></div><p>'+escapeHTML(d.reason)+'</p></div>').join('');
  const issues=(q.issues || []).map(issue=>'<div class="quality-issue"><strong>'+(issue.severity==='blocker'?'需要解决':'可进一步改进')+' · '+escapeHTML(issue.message)+'</strong><p>'+escapeHTML(issue.suggestion)+'</p></div>').join('');
  const history=(q.rounds || []).map(round=>'<details class="review-round"><summary>第 '+Number(round.attempt)+' 稿 · '+({passed:'通过',rejected:'退回修改',error:'审查未完成'}[round.verdict] || '待审')+'</summary><p>'+escapeHTML(round.summary)+'</p><div class="draft-text">'+escapeHTML(round.answer)+'</div>'+(round.issues || []).map(issue=>'<p class="small-label">'+escapeHTML(issue.message)+' → '+escapeHTML(issue.suggestion)+'</p>').join('')+'</details>').join('');
  return '<article class="quality-panel panel '+(passed?'passed':'rejected')+'"><div class="agent-heading"><span class="agent-avatar quality-avatar">检</span><div><span class="agent-role">独立质检的第二意见</span><h2>这份建议，有帮助吗？</h2></div><span class="qa-verdict '+(passed?'passed':'rejected')+'">'+(passed?'通过':q.status==='error'?'质检未完成':'未通过')+'</span></div><p class="quality-summary">'+escapeHTML(q.summary)+'</p><div class="quality-dimensions">'+dims+'</div>'+issues+'<p class="qa-standard">四项均达到 4/5 且无阻断问题才通过'+(q.revisions?' · 已退回修改 '+Number(q.revisions)+' 次':'')+'</p>'+usageLine(agents.reviewer)+'<details class="review-history"><summary>查看回答与质检历史 · '+Number((q.rounds || []).length)+' 稿</summary>'+history+'</details></article>';
}
function reportApproved() {
  return !!report && (report.mode!=='model' || (report.quality && report.quality.status==='passed'));
}
function purchaseIds() {
  if (!reportApproved() || report.status!=='ready' || report.recommendation.action!=='buy') return [];
  const ids=report.plan ? report.plan.purchase_ids : (report.recommendation.action==='buy' ? report.recommendation.product_ids : []);
  return Array.isArray(ids) ? [...new Set(ids)].filter(id=>catalogMap.has(id) && !state.owned.some(row=>row.id===id && ['owned','ordered'].includes(row.status))) : [];
}
function planView(plan) {
  if (!plan || !reportApproved()) return '';
  const components=Array.isArray(plan.components) ? plan.components : [];
  const roles={host:'本次笔记本',monitor:'目标显示器',primary:'方案主件',video_cable:'视频线',pd_source:'PD 电源',pd_charger:'PD 电源',pd_cable:'PD 供电线'};
  const statuses={owned:'复用已有',ordered:'待收货',buy:'需补购'};
  const pending=components.some(row=>row.status==='ordered');
  const needed=Array.isArray(plan.purchase_ids) ? plan.purchase_ids.length : components.filter(row=>row.status==='buy').length;
  const rows=components.map(row=>{
    const p=catalogMap.get(row.id) || {name:row.id};
    const url=safeURL(p.source_url);
    const link=row.status==='buy' && report.recommendation.action!=='wait' && url!=='#' ? '<a class="component-link" href="'+escapeHTML(url)+'" target="_blank" rel="noopener noreferrer">查看来源 ↗</a>' : '';
    return '<li class="plan-component"><div><span class="component-role">'+escapeHTML(roles[row.role] || row.role || '配件')+'</span><strong>'+escapeHTML(p.name)+'</strong>'+link+'</div><span class="component-status '+escapeHTML(row.status)+'">'+escapeHTML(statuses[row.status] || '状态待确认')+'</span><span class="component-cost">新增 ¥'+money(row.additional_cost)+'</span></li>';
  }).join('');
  const list=(items,ordered=false)=>Array.isArray(items) && items.length ? '<'+(ordered?'ol':'ul')+'>'+items.map(item=>'<li>'+escapeHTML(item)+'</li>').join('')+'</'+(ordered?'ol':'ul')+'>' : '<p class="small-label">暂未提供逐项记录。</p>';
  const ids=purchaseIds();
  return '<section class="solution-plan panel" aria-label="完整连接方案"><div class="plan-heading"><div><h3>完整连接方案</h3><p>'+ (needed ? needed+' 件需补购'+(pending?' · 部分物品待收货':'') : pending?'已有订单待收货，无需重复购买':'复用已有物品，无需新增购买') +'</p></div><div class="plan-total"><small>整套新增支出</small><strong>¥'+money(plan.total_cost)+'</strong></div></div><ul class="plan-components">'+rows+'</ul><div class="plan-explanation"><div class="plan-steps"><h4>连接步骤</h4>'+list(plan.connection_steps,true)+'</div><div><h4>已按资料检查</h4>'+list(plan.checks)+'</div><div><h4>仍待实机核验</h4>'+list(plan.limitations && plan.limitations.length ? plan.limitations : ['实际连接、目标刷新率与供电稳定性仍需在设备上核验。'])+'</div></div><p class="plan-boundary">依据当前录入资料核对，结论仍需以实机表现为准。价格为虚构示例或用户录入价。</p>'+(ids.length ? '<div class="rec-actions"><button type="button" class="button primary" id="adopt-btn">把 '+ids.length+' 件补购项记入本地已购记录</button><span class="small-label">只更新本地记录，不会下单。</span></div>' : '')+'</section>';
}
function decisionSummary(plan) {
  const r=report.recommendation, action=r.action;
  let headline, amount='—', count='—', next='先补齐设备或需求信息，再重新核对。';
  if(report.status==='ready' && action==='buy' && reportApproved() && plan) {
    const ids=Array.isArray(plan.purchase_ids) ? plan.purchase_ids : [];
    headline=ids.length ? '建议补购 '+ids.length+' 件，组成完整连接方案' : '方案可复用现有物品';
    amount='¥'+money(plan.total_cost); count=String(ids.length)+' 件';
    next=ids.length ? '购买前核对真实型号、接口和在售价格。' : '按连接步骤接好设备，并在实机上确认显示效果。';
  } else if((action==='use_owned' || action==='no_purchase' || report.status==='no_purchase') && reportApproved()) {
    headline='暂不需要新增购买'; amount='¥0'; count='0 件'; next='按方案复用现有物品；如设备或需求变化，可重新核对。';
  } else {
    headline=r.title || '暂缓购买，先完成核对';
    if(report.status==='clarify') next='先回答下方问题或补充设备资料，再重新核对。';
    else if(report.status==='no_match') next='当前资料下没有可确认的兼容方案；先检查设备规格或调整需求。';
  }
  const modeNote=report.mode==='demo' ? '本地规则演示 · 虚构商品与价格' : '商品和价格依据录入资料，未实时核验库存或具体 SKU';
  return '<section class="decision-summary panel" aria-label="先看结论"><div class="decision-summary-head"><span>先看结论</span><span>'+escapeHTML(modeNote)+'</span></div><h2>'+escapeHTML(headline)+'</h2><div class="decision-summary-metrics"><div><small>整套新增支出</small><strong>'+escapeHTML(amount)+'</strong></div><div><small>需补购</small><strong>'+escapeHTML(count)+'</strong></div><div class="decision-next"><small>下一步</small><strong>'+escapeHTML(next)+'</strong></div></div><p>结论按当前录入资料核对；购买前请核验真实型号、接口参数与商家信息。</p></section>';
}
function renderResult() {
  $('storefront-intro').hidden=!!report || busy;
  if (!report) {
    const isModel=$('mode-select').value==='model';
    $('result-panel').innerHTML=progressView()+(busy?'':'<div class="shopping-hint"><span class="hint-icon" aria-hidden="true">'+(isModel?'✦':'◎')+'</span><p>'+(isModel?'让购物顾问看懂需求，再由独立质检复核建议。':'当前是本地规则演示，使用虚构数据，不调用大模型或质检 Agent。')+'</p><span>'+(isModel?(modelConfig.api_key?'模型已就绪 · 点击“开始核对”':'连接模型后开始核对，也可点击“免配置体验”'):'写好需求后，点击“开始核对”')+'</span></div>');
    return;
  }
  const r=report.recommendation, m=report.metrics, plan=reportApproved() ? report.plan : null;
  const approved=reportApproved();
  const top='<div class="result-topline"><strong>' + (report.mode==='model' ? (approved?'双 Agent · 真实回答与独立质检':'双 Agent · 回答尚未获通过') : '规则演示 · 未调用模型 / 质检 Agent') + '</strong><span>' + m.candidate_count + ' 件规则候选 / ' + m.novel_count + ' 件来自浏览之外</span></div>';
  let body='';
  if (report.status==='ready' && r.action==='buy' && approved) {
    const p=catalogMap.get(plan ? plan.primary_id : r.product_ids[0]);
    const choices=(report.ranked || []).concat((report.owned_options || []).filter(row=>row.plan));
    const ranked=choices.find(row=>row.id===p.id) || {};
    const primary=plan && (plan.components || []).find(row=>row.id===p.id);
    const primaryStatus=primary ? primary.status : 'buy';
    const tag=primaryStatus==='owned' ? '复用已有主件' : primaryStatus==='ordered' ? '主件待收货' : '本次需补购主件';
    const novel=primaryStatus==='buy' && !state.browsed.some(row=>row.id===p.id);
    const source=safeURL(p.source_url);
    const actions=(primaryStatus==='buy' && source!=='#' ? '<a class="button secondary" href="'+escapeHTML(source)+'" target="_blank" rel="noopener noreferrer">查看主件来源 ↗</a>' : '')+(!plan && purchaseIds().length ? '<button type="button" class="button primary" id="adopt-btn">记入本地已购记录</button><span class="small-label">只更新本地记录，不会下单。</span>' : '');
    body='<article class="recommendation panel"><div class="product-visual '+escapeHTML(p.kind)+'"><span class="product-visual-tag">'+tag+'</span>'+productPhoto(p,{large:true})+'</div><div class="rec-content"><div class="rec-kicker">连接方案主件 '+(novel ? '<span class="badge">浏览记录之外</span>' : '')+'</div><h2>'+escapeHTML(p.name)+'</h2><div class="rec-price">¥'+money(plan ? plan.total_cost : p.price)+' <small>'+(plan ? '整套新增支出' : '示例 / 录入价')+'</small></div><ul class="reasons">'+(ranked.reasons || [r.explanation]).map(reason=>'<li>'+escapeHTML(reason)+'</li>').join('')+'</ul><p class="small-label">'+escapeHTML(ranked.tradeoff)+'</p>'+(actions ? '<div class="rec-actions">'+actions+'</div>' : '')+'<p class="source-line">'+escapeHTML(p.source_label)+' · '+escapeHTML(p.observed_at)+'</p></div></article>'+planView(plan);
    const seen=new Set([p.id]);
    const alternatives=choices.filter(row=>{if(seen.has(row.id) || !catalogMap.has(row.id))return false;seen.add(row.id);return true;}).slice(0,2);
    if (alternatives.length) body+='<div class="section-heading"><h3>也通过检查的选择</h3><span>是备选，不是一起购买</span></div><div class="alternatives">' + alternatives.map(row=>{
      const item=catalogMap.get(row.id);
      const total=row.plan ? row.plan.total_cost : (row.total_cost==null ? item.price : row.total_cost);
      const pending=row.plan && (row.plan.ordered_ids || []).length;
      const url=safeURL(item.source_url);
      return '<article class="alternative panel">'+productPhoto(item,{large:true})+'<div class="alt-content"><div class="alt-heading"><h3>'+escapeHTML(item.name)+'</h3><strong>¥'+money(total)+'</strong></div><p class="alt-cost-label">'+(row.plan ? '整套新增支出'+(pending?' · 含待收货物品':'') : '示例 / 录入价')+'</p><p>'+escapeHTML((item.specs || []).join(' · '))+'</p><p>'+escapeHTML(row.tradeoff)+'</p>'+(url!=='#' ? '<a href="'+escapeHTML(url)+'" target="_blank" rel="noopener noreferrer">查看主件来源 ↗</a>' : '')+'</div></article>';
    }).join('') + '</div>';
  } else {
    const questions=(report.questions || []).map(q=>'<div class="question"><p>'+escapeHTML(q.label)+'</p><div class="question-actions">'+(q.options || []).map(o=>'<button type="button" class="button secondary" data-answer="'+escapeHTML(q.id)+'" data-value="'+escapeHTML(o.value)+'">'+escapeHTML(o.label)+'</button>').join('')+'</div></div>').join('');
    const pending=plan && (plan.ordered_ids || []).length;
    const title=pending && !(plan.purchase_ids || []).length ? '等已有订单收货后，再按方案连接' : r.title;
    body='<article class="outcome panel '+escapeHTML(report.status)+'"><div class="outcome-icon">'+(report.status==='no_purchase' ? pending?'⌛':'✓' : '?')+'</div><h2>'+escapeHTML(title)+'</h2><p>'+escapeHTML(r.explanation)+'</p>'+
      (approved && r.product_ids.length ? '<div class="owned-resolution">'+productPhoto(catalogMap.get(r.product_ids[0]) || {id:'unknown',kind:'unknown',name:'已有物品'})+'<span class="badge">'+escapeHTML((catalogMap.get(r.product_ids[0]) || {}).name || '')+'</span></div>' : '')+questions+'</article>'+planView(plan);
  }
  if (report.model_info) body+='<p class="source-line">合计 ' + report.model_info.calls + ' 次模型请求 / ' + report.model_info.tool_calls + ' 次工具调用 · ' + report.model_info.elapsed_seconds + ' 秒</p>';
  $('result-panel').innerHTML=top+decisionSummary(plan)+body+(report.advisor?'<div class="review-layout">'+agentAnswer()+qualityView()+'</div>':'')+(window.AgentJourney?AgentJourney.html(report):'')+resultDetails();
}
async function analyze() {
  if (busy) return;
  if (!$('request-form').reportValidity()) return;
  state.request=$('request-input').value; state.budget=Number($('budget-input').value);
  const mode=$('mode-select').value;
  if (mode==='model' && !(modelConfig.base_url && modelConfig.model && modelConfig.api_key)) {
    $('model-dialog').showModal(); showNotice('先填写模型连接；也可关闭弹窗，点击“免配置体验”运行本地规则。'); return;
  }
  report=null; progressRows=[]; saveState(); setBusy(true); renderResult();
  showNotice(mode==='model' ? '正在真实请求购物和质检模型。进度来自实际执行节点。' : '正在执行本地规则；本模式没有模型回答和质检。');
  try {
    report=await analyzeStream({state:cleanState(state),mode,model:mode==='model' ? modelConfig : undefined,reviewer_model:mode==='model' ? reviewerConfig : undefined});
    renderResult(); showNotice('');$('result-panel').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'instant':'smooth',block:'start'});
  } catch (error) { showNotice(error.message,true); renderResult(); }
  finally { setBusy(false);renderResult(); }
}
async function selectScene(id) {
  if (busy) return;
  state=cleanState(copy(bootstrap.scenarios.find(s=>s.id===id).state));
  activeScene=id; report=null;progressRows=[];renderScenes(); renderRecords(); renderInputs(); saveState();renderResult();showNotice('场景已载入。点击“开始核对”运行当前需求。');
}
function download(value,name) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
  const a=document.createElement('a'); a.href=url; a.download=name; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function showDialog(id) { $(id).showModal(); }
function renderCustomSpecLabels() {
  const kind=$('custom-kind').value;
  const labels=kind==='monitor' ? {'custom-video':'显示器 USB-C 视频输入','custom-hdmi':'显示器 HDMI 输入','custom-displayport':'显示器 DisplayPort 输入','custom-resolution':'显示器支持的分辨率'} : kind==='laptop' ? {'custom-video':'笔记本 USB-C 视频输出','custom-hdmi':'笔记本 HDMI 输出','custom-displayport':'笔记本 DisplayPort 输出','custom-resolution':'视频输出分辨率'} : {'custom-video':'USB-C 视频支持','custom-hdmi':'HDMI 接口','custom-displayport':'DisplayPort 接口','custom-resolution':'视频输出分辨率'};
  for(const [id,label] of Object.entries(labels)) document.querySelector('label[for="'+id+'"]').textContent=label;
}
const customFields={
  text:[['custom-input','input'],['custom-output','output'],['custom-resolution','resolution']],
  number:[['custom-refresh','refresh_hz'],['custom-usba','usb_a'],['custom-power-required','power_required_w'],['custom-pd-input','pd_input_w'],['custom-pd-output','pd_output_w'],['custom-pd-source-min','pd_source_min_w'],['custom-pd-cable-w','pd_cable_w']],
  boolean:[['custom-ethernet','ethernet'],['custom-video','usb_c_video'],['custom-hdmi','hdmi'],['custom-displayport','displayport'],['custom-video-cable','video_cable_included'],['custom-pd-cable','pd_cable_included']]
};
function openCustomProduct(id=null) {
  if(busy || customSaving)return;
  const product=id ? state.custom_products.find(p=>p.id===id) : null;
  if(id && !product)return;
  customEditId=product ? product.id : null;
  $('custom-form').reset();
  $('custom-status').textContent='';
  $('custom-dialog-title').textContent=product ? '补充 / 修改商品参数' : '录入一件商品';
  $('custom-submit').textContent=product ? '保存商品参数' : '录入到浏览记录';
  $('custom-price').required=!product || product.price_known!==false;
  $('custom-price').placeholder=product && product.price_known===false ? '未知，可留空' : '';
  $('custom-url').required=!(product && product.import_source==='order_screenshot');
  if(product) {
    $('custom-name').value=product.name;
    $('custom-kind').value=product.kind;
    $('custom-price').value=product.price_known===false ? '' : product.price;
    $('custom-url').value=product.source_url || '';
    for(const type of ['text','number','boolean'])for(const [field,key] of customFields[type]) {
      const value=(product.features || {})[key];
      $(field).value=value===undefined || value===null ? '' : type==='boolean' ? (value ? 'yes' : 'no') : value;
    }
  }
  renderCustomSpecLabels();
  showDialog('custom-dialog');
}
function customProductSpecs(features, previous=null) {
  const ports={usb_c:'USB-C',hdmi:'HDMI',displayport:'DisplayPort'};
  const groups=[
    ['连接方向',[['input','输入'],['output','输出']]],
    ['视频能力',[['video','视频'],['usb_c_video','USB-C 视频'],['hdmi','HDMI'],['displayport','DisplayPort']]],
    ['显示规格',[['resolution','分辨率'],['refresh_hz','刷新率']]],
    ['扩展接口',[['usb_a','USB-A'],['ethernet','网口']]],
    ['供电参数',[['power_required_w','设备所需'],['pd_w','PD 额定'],['pd_input_w','PD 输入'],['pd_output_w','PD 输出'],['pd_source_min_w','最低 PD 电源']]],
    ['随附与线缆',[['video_cable_included','附视频线'],['pd_cable_included','附 PD 线'],['pd_cable_w','PD 线额定']]]
  ];
  function valueText(key,value) {
    if(key==='input' || key==='output')return ports[value] || value;
    if(typeof value==='boolean')return value ? '是' : '否';
    if(key==='refresh_hz')return value+' Hz';
    if(key==='usb_a')return value+' 个';
    if(key.endsWith('_w'))return value+' W';
    return value;
  }
  const generated=groups.map(([title,fields])=>{
    const values=fields.filter(([key])=>features[key]!==undefined && features[key]!==null).map(([key,label])=>label+' '+valueText(key,features[key]));
    return values.length ? title+'：'+values.join('；') : null;
  }).filter(Boolean);
  const oldGenerated=new Set(previous ? customProductSpecs(previous.features || {}) : []);
  const evidence=previous ? (previous.specs || []).filter(spec=>!oldGenerated.has(spec)).slice(0,4) : [];
  return evidence.concat(generated);
}
function readModel() {
  return {base_url:$('model-base').value.trim(),model:$('model-name').value.trim(),api_key:$('model-key').value.trim()};
}
function readReviewer() {
  return $('reviewer-separate').checked ? {base_url:$('reviewer-base').value.trim(),model:$('reviewer-name').value.trim(),api_key:$('reviewer-key').value.trim()} : null;
}
function modelFieldsValid(c,role='购物 Agent') {
  if (!c.base_url || !c.model || !c.api_key) { $('model-status').textContent='请填写'+role+'的 API 地址、模型名和密钥。'; return false; }
  return true;
}
function attachEvents() {
  $('request-form').addEventListener('submit',e=>{e.preventDefault(); analyze();});
  $('demo-experience').addEventListener('click',()=>{if(busy)return;$('mode-select').value='demo';report=null;progressRows=[];renderResult();analyze();});
  $('scenarios').addEventListener('click',e=>{const button=e.target.closest('[data-scene]'); if(button) selectScene(button.dataset.scene);});
  $('storefront-intro').addEventListener('click',e=>{const button=e.target.closest('[data-category-scene]');if(button){selectScene(button.dataset.categoryScene);$('request-input').focus();}});
  document.addEventListener('click',e=>{const button=e.target.closest('[data-image-edit]');if(button && !busy && window.ProductImages)ProductImages.choose(button.dataset.imageEdit);});
  window.addEventListener('product-image-updated',e=>{renderRecords();renderHero();renderResult();if(!e.detail.restored)showNotice('商品照片已保存在当前浏览器。刷新页面仍可查看。');});
  window.addEventListener('product-image-error',e=>showNotice(e.detail.message,true));
  for (const key of ['request-input','budget-input']) $(key).addEventListener('input',()=>{state.request=$('request-input').value; state.budget=$('budget-input').value==='' ? null : Number($('budget-input').value); if(key==='request-input') state.answers={}; invalidate('需求或预算已改变，点击“开始核对”重新核对。');});
  $('owned-tab').addEventListener('click',()=>{tab='owned';renderRecords();});
  $('browsed-tab').addEventListener('click',()=>{tab='browsed';renderRecords();});
  $('records-list').addEventListener('change',e=>{if(e.target.dataset.status){state.owned.find(r=>r.id===e.target.dataset.status).status=e.target.value;invalidateDevice(e.target.dataset.status);invalidate();renderRecords();}});
  $('records-list').addEventListener('click',e=>{if(busy)return;const edit=e.target.closest('[data-edit-product]');if(edit){openCustomProduct(edit.dataset.editProduct);return;}const button=e.target.closest('[data-remove]');if(button){if(tab==='owned')invalidateDevice(button.dataset.remove);state[tab]=state[tab].filter(r=>r.id!==button.dataset.remove);invalidate();renderRecords();}const mark=e.target.closest('[data-mark-owned]');if(mark){const id=mark.dataset.markOwned,owned=state.owned.find(r=>r.id===id);if(owned)owned.status='owned';else state.owned.push({id,status:'owned'});invalidateDevice(id);tab='owned';invalidate('已记为已购，点击“开始核对”核对更新后的清单。');renderRecords();}});
  $('add-record').addEventListener('click',()=>{const id=$('record-select').value;if(!id)return;if(tab==='owned')invalidateDevice(id);state[tab].push(tab==='owned'?{id,status:'owned'}:{id});invalidate();renderRecords();});
  $('result-panel').addEventListener('click',async e=>{
    if(busy)return;
    const answer=e.target.closest('[data-answer]');
    if(answer){if(answer.dataset.answer==='laptop_id' && state.answers.laptop_id!==answer.dataset.value){delete state.answers.laptop_video;delete state.answers.laptop_hdmi;}if(answer.dataset.answer==='monitor_id' && state.answers.monitor_id!==answer.dataset.value)delete state.answers.monitor_input;state.answers[answer.dataset.answer]=answer.dataset.value;invalidate('已补充回答，点击“开始核对”重新分析。');}
    if(e.target.closest('#adopt-btn')){
      const ids=purchaseIds();if(!ids.length)return;
      for(const id of ids){const row=state.owned.find(item=>item.id===id);if(row)row.status='owned';else state.owned.push({id,status:'owned'});}
      invalidate('已将 '+ids.length+' 件补购项记入本地已购记录；未下单。再次点击“开始核对”，会核对更新后的清单。');renderRecords();
    }
  });
  $('export-btn').addEventListener('click',()=>download(cleanState(state),'买对-购物记录.json'));
  $('import-btn').addEventListener('click',()=>$('records-file').click());
  $('records-file').addEventListener('change',async e=>{
    const file=e.target.files[0]; if(!file)return;
    try {
      if(file.size>512*1024)throw new Error('记录文件超过 512 KB，请减少条目。');
      const input=JSON.parse((await file.text()).replace(/^\uFEFF/,''));
      const candidate=cleanState(input.state || input);
      await api('/api/analyze',{state:candidate,mode:'demo'});
      state=candidate; report=null;progressRows=[];activeScene='';
      saveState();renderScenes();renderRecords();renderInputs();renderResult();showNotice('已导入并校验记录，点击“开始核对”重新分析。');
    } catch(error){showNotice('导入未完成：'+error.message,true);}
    finally{e.target.value='';}
  });
  $('model-open').addEventListener('click',()=>showDialog('model-dialog'));
  $('records-nav').addEventListener('click',()=>{tab='owned';$('records-details').open=true;renderRecords();});
  $('model-provider').addEventListener('change',()=>{
    const preset=$('model-provider').value==='deepseek';
    $('model-base').value=preset?'https://api.deepseek.com':'';$('model-name').value=preset?'deepseek-flash':'';$('model-key').value='';
    $('model-status').textContent='请填写该服务自己的密钥，再测试连接。';
  });
  $('reviewer-separate').addEventListener('change',()=>{
    $('reviewer-fields').hidden=!$('reviewer-separate').checked;
    if($('reviewer-separate').checked){if(!$('reviewer-base').value)$('reviewer-base').value=$('model-base').value;if(!$('reviewer-name').value)$('reviewer-name').value=$('model-name').value;}
  });
  $('mode-select').addEventListener('change',()=>{
    report=null;progressRows=[];renderResult();
    if($('mode-select').value==='model' && !modelConfig.api_key)showDialog('model-dialog');
    showNotice('运行方式已改变，点击“开始核对”执行。');
  });
  $('save-model').addEventListener('click',()=>{
    const c=readModel(),review=readReviewer();if(!modelFieldsValid(c) || (review && !modelFieldsValid(review,'质检 Agent')))return;
    modelConfig=c;reviewerConfig=review;$('mode-select').value='model';
    document.querySelector('.connection-dot').classList.add('connected');
    $('model-connect-label').textContent='模型已配置';
    $('model-dialog').close();report=null;progressRows=[];renderResult();showNotice('配置已保存在本页内存。点击“开始核对”会真实运行购物与质检 Agent。');
  });
  $('test-model').addEventListener('click',async()=>{
    const c=readModel(),review=readReviewer();if(!modelFieldsValid(c) || (review && !modelFieldsValid(review,'质检 Agent')))return;
    $('test-model').disabled=true;$('save-model').disabled=true;$('model-status').textContent='正在真实请求购物模型，测试工具调用…';
    try {
      const data=await api('/api/model/test',c);
      if(review){$('model-status').textContent='购物模型已回应，正在测试独立质检模型…';await api('/api/model/test',review);}
      $('model-status').textContent=review?'购物和质检模型均返回有效工具调用。':data.message+' 质检将使用同一模型的独立上下文。';
    }
    catch(error){$('model-status').textContent=error.message;}
    finally{$('test-model').disabled=false;$('save-model').disabled=false;}
  });
  $('custom-open').addEventListener('click',()=>openCustomProduct());
  $('custom-kind').addEventListener('change',renderCustomSpecLabels);
  $('custom-form').addEventListener('submit',async e=>{
    e.preventDefault(); if(busy || customSaving || !$('custom-form').reportValidity())return;
    const previous=customEditId ? state.custom_products.find(p=>p.id===customEditId) : null;
    if(customEditId && !previous){$('custom-status').textContent='这件商品已移除，请重新打开录入表单。';return;}
    const features={...((previous || {}).features || {})};
    for(const [id,key] of customFields.text)if($(id).value)features[key]=$(id).value;else delete features[key];
    if(!previous || (previous.features || {}).resolution!==features.resolution || !('video' in features))features.video=features.resolution ? true : null;
    for(const [id,key] of customFields.number)if($(id).value!=='')features[key]=Number($(id).value);else delete features[key];
    for(const [id,key] of customFields.boolean)features[key]=$(id).value ? $(id).value==='yes' : null;
    const priceKnown=$('custom-price').value!=='';
    const p={...(previous || {}),id:previous ? previous.id : 'custom_'+Date.now(),name:$('custom-name').value.trim(),kind:$('custom-kind').value,category:previous ? previous.category : '用户录入',price:priceKnown ? Number($('custom-price').value) : 0,price_known:priceKnown,description:previous ? previous.description : '用户主动提供的信息，尚未查询实际商品。',specs:customProductSpecs(features,previous),features,source_url:$('custom-url').value.trim()};
    const candidate=cleanState(copy(state));
    if(previous) {
      candidate.custom_products[candidate.custom_products.findIndex(item=>item.id===p.id)]=cleanProduct(p);
      invalidateDevice(p.id,candidate,previous);invalidateDevice(p.id,candidate,p);
    } else {candidate.custom_products.push(cleanProduct(p));candidate.browsed.push({id:p.id});}
    customSaving=true;$('custom-submit').disabled=true;$('custom-status').textContent='正在检查并保存参数…';
    try {
      await api('/api/analyze',{state:candidate,mode:'demo'});
      state=candidate;report=null;progressRows=[];activeScene='';if(!previous)tab='browsed';customEditId=null;
      saveState();renderScenes();renderRecords();renderResult();$('custom-dialog').close();$('custom-form').reset();renderCustomSpecLabels();showNotice(previous ? '商品参数已更新，点击“开始核对”重新检查。' : '已录入并按你填写的参数检查。商品信息尚未从平台核验。');
    }catch(error){$('custom-status').textContent=error.message;}
    finally{customSaving=false;$('custom-submit').disabled=false;}
  });
}
async function init() {
  try {
    bootstrap=await api('/api/bootstrap');
    if(window.ProductImages)await ProductImages.ready();
    let stored=null;
    try{stored=JSON.parse(localStorage.getItem(STORAGE));}catch(_){}
    state=cleanState(stored && typeof stored.request==='string' && typeof stored.budget==='number' ? stored : bootstrap.state);
    if(stored)activeScene='';
    renderScenes();renderRecords();renderHero();renderInputs();attachEvents();
    setBusy(false);renderResult();
  }catch(error){showNotice(error.message,true);}
}
init();

async function commitImportedOrders(entries) {
  if(busy || !state)throw new Error('请等当前核对完成后再导入。');
  const candidate=cleanState(copy(state)), photos=[], imported=[];
  for(const entry of entries) {
    const product=entry.product;
    const normalizedName=product.name.trim().toLowerCase();
    const existing=candidate.custom_products.find(p=>p.import_source==='order_screenshot' && p.kind===product.kind && p.name.trim().toLowerCase()===normalizedName && (p.source_url || '')===(product.source_url || '') && JSON.stringify(p.specs || [])===JSON.stringify(product.specs || []));
    const id=existing ? existing.id : 'order_'+crypto.randomUUID().replace(/-/g,'');
    if(existing) { existing.price=product.price; existing.price_known=product.price_known; }
    else candidate.custom_products.push(cleanProduct({...product,id,import_source:'order_screenshot',features:{}}));
    const owned=candidate.owned.find(r=>r.id===id);
    if(owned)owned.status=entry.status;else candidate.owned.push({id,status:entry.status,note:'订单截图导入，由用户确认。'});
    if(entry.photo && !existing)photos.push({id,blob:entry.photo});
    imported.push(id);
  }
  const validated=await api('/api/records/validate',{state:candidate});
  if(busy)throw new Error('正在执行核对，请完成后再保存导入。');
  const stored=JSON.stringify(cleanState(validated.state));
  try { localStorage.setItem(STORAGE,stored); }catch(_){throw new Error('购物记录没有保存成功，请检查浏览器存储空间。');}
  state=validated.state;report=null;progressRows=[];activeScene='';tab='owned';
  let photoWarning='';
  if(photos.length && window.ProductImages) {
    try { await ProductImages.saveBatch(photos); }
    catch(_){photoWarning='商品文字已保存，但截图小图未能保存；可在货架上重新上传图片。';}
  }
  renderScenes();renderRecords();renderHero();renderResult();$('records-details').open=true;
  showNotice(photoWarning || '已保存 '+new Set(imported).size+' 件商品。点击“开始核对”时会使用更新后的清单。',!!photoWarning);
  return {count:new Set(imported).size,photoWarning};
}
