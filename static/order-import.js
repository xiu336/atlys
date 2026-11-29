'use strict';
/* The screenshot is temporary. Only user-confirmed product fields and crops are saved. */
(() => {
  const el = id => document.getElementById(id);
  const dialog = el('order-import-dialog');
  const kinds = [['other','其他商品'],['laptop','笔记本'],['monitor','显示器'],['keyboard','键盘'],['charger','充电器'],['cable','连接线'],['hub','扩展坞'],['dock','桌面坞']];
  const statuses = [['unknown','状态待确认'],['owned','已拥有'],['ordered','已下单待收货'],['returned','已退货'],['gifted','送给别人']];
  const escape = value => String(value == null ? '' : value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const types = ['image/jpeg','image/png','image/webp'];
  let screenshot = null, screenshotURL = '', rows = [], sequence = 0, working = '', requestController = null;

  function message(text,error=false) {
    el('order-import-status').textContent=text;
    el('order-import-status').dataset.error=String(error);
  }
  function setWorking(value) {
    working=value; dialog.dataset.working=String(!!value);
    for(const input of dialog.querySelectorAll('input,select,textarea,button')) input.disabled=!!value;
    el('order-import-close').disabled=value==='save';
    el('order-extract').disabled=!!value || !screenshot;
    el('order-extract').textContent=value==='extract'?'正在识别…':'识别商品';
    el('order-confirm').disabled=!!value || !rows.length;
    el('order-confirm').textContent=value==='save'?'正在保存…':'确认并保存';
    for(const input of dialog.querySelectorAll('.order-crop-toggle input')) {
      const row=rows.find(r=>r.id===input.dataset.row);
      input.disabled=!!value || !row?.photo;
    }
  }
  function releaseRows() {
    for(const row of rows)if(row.photoURL)URL.revokeObjectURL(row.photoURL);
    rows=[];
  }
  function releaseScreenshot() {
    if(screenshot)screenshot.bitmap.close();
    screenshot=null;
    if(screenshotURL)URL.revokeObjectURL(screenshotURL);
    screenshotURL='';el('order-screenshot-image').removeAttribute('src');el('order-screenshot-name').textContent='';
    el('order-screenshot-preview').hidden=true;el('order-screenshot-file').value='';
  }
  function reset() {
    sequence++;requestController?.abort();requestController=null;
    releaseRows();releaseScreenshot();el('order-draft-list').replaceChildren();
    el('order-extract-warnings').replaceChildren();
    el('order-review-step').hidden=true;el('order-upload-step').hidden=false;
    step(0);setWorking('');message('');
  }
  function step(index) {
    dialog.querySelectorAll('.import-steps li').forEach((node,i)=>node.classList.toggle('active',i===index));
  }
  function model() {
    if(el('order-model-source').value==='advisor')return {...modelConfig};
    return {base_url:el('order-vision-base').value.trim(),model:el('order-vision-name').value.trim(),api_key:el('order-vision-key').value.trim()};
  }
  const toBlob = (canvas,quality=.88) => new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject(new Error('图片转换失败，请换一张截图。')),'image/jpeg',quality));
  async function prepare(file,maxEdge=2400,maxBytes=1900000) {
    if(!types.includes(file.type))throw new Error('请选择 JPG、PNG 或 WebP 图片。');
    if(file.size>5*1024*1024)throw new Error('图片超过 5 MB，请先缩小或裁切。');
    let bitmap;
    try { bitmap=await createImageBitmap(file); }catch(_){throw new Error('这张图片无法读取，请选择有效的订单截图。');}
    try {
      if(!bitmap.width || !bitmap.height || bitmap.width*bitmap.height>40000000)throw new Error('图片尺寸过大，请先缩小或裁切。');
      const ratio=Math.min(1,maxEdge/Math.max(bitmap.width,bitmap.height));
      const canvas=document.createElement('canvas');
      canvas.width=Math.max(1,Math.round(bitmap.width*ratio));canvas.height=Math.max(1,Math.round(bitmap.height*ratio));
      const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);
      let blob=await toBlob(canvas);
      if(blob.size>maxBytes)blob=await toBlob(canvas,.68);
      if(blob.size>maxBytes)throw new Error('截图压缩后仍过大，请裁切为较少的商品后重试。');
      return {blob,bitmap:await createImageBitmap(blob)};
    } finally { bitmap.close(); }
  }
  async function selectScreenshot(file) {
    if(!file || working)return;
    const token=++sequence;releaseScreenshot();releaseRows();setWorking('load');message('正在准备截图…');
    try {
      const prepared=await prepare(file);
      if(token!==sequence || !dialog.open){prepared.bitmap.close();return;}
      screenshot=prepared;screenshotURL=URL.createObjectURL(prepared.blob);
      el('order-screenshot-image').src=screenshotURL;el('order-screenshot-name').textContent=file.name;
      el('order-screenshot-preview').hidden=false;
      message('截图已准备好。点击“识别商品”才会请求模型，也可以手动整理。');
    } catch(error) {if(token===sequence)message(error.message,true);}
    finally {if(token===sequence)setWorking('');}
  }
  async function crop(box) {
    if(!screenshot || !Array.isArray(box) || box.length!==4 || !box.every(Number.isFinite))return null;
    const [x,y,w,h]=box;
    if(x<0 || y<0 || w<=0 || h<=0 || x+w>1.001 || y+h>1.001)return null;
    const bitmap=screenshot.bitmap,sx=Math.round(x*bitmap.width),sy=Math.round(y*bitmap.height);
    const sw=Math.min(bitmap.width-sx,Math.round(w*bitmap.width)),sh=Math.min(bitmap.height-sy,Math.round(h*bitmap.height));
    if(sw<8 || sh<8)return null;
    const ratio=Math.min(1,480/Math.max(sw,sh)),canvas=document.createElement('canvas');
    canvas.width=Math.max(1,Math.round(sw*ratio));canvas.height=Math.max(1,Math.round(sh*ratio));
    canvas.getContext('2d').drawImage(bitmap,sx,sy,sw,sh,0,0,canvas.width,canvas.height);
    return toBlob(canvas);
  }
  function newRow(item={},photo=null) {
    return {id:crypto.randomUUID(),name:String(item.name || '').slice(0,100),kind:kinds.some(([k])=>k===item.kind)?item.kind:'other',status:statuses.some(([s])=>s===item.status)?item.status:'unknown',price:typeof item.price==='number' && Number.isFinite(item.price)?String(item.price):'',source_url:String(item.source_url || ''),specs:Array.isArray(item.specs)?item.specs.join('\n'):'',photo,photoURL:photo?URL.createObjectURL(photo):'',keepPhoto:!!photo};
  }
  function selectOptions(options,value) {return options.map(([key,label])=>'<option value="'+key+'"'+(key===value?' selected':'')+'>'+label+'</option>').join('');}
  function renderRows() {
    el('order-draft-list').innerHTML=rows.map((row,i)=>'<article class="order-draft" data-draft-id="'+row.id+'">'+
      '<div class="order-draft-visual">'+(row.photoURL?'<img class="order-crop-image" src="'+escape(row.photoURL)+'" alt="第 '+(i+1)+' 件商品的待核对图片">':'<div class="order-crop-empty">商品图片<br>待补充</div>')+
      '<label class="order-crop-toggle"><input type="checkbox" data-field="keepPhoto" data-row="'+row.id+'"'+(row.keepPhoto?' checked':'')+(row.photo?'':' disabled')+'>保留这张图</label><label class="order-photo-upload">上传商品图<input type="file" accept="image/jpeg,image/png,image/webp" data-photo-row="'+row.id+'" aria-label="上传第 '+(i+1)+' 件商品的图片"></label></div>'+
      '<div class="order-draft-fields"><div class="order-draft-heading"><h3>商品 '+(i+1)+'</h3><button type="button" class="text-button order-remove" data-remove-row="'+row.id+'">移除</button></div>'+
      '<label for="order-name-'+row.id+'">商品名称</label><input class="order-name" id="order-name-'+row.id+'" data-field="name" data-row="'+row.id+'" value="'+escape(row.name)+'" required maxlength="100" placeholder="填写截图中的商品名称">'+
      '<div class="form-grid"><div><label for="order-kind-'+row.id+'">商品类型</label><select class="order-kind" id="order-kind-'+row.id+'" data-field="kind" data-row="'+row.id+'">'+selectOptions(kinds,row.kind)+'</select></div>'+ 
      '<div><label for="order-status-'+row.id+'">购买状态</label><select class="order-status" id="order-status-'+row.id+'" data-field="status" data-row="'+row.id+'">'+selectOptions(statuses,row.status)+'</select></div>'+
      '<div><label for="order-price-'+row.id+'">可见价格（元）</label><input class="order-price" id="order-price-'+row.id+'" data-field="price" data-row="'+row.id+'" type="number" min="0" max="1000000" step="0.01" value="'+escape(row.price)+'" placeholder="未知"><small>看不清就留空</small></div></div>'+
      '<details class="order-extra"><summary>补充商品链接和规格文字（可选）</summary><label for="order-link-'+row.id+'">商品链接</label><input id="order-link-'+row.id+'" data-field="source_url" data-row="'+row.id+'" type="url" value="'+escape(row.source_url)+'" maxlength="2000" placeholder="https://item.jd.com/…">'+
      '<label for="order-specs-'+row.id+'">截图中可见的规格 · 每行一条</label><textarea id="order-specs-'+row.id+'" data-field="specs" data-row="'+row.id+'" maxlength="1009" placeholder="例如：黑色 / 16 GB；没有就留空">'+escape(row.specs)+'</textarea><small>这些文字用于核对，接口能力仍需确认。</small></details></div></article>').join('');
    setWorking(working);
  }
  function review(summary,warnings=[]) {
    el('order-upload-step').hidden=true;el('order-review-step').hidden=false;step(1);
    el('order-extract-summary').textContent=summary;
    el('order-extract-warnings').innerHTML=warnings.slice(0,8).map(w=>'<p class="import-warning">'+escape(w)+'</p>').join('');
    renderRows();dialog.scrollTop=0;message('逐项核对后再保存。状态待确认的商品不会作为已拥有参与选购。');
  }
  const dataURL = blob => new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(new Error('截图读取失败。'));reader.readAsDataURL(blob);});
  async function extract() {
    if(working || !screenshot)return;
    const config=model();
    if(!config.base_url || !config.model || !config.api_key){message('请填写视觉模型的 API 地址、模型名称和密钥；也可以选择手动整理。',true);el('order-vision-settings').open=true;return;}
    const token=++sequence,controller=new AbortController();requestController=controller;
    const timer=setTimeout(()=>controller.abort(),150000);setWorking('extract');message('正在请求你配置的视觉模型。识别完成后仍需你核对，不会自动保存。');
    try {
      const image=await dataURL(screenshot.blob);
      if(token!==sequence || !dialog.open)return;
      const response=await fetch('/api/orders/extract',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({image_data_url:image,model:config}),signal:controller.signal});
      const result=await response.json();
      if(!response.ok)throw new Error(result.error || '截图识别未完成，请检查模型配置或手动整理。');
      if(token!==sequence || !dialog.open)return;
      releaseRows();
      const items=Array.isArray(result.items)?result.items.slice(0,20):[];
      for(const item of items) {
        const photo=await crop(item.thumbnail_bbox);
        if(token!==sequence || !dialog.open)return;
        rows.push(newRow(item,photo));
      }
      review(rows.length?'识别到 '+rows.length+' 件商品，请核对后保存。':'没有识别到商品。可以添加一行，手动填写。',result.warnings || []);
    } catch(error) {
      if(token===sequence && dialog.open)message(error.name==='AbortError'?'识别等待超时，请检查模型连接后重试。':error instanceof TypeError?'无法连接本地服务，请确认服务仍在运行。':error.message,true);
    } finally {clearTimeout(timer);if(token===sequence){requestController=null;setWorking('');}}
  }
  async function replacePhoto(id,file) {
    if(working || !file)return;
    const row=rows.find(r=>r.id===id),token=sequence;if(!row)return;
    setWorking('load');message('正在准备商品小图…');
    try {
      const prepared=await prepare(file,480);prepared.bitmap.close();
      if(token!==sequence || !dialog.open)return;
      if(row.photoURL)URL.revokeObjectURL(row.photoURL);
      row.photo=prepared.blob;row.photoURL=URL.createObjectURL(prepared.blob);row.keepPhoto=true;renderRows();message('商品图片已替换，请确认图片里只包含这件商品。');
    } catch(error){if(token===sequence)message(error.message,true);}
    finally {if(token===sequence)setWorking('');}
  }
  async function confirm(event) {
    event.preventDefault();if(working || !rows.length || !el('order-review-step').reportValidity())return;
    try {
      const entries=rows.map(row=>{
        const name=row.name.trim();if(!name)throw new Error('请为每件商品填写名称。');
        const url=row.source_url.trim();
        if(url){let parsed;try{parsed=new URL(url);}catch(_){throw new Error('商品链接格式不正确。');}if(!['http:','https:'].includes(parsed.protocol) || !parsed.hostname || parsed.username || parsed.password)throw new Error('商品链接须为不含账号密码的 HTTP/HTTPS 地址。');}
        const specs=row.specs.split('\n').map(s=>s.trim()).filter(Boolean);
        if(specs.length>10 || specs.some(s=>s.length>100))throw new Error('规格最多 10 行，每行最多 100 个字。');
        const known=row.price.trim()!=='';const price=known?Number(row.price):0;
        if(!Number.isFinite(price) || price<0 || price>1000000)throw new Error('商品价格须在 0 到 1000000 元之间。');
        return {product:{name,kind:row.kind,price,price_known:known,source_url:url,specs,category:'订单截图导入',description:'用户核对的订单商品；商品规格与接口能力尚待核实。'},status:row.status,photo:row.keepPhoto?row.photo:null};
      });
      setWorking('save');message('正在校验并保存到本地货架…');step(2);
      await commitImportedOrders(entries);dialog.close();el('records-details').scrollIntoView({behavior:'instant',block:'start'});
    } catch(error){step(1);setWorking('');message(error.message || '保存没有完成，请重试。',true);}
  }
  el('order-import-open').addEventListener('click',()=>{
    if(busy || !state)return;
    reset();dialog.showModal();el('order-screenshot-file').focus();
  });
  dialog.addEventListener('close',reset);
  dialog.addEventListener('cancel',event=>{if(working==='save')event.preventDefault();});
  el('order-screenshot-file').addEventListener('change',event=>selectScreenshot(event.target.files[0]));
  el('order-model-source').addEventListener('change',()=>{el('order-vision-fields').hidden=el('order-model-source').value==='advisor';message(el('order-model-source').value==='advisor'?'请确认购物模型支持图片输入；购物连接成功只验证了工具调用。':'视觉模型配置仅保留在当前页面内存。');});
  el('order-extract').addEventListener('click',extract);
  el('order-manual').addEventListener('click',()=>{if(working)return;releaseRows();rows.push(newRow());review('手动整理商品。请只填写你能从订单里确认的信息。');});
  el('order-add-row').addEventListener('click',()=>{
    if(working)return;if(rows.length>=20){message('每次最多整理 20 件商品，请分批导入。',true);return;}
    rows.push(newRow());renderRows();el('order-draft-list').lastElementChild.querySelector('.order-name').focus();
  });
  el('order-draft-list').addEventListener('input',event=>{
    const input=event.target,row=rows.find(r=>r.id===input.dataset.row);if(row && input.dataset.field)row[input.dataset.field]=input.type==='checkbox'?input.checked:input.value;
  });
  el('order-draft-list').addEventListener('change',event=>{
    if(event.target.dataset.photoRow)replacePhoto(event.target.dataset.photoRow,event.target.files[0]);
    else {const row=rows.find(r=>r.id===event.target.dataset.row);if(row && event.target.dataset.field)row[event.target.dataset.field]=event.target.type==='checkbox'?event.target.checked:event.target.value;}
  });
  el('order-draft-list').addEventListener('click',event=>{
    const button=event.target.closest('[data-remove-row]');if(!button || working)return;
    const row=rows.find(r=>r.id===button.dataset.removeRow);if(row?.photoURL)URL.revokeObjectURL(row.photoURL);
    rows=rows.filter(r=>r!==row);renderRows();message(rows.length?'已移除这一件，其他修改已保留。':'清单为空，可以添加商品或返回截图重新识别。');
  });
  el('order-back').addEventListener('click',()=>{if(working)return;el('order-review-step').hidden=true;el('order-upload-step').hidden=false;step(0);message('可以换一张截图或重新识别；重新识别会替换当前核对清单。');});
  el('order-review-step').addEventListener('submit',confirm);
})();
