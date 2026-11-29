'use strict';
/* Images are local presentation data. They never enter shopping or model payloads. */
window.ProductImages = (() => {
  const photos = new Map();
  const references = {
    laptop:'/static/products/laptop.svg', monitor:'/static/products/monitor.svg',
    keyboard:'/static/products/keyboard.svg', charger:'/static/products/charger.svg',
    cable:'/static/products/cable.svg', hub:'/static/products/hub.svg', dock:'/static/products/hub.svg'
  };
  const escape = value => String(value == null ? '' : value).replace(/[&<>"']/g,
    character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
  let databasePromise, input, selectedId, uploading = false;
  function database() {
    if (!databasePromise) databasePromise = new Promise((resolve,reject) => {
      if (!window.indexedDB) { reject(new Error('此浏览器不支持保存商品照片，请使用正常浏览模式。')); return; }
      let request;
      try { request = indexedDB.open('buyright.product-photos.v1',1); }
      catch (_) { reject(new Error('无法打开本地图片库，请检查浏览器存储设置。')); return; }
      request.onupgradeneeded = () => request.result.createObjectStore('photos',{keyPath:'id'});
      request.onsuccess = () => { request.result.onversionchange = () => request.result.close(); resolve(request.result); };
      request.onerror = () => reject(new Error('无法打开本地图片库，请检查浏览器存储设置。'));
      request.onblocked = () => reject(new Error('本地图片库正在更新，请关闭其他买对页面后重试。'));
    });
    return databasePromise;
  }
  function updateURL(id,blob) {
    if (photos.has(id)) URL.revokeObjectURL(photos.get(id));
    photos.set(id,URL.createObjectURL(blob));
  }
  async function ready() {
    try {
      const db = await database();
      const rows = await new Promise((resolve,reject) => {
        const request = db.transaction('photos','readonly').objectStore('photos').getAll();
        request.onsuccess = () => resolve(request.result); request.onerror = () => reject(request.error);
      });
      for (const row of rows) if (typeof row.id === 'string' && row.blob instanceof Blob) updateURL(row.id,row.blob);
    } catch (_) { /* A storage restriction must not prevent the shopping UI from loading. */ }
  }
  function html(product,{editable=false,large=false}={}) {
    const p = product || {id:'unknown',name:'商品',kind:'unknown'};
    const custom = photos.has(p.id), source = photos.get(p.id) || references[p.kind];
    return '<figure class="product-photo'+(large?' photo-large':'')+(source?'':' photo-placeholder')+'">'+
      (source ? '<img class="product-image" src="'+escape(source)+'" alt="'+escape(p.name)+(custom?'的商品照片':'的品类参考插图')+'" decoding="async">' : '<span class="photo-empty-icon" aria-hidden="true">▧</span><span class="photo-empty-text">还没有商品图片</span>')+
      '<figcaption class="photo-caption">'+(custom?'你的商品照片':source?'品类参考图':'上传图片，认出你的商品')+'</figcaption>'+
      (editable?'<button type="button" class="photo-edit" data-image-edit="'+escape(p.id)+'" aria-label="更换'+escape(p.name)+'的图片">'+(source?'更换图片':'上传图片')+'</button>':'')+'</figure>';
  }
  async function normalize(file) {
    if (!['image/jpeg','image/png','image/webp'].includes(file.type)) throw new Error('请选择 JPG、PNG 或 WebP 格式的商品照片。');
    if (file.size > 5*1024*1024) throw new Error('图片超过 5 MB，请选择较小的照片。');
    let bitmap;
    try { bitmap = await createImageBitmap(file); } catch (_) { throw new Error('这张图片无法读取，请换一张有效的商品照片。'); }
    try {
      if (!bitmap.width || !bitmap.height || bitmap.width*bitmap.height > 40000000) throw new Error('图片尺寸过大，请先缩小后上传。');
      const ratio = Math.min(1,960/Math.max(bitmap.width,bitmap.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1,Math.round(bitmap.width*ratio)); canvas.height = Math.max(1,Math.round(bitmap.height*ratio));
      const context = canvas.getContext('2d');
      context.fillStyle = '#ffffff'; context.fillRect(0,0,canvas.width,canvas.height);
      context.drawImage(bitmap,0,0,canvas.width,canvas.height);
      return await new Promise((resolve,reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error('图片转换未完成，请重试。')),'image/jpeg',0.85));
    } finally { bitmap.close(); }
  }
  async function store(id,file) {
    const blob = await normalize(file), db = await database();
    await new Promise((resolve,reject) => {
      const transaction = db.transaction('photos','readwrite');
      transaction.objectStore('photos').put({id,blob});
      transaction.oncomplete = resolve;
      transaction.onerror = transaction.onabort = () => reject(new Error('图片没有保存成功，浏览器存储空间可能不足。'));
    });
    updateURL(id,blob);
    window.dispatchEvent(new CustomEvent('product-image-updated',{detail:{id}}));
  }
  async function saveBatch(entries) {
    if(!entries.length)return;
    const prepared=[];
    for(const entry of entries)prepared.push({id:entry.id,blob:await normalize(new File([entry.blob],'order-crop.jpg',{type:entry.blob.type || 'image/jpeg'}))});
    const db=await database();
    await new Promise((resolve,reject)=>{
      const transaction=db.transaction('photos','readwrite');
      for(const entry of prepared)transaction.objectStore('photos').put(entry);
      transaction.oncomplete=resolve;
      transaction.onerror=transaction.onabort=()=>reject(new Error('截图商品图片没有保存成功。'));
    });
    for(const entry of prepared)updateURL(entry.id,entry.blob);
  }
  function ensureInput() {
    if (input) return;
    input = document.createElement('input'); input.id = 'product-image-file'; input.type = 'file';
    input.accept = 'image/jpeg,image/png,image/webp'; input.hidden = true; document.body.append(input);
    input.addEventListener('change',async () => {
      const file = input.files[0], id = selectedId; input.value = '';
      if (!file || !id || uploading) return;
      uploading = true;
      try { await store(id,file); }
      catch (error) { window.dispatchEvent(new CustomEvent('product-image-error',{detail:{message:error.message || '图片保存未完成，请重试。'}})); }
      finally { uploading = false; }
    });
  }
  function choose(id) {
    if (uploading) return;
    ensureInput(); selectedId = String(id); input.value = ''; input.click();
  }
  document.addEventListener('error',event => {
    if (!(event.target instanceof HTMLImageElement) || !event.target.classList.contains('product-image')) return;
    const figure = event.target.closest('.product-photo');
    event.target.remove(); figure.classList.add('photo-placeholder');
    const text = document.createElement('span'); text.className = 'photo-empty-text'; text.textContent = '图片暂不可用';
    figure.prepend(text); figure.querySelector('.photo-caption').textContent = '可上传自己的商品照片';
  },true);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded',ensureInput,{once:true}); else ensureInput();
  window.addEventListener('pagehide',() => { for (const url of photos.values()) URL.revokeObjectURL(url); photos.clear(); });
  window.addEventListener('pageshow',event => { if (event.persisted) ready().then(() => window.dispatchEvent(new CustomEvent('product-image-updated',{detail:{restored:true}}))); });
  return {ready,html,choose,saveBatch};
})();
