'use strict';
/* Public model conclusions, evidence and changes; never private reasoning. */
window.AgentJourney=(()=>{
  const names={plan:'制定计划',context:'分析已有记录',comparison:'比较方案',self_review:'自我复核',revision:'根据质检改进'};
  const esc=value=>String(value==null?'':value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function html(report){
    if(report.mode!=='model')return '';
    const steps=report.decision_steps || [];
    const questions=report.advisor?.follow_up_questions || [];
    let output='';
    if(steps.length)output='<section class="agent-journey panel" aria-labelledby="journey-title"><div class="journey-heading"><div><span class="agent-role">模型形成的公开意见</span><h2 id="journey-title">Agent 如何形成建议</h2></div><span>'+steps.length+' 步实际意见</span></div><p class="journey-intro">每一步的结论、依据与待确认事项。收到新资料和质检意见后，顾问会更新判断。</p><ol class="journey-list">'+steps.map((note,index)=>{
      const evidence=(note.evidence_ids || []).map(id=>'<span class="evidence-chip">'+esc((catalogMap.get(id) || {}).name || id)+'</span>').join('');
      return '<li class="journey-item"><span class="journey-number" aria-hidden="true">'+String(index+1).padStart(2,'0')+'</span><details class="journey-note"'+(note.stage==='revision'?' open':'')+'><summary><span class="journey-stage">'+esc(names[note.stage] || note.stage)+' <small>第 '+Number(note.attempt || 1)+' 稿</small></span><span class="journey-opinion">'+esc(note.opinion)+'</span><span class="journey-expand" aria-hidden="true">＋</span></summary><div class="journey-detail"><p class="journey-detail-label">依据</p><ul>'+(note.reasons || []).map(reason=>'<li>'+esc(reason)+'</li>').join('')+'</ul>'+(evidence?'<div class="answer-evidence"><span>参考商品</span>'+evidence+'</div>':'')+((note.unknowns || []).length?'<div class="journey-unknown"><strong>仍需确认</strong><ul>'+note.unknowns.map(value=>'<li>'+esc(value)+'</li>').join('')+'</ul></div>':'')+'<p class="journey-next"><strong>下一步</strong> '+esc(note.next_step)+'</p></div></details></li>';
    }).join('')+'</ol></section>';
    if(questions.length)output+='<section class="agent-follow-up panel" aria-labelledby="agent-questions-title"><span class="agent-role">顾问主动提出的问题</span><h2 id="agent-questions-title">这些信息会影响最后的选择</h2><ol>'+questions.map(question=>'<li><strong>'+esc(question.question)+'</strong><p>'+esc(question.why)+'</p></li>').join('')+'</ol><form id="agent-follow-up-form"><label for="agent-follow-up-input">补充信息</label><textarea id="agent-follow-up-input" required maxlength="1000" rows="3" placeholder="例如：近期会接网线，但不需要额外供电。"></textarea><div class="follow-up-actions"><span>补充后，再点击“帮我选购”更新建议。</span><button class="button primary" type="submit">补充到需求</button></div></form><p id="agent-follow-up-status" class="form-message" role="status"></p></section>';
    return output;
  }
  document.addEventListener('submit',event=>{
    if(event.target.id!=='agent-follow-up-form')return;
    event.preventDefault();if(busy)return;
    const input=document.getElementById('agent-follow-up-input');
    if(!event.target.reportValidity())return;
    const answer=input.value.trim();
    if(!answer){document.getElementById('agent-follow-up-status').textContent='请填写实际补充信息。';input.focus();return;}
    const request=state.request+'\n补充信息：'+answer;
    if(request.length>2000){document.getElementById('agent-follow-up-status').textContent='合并后的需求超过 2000 字，请缩短补充信息，或直接编辑顶部需求。';input.focus();return;}
    state.request=request;
    renderInputs();invalidate('补充信息已加入需求。点击“帮我选购”，顾问会重新分析并质检。');
    document.getElementById('analyze-btn').focus();
  });
  return {html};
})();
