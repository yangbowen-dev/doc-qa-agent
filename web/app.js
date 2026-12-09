'use strict';
const $ = (id) => document.getElementById(id);
const icon = (name, cls = '') => '<svg class="' + cls + '"><use href="#i-' + name + '"/></svg>';
const escapeHTML = (value) => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const state = {threadId: null, busy: false, pending: null, health: null, messages: [], sources: [], sessions: [], activities: [], turn: 0};
const toolNames = {kb_search: '检索知识库', query_doc_meta: '读取文档信息', count_keyword: '统计关键词分布', list_documents: '浏览知识库目录'};
let assistantMessage = null;
let renderQueued = false;

function toast(message, error = false) {
  const el = document.createElement('div'); el.className = 'toast' + (error ? ' error' : ''); el.textContent = message;
  $('toast-container').append(el); setTimeout(() => el.remove(), error ? 8000 : 4500);
}
async function api(url, options = {}) {
  const response = await fetch(url, options);
  if (!response.ok) {
    let detail;
    try { detail = (await response.json()).detail; } catch { detail = '请求失败，请检查服务连接。'; }
    throw new Error(typeof detail === 'string' ? detail : '输入格式不正确，请检查后重试。');
  }
  return response.json();
}
function post(url, data) { return api(url, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(data)}); }
function inline(text) {
  return escapeHTML(text).replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\[(\d+)\]/g, '<span class="citation">$1</span>');
}
function markdown(text) {
  const lines = String(text).split('\n'); let html = '', paragraph = [], list = null, code = null;
  const flush = () => { if (paragraph.length) { html += '<p>' + inline(paragraph.join('\n')).replace(/\n/g, '<br>') + '</p>'; paragraph = []; } };
  const closeList = () => { if (list) { html += '</' + list + '>'; list = null; } };
  for (const line of lines) {
    if (/^\s*```/.test(line)) {
      flush(); closeList();
      if (code !== null) { html += '<pre><code>' + escapeHTML(code.join('\n')) + '</code></pre>'; code = null; } else { code = []; }
      continue;
    }
    if (code !== null) { code.push(line); continue; }
    if (!line.trim()) { flush(); closeList(); continue; }
    const heading = /^(#{1,4})\s+(.+)$/.exec(line);
    if (heading) { flush(); closeList(); const level = Math.min(heading[1].length + 1,4); html += '<h'+level+'>'+inline(heading[2])+'</h'+level+'>'; continue; }
    const bullet = /^\s*([-*]|\d+[.)])\s+(.+)$/.exec(line);
    if (bullet) { flush(); const type = /^\d/.test(bullet[1]) ? 'ol' : 'ul'; if (list !== type) {closeList(); html += '<'+type+'>'; list=type;} html += '<li>'+inline(bullet[2])+'</li>'; continue; }
    if (/^>\s?/.test(line)) { flush(); closeList(); html += '<blockquote>'+inline(line.replace(/^>\s?/,''))+'</blockquote>'; continue; }
    closeList(); paragraph.push(line);
  }
  flush(); closeList(); if (code !== null) html += '<pre><code>' + escapeHTML(code.join('\n')) + '</code></pre>';
  return html;
}
function scrollBottom() { $('chat-scroll').scrollTop = $('chat-scroll').scrollHeight; }
function renderMessages() {
  const nearBottom = $('chat-scroll').scrollHeight - $('chat-scroll').scrollTop - $('chat-scroll').clientHeight < 180;
  $('welcome').classList.toggle('hidden', state.messages.length > 0);
  $('messages').innerHTML = state.messages.map((m, index) => {
    if (m.role === 'user') return '<article class="message user"><div class="message-body">'+escapeHTML(m.text)+'</div></article>';
    return '<article class="message assistant'+(m.error?' error':'')+'"><div class="assistant-header"><span class="assistant-mark">'+icon('spark')+'</span>知页 <small>DOCUMENT AGENT</small></div><div class="message-body">'+(m.text?markdown(m.text):'<div class="typing-dots"><i></i><i></i><i></i></div>')+'</div>'+(m.text&&!m.streaming?'<div class="message-meta"><button class="copy-button" data-copy="'+index+'">'+icon('copy')+'复制回答</button><span>基于当前会话与工具结果</span></div>':'')+'</article>';
  }).join('');
  if (nearBottom || state.busy) scrollBottom();
}
function queueRender() { if (!renderQueued) { renderQueued = true; requestAnimationFrame(() => {renderQueued=false; renderMessages();}); } }
function ensureAssistant() { if (!assistantMessage) { assistantMessage={role:'assistant',text:'',streaming:true}; state.messages.push(assistantMessage); } return assistantMessage; }
function updateInput() {
  $('send-button').disabled = state.busy || !!state.pending || !$('message-input').value.trim();
  $('message-input').disabled = state.busy || !!state.pending;
  $('message-input').placeholder = state.pending ? '请先确认或取消上方的工具计划…' : '问问你的文档，灵感从这里开始…';
  $('message-input').style.height='auto'; $('message-input').style.height=Math.min($('message-input').scrollHeight,140)+'px';
  $('new-chat').disabled = state.busy;
}
function setStatus(label) { $('run-status').classList.remove('hidden'); $('run-status-text').textContent=label; }
function activity(label, detail='', kind='check') {
  state.activities.push({label,detail,kind,time:new Date().toLocaleTimeString('zh-CN',{hour12:false})});
  renderActivities();
}
function renderActivities() {
  $('activity-list').innerHTML = state.activities.length ? state.activities.map(a => '<div class="activity-item">'+icon(a.kind)+'<div><strong>'+escapeHTML(a.label)+'</strong>'+(a.detail?'<p>'+escapeHTML(a.detail)+'</p>':'')+'<time>'+escapeHTML(a.time)+'</time></div></div>').join('') : '<p class="panel-empty">发起对话后，这里会记录执行步骤。</p>';
}
const emptySources = $('sources-panel').innerHTML;
function renderSources() {
  $('source-count').textContent=state.sources.length;
  if (!state.sources.length) { $('sources-panel').innerHTML=emptySources; return; }
  $('sources-panel').innerHTML='<div class="source-summary">本轮回答参考了 '+state.sources.length+' 个文档片段</div>'+state.sources.map((s,i) => {
    const similarity=Math.min(100,Math.max(0,Math.round((s.similarity||0)*100)));
    const locator=(s.locator||s.source||'').replace('heading=','标题 · ').replace('page=','页码 · ').replace('section=','章节 · ');
    return '<details class="source-card" '+(i===0?'open':'')+'><summary><div class="source-card-title"><span class="source-number">'+(i+1)+'</span><strong>'+escapeHTML(s.doc_title||'文档片段')+'</strong>'+icon('chevron')+'</div><p class="source-locator">'+escapeHTML(locator)+'</p></summary><div class="source-text">'+escapeHTML(s.content)+'</div><div class="source-score"><span>相似度 '+similarity+'%</span><div class="score-track"><i style="width:'+similarity+'%"></i></div></div></details>';
  }).join('');
}
function renderPlan() {
  const card=$('confirm-card'); card.classList.toggle('hidden',!state.pending);
  if (!state.pending) {card.innerHTML=''; updateInput(); return;}
  const plan=state.pending.plan||[];
  card.innerHTML='<div class="confirm-header">'+icon('shield')+'执行前，想先征求你的确认</div><p class="confirm-description">知页准备执行以下工具。确认后将继续整理答案。</p>'+plan.map(p=>'<div class="plan-item">'+icon(p.tool==='kb_search'?'search':'doc')+'<div><strong>'+escapeHTML(toolNames[p.tool]||p.tool)+'</strong><p>'+escapeHTML(Object.entries(p.args||{}).map(([k,v])=>k+'：'+(typeof v==='string'?v:JSON.stringify(v))).join(' · ')||'读取已导入的文档目录')+'</p></div></div>').join('')+'<div class="confirm-actions"><button class="secondary-button" id="cancel-plan">暂不执行</button><button class="primary-button" id="approve-plan">'+icon('check')+'确认并继续</button></div>';
  $('cancel-plan').onclick=()=>resumePlan('no'); $('approve-plan').onclick=()=>resumePlan('yes'); updateInput();
}
function handleEvent(event,data) {
  if (event==='token') {ensureAssistant().text+=data.text; queueRender();}
  else if(event==='status') {
    setStatus(data.label||'正在执行…');
    if (data.tools) activity('生成工具调用计划',data.tools.map(n=>toolNames[n]||n).join('、'),'search');
    else if(data.node==='tools') activity('工具执行完成',data.label,'check');
  } else if(event==='sources') {state.sources=data.items||[];renderSources();activity('找到参考来源',state.sources.length+' 个相关片段','link');}
  else if(event==='confirm') {
    if(assistantMessage && !assistantMessage.text) {state.messages=state.messages.filter(m=>m!==assistantMessage);assistantMessage=null;}
    else if(assistantMessage) assistantMessage.streaming=false;
    state.pending=data; renderPlan(); renderMessages(); activity('等待人工确认','执行状态已保存，可稍后恢复。','clock');
  } else if(event==='error') {const m=ensureAssistant(); m.text+=(m.text?'\n\n':'')+data.message;m.error=true;queueRender();toast(data.message,true);activity('执行遇到问题',data.message,'close');}
  else if(event==='done') {
    if(data.sources){state.sources=data.sources;renderSources();}
    if(assistantMessage) assistantMessage.streaming=false;
    activity('本轮执行结束','','check');renderMessages();
  }
}
async function stream(url,body) {
  state.busy=true; assistantMessage=null; updateInput();setStatus(url.includes('resume')?'正在执行已确认的工具…':'正在理解你的问题…');
  try {
    const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!response.ok){const data=await response.json().catch(()=>({detail:'服务连接失败。'}));throw new Error(typeof data.detail==='string'?data.detail:'请求无效。');}
    const reader=response.body.getReader(), decoder=new TextDecoder(); let buffer='';
    function consume(frame){let event='message',data=[];for(const line of frame.split('\n')){if(line.startsWith('event:'))event=line.slice(6).trim();else if(line.startsWith('data:'))data.push(line.slice(5).trimStart());}if(data.length)handleEvent(event,JSON.parse(data.join('\n')));}
    while(true){const {done,value}=await reader.read();if(done){buffer+=decoder.decode();break;}buffer+=decoder.decode(value,{stream:true});buffer=buffer.replace(/\r\n/g,'\n');let end;while((end=buffer.indexOf('\n\n'))>=0){consume(buffer.slice(0,end));buffer=buffer.slice(end+2);}}
    if(buffer.trim())consume(buffer);
  } catch(error){const m=ensureAssistant();m.text=error.message;m.error=true;toast(error.message,true);activity('连接或执行失败',error.message,'close');}
  finally {
    if(assistantMessage)assistantMessage.streaming=false;
    state.busy=false;$('run-status').classList.add('hidden');updateInput();renderMessages();await loadSessions().catch(()=>{});await loadHealth().catch(()=>{});
    if(!state.pending)$('message-input').focus();
  }
}
async function send(text) {
  if(state.busy||state.pending)return;
  const message=(text??$('message-input').value).trim();if(!message)return;
  if(!state.threadId)await newSession(false);
  $('message-input').value='';state.sources=[];renderSources();state.messages.push({role:'user',text:message});state.turn++;
  $('page-title').textContent=message.length>24?message.slice(0,24)+'…':message;
  renderMessages();scrollBottom();activity('收到新的问题',message,'chat');
  await stream('/chat',{message,thread_id:state.threadId});
}
async function resumePlan(approved){if(state.busy||!state.pending)return;state.pending=null;renderPlan();activity(approved==='yes'?'已确认执行':'已取消执行','','shield');await stream('/chat/resume',{thread_id:state.threadId,approved});}
async function newSession(focus=true){if(state.busy)return;const session=await post('/api/sessions',{});state.threadId=session.thread_id;localStorage.setItem('zhiye-thread',state.threadId);state.messages=[];state.sources=[];state.pending=null;state.activities=[];assistantMessage=null;$('checkpoint-list').innerHTML='';$('page-title').textContent='文档问答';renderMessages();renderSources();renderPlan();renderActivities();await loadSessions();document.body.classList.remove('sidebar-open');if(focus)$('message-input').focus();}
async function loadSessions(){const data=await api('/api/sessions');state.sessions=data.items;$('session-list').innerHTML=data.items.length?data.items.map(s=>'<button class="session-item'+(s.thread_id===state.threadId?' selected':'')+'" data-session="'+escapeHTML(s.thread_id)+'">'+icon('chat')+'<span>'+escapeHTML(s.title)+'</span></button>').join(''):'<p class="sidebar-empty">从一个好问题开始。</p>';}
async function openSession(id){if(state.busy)return;const data=await api('/api/sessions/'+encodeURIComponent(id));state.threadId=id;localStorage.setItem('zhiye-thread',id);state.messages=data.messages;state.sources=data.sources||[];state.pending=data.pending_plan;state.activities=[];assistantMessage=null;$('checkpoint-list').innerHTML='';$('page-title').textContent=(state.sessions.find(s=>s.thread_id===id)||{}).title||'文档问答';renderMessages();renderSources();renderPlan();renderActivities();await loadSessions();document.body.classList.remove('sidebar-open');scrollBottom();if(data.busy)toast('该会话仍在后台执行，请稍后重新打开。');}
async function loadHealth(){const h=await api('/api/health');state.health=h;$('connection').classList.remove('offline');$('connection').innerHTML='<i></i>'+(h.model_configured?'工作空间已连接':'待配置模型密钥');$('doc-count').textContent=h.documents;$('library-caption').textContent=h.documents+' 份文档 · '+h.chunks+' 个知识片段';$('welcome-count').textContent=h.documents?h.documents+' 份文档已就绪':'导入第一份文档，开始探索';$('model-label').textContent=h.model.toUpperCase();}
async function renderLibrary(){const data=await api('/api/documents');$('library-list-title').textContent='已导入文档 · '+data.items.length;$('document-list').innerHTML=data.items.length?data.items.map(d=>'<div class="document-item"><span class="doc-icon">'+icon('doc')+'</span><div><strong>'+escapeHTML(d.title)+'</strong><p>'+d.chunks+' 个片段 · ID '+escapeHTML(d.doc_id)+'</p></div><span class="doc-tag">已索引</span></div>').join(''):'<p class="panel-empty">知识库还是空的。上传一份文档，或为 docs 目录建立索引。</p>';}
async function openLibrary(){await renderLibrary();$('library-dialog').showModal();}
async function upload(file){if(!file)return;if(file.size>20*1024*1024){toast('文件不能超过 20 MB。',true);return;}const form=new FormData();form.append('file',file);const zone=$('upload-zone');zone.disabled=true;toast('正在导入 '+file.name+'，首次运行会加载本地向量模型…');try{const result=await api('/api/documents',{method:'POST',body:form});toast('已导入 '+result.title+' · '+result.chunks+' 个片段');await Promise.all([loadHealth(),renderLibrary()]);}catch(e){toast(e.message,true);}finally{zone.disabled=false;$('file-input').value='';}}
function selectTab(tab){document.querySelectorAll('[data-tab]').forEach(el=>el.classList.toggle('active',el.dataset.tab===tab));$('sources-panel').classList.toggle('hidden',tab!=='sources');$('activity-panel').classList.toggle('hidden',tab!=='activity');}
function toggleInspector(){if(window.innerWidth<=980){document.body.classList.toggle('inspector-open');document.body.classList.remove('inspector-collapsed');}else document.body.classList.toggle('inspector-collapsed');}

$('chat-form').onsubmit=e=>{e.preventDefault();send().catch(e=>toast(e.message,true));};
$('message-input').addEventListener('input',updateInput);
$('message-input').addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send().catch(e=>toast(e.message,true));}});
$('new-chat').onclick=()=>newSession().catch(e=>toast(e.message,true));
$('library-button').onclick=()=>openLibrary().catch(e=>toast(e.message,true));
$('chat-nav').onclick=()=>{document.body.classList.remove('sidebar-open');$('message-input').focus();};
$('sidebar-upload').onclick=$('attach-button').onclick=()=>{$('file-input').click();};
$('upload-zone').onclick=()=>$('file-input').click();$('file-input').onchange=e=>upload(e.target.files[0]);
for(const event of ['dragenter','dragover'])$('upload-zone').addEventListener(event,e=>{e.preventDefault();$('upload-zone').classList.add('dragover');});
for(const event of ['dragleave','drop'])$('upload-zone').addEventListener(event,e=>{e.preventDefault();$('upload-zone').classList.remove('dragover');if(event==='drop')upload(e.dataTransfer.files[0]);});
$('reindex-button').onclick=async()=>{const b=$('reindex-button');b.disabled=true;toast('正在为 docs 目录建立索引…');try{const result=await post('/api/knowledge/reindex',{});toast('索引完成 · '+result.items.length+' 份文档');await Promise.all([loadHealth(),renderLibrary()]);}catch(e){toast(e.message,true);}finally{b.disabled=false;}};
$('session-list').onclick=e=>{const b=e.target.closest('[data-session]');if(b)openSession(b.dataset.session).catch(e=>toast(e.message,true));};
$('messages').onclick=async e=>{const b=e.target.closest('[data-copy]');if(b){try{await navigator.clipboard.writeText(state.messages[Number(b.dataset.copy)].text);toast('回答已复制。');}catch{toast('浏览器未允许访问剪贴板。',true);}}};
document.querySelectorAll('[data-prompt]').forEach(b=>b.onclick=()=>send(b.dataset.prompt).catch(e=>toast(e.message,true)));
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>selectTab(b.dataset.tab));
document.querySelectorAll('[data-close-dialog]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
document.querySelectorAll('dialog').forEach(d=>d.addEventListener('click',e=>{if(e.target===d){const r=d.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)d.close();}}));
$('panel-button').onclick=toggleInspector;$('close-inspector').onclick=()=>{document.body.classList.add('inspector-collapsed');document.body.classList.remove('inspector-open');};
$('menu-button').onclick=()=>document.body.classList.toggle('sidebar-open');$('sidebar-backdrop').onclick=()=>document.body.classList.remove('sidebar-open');
$('settings-button').onclick=async()=>{try{await loadHealth();const h=state.health;const rows=[['对话模型',h.model],['模型密钥',h.model_configured?'已配置':'未配置'],['向量模型',h.embedding_model],['向量计算',h.embedding_provider||'本地'],['会话检查点',h.checkpoint],['文档元数据',h.database],['MCP 工具',h.mcp_tools.length+' 个已连接'],['知识片段',h.chunks+' 个']];$('settings-content').innerHTML=rows.map(([k,v])=>'<div class="setting-row"><span>'+escapeHTML(k)+'</span><span>'+escapeHTML(v)+'</span></div>').join('');$('settings-dialog').showModal();}catch(e){toast(e.message,true);}};
$('history-button').onclick=async()=>{if(!state.threadId){toast('开始对话后即可查看检查点。');return;}try{const data=await api('/history/'+encodeURIComponent(state.threadId));$('checkpoint-list').innerHTML='<div class="source-summary">最近 '+data.steps.length+' 个持久化检查点</div>'+data.steps.map(s=>'<div class="checkpoint-item">'+escapeHTML(s.next.length?'下一步：'+s.next.join(' → '):'执行完成')+' · '+s.messages+' 条消息<small>'+escapeHTML(new Date(s.created_at).toLocaleString('zh-CN'))+'</small></div>').join('');}catch(e){toast(e.message,true);}};
document.addEventListener('keydown',e=>{if(e.key.toLowerCase()==='n'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!['INPUT','TEXTAREA'].includes(document.activeElement.tagName)&&!document.querySelector('dialog[open]'))newSession().catch(e=>toast(e.message,true));});
(async()=>{try{await Promise.all([loadHealth(),loadSessions()]);const last=localStorage.getItem('zhiye-thread');if(last&&state.sessions.some(s=>s.thread_id===last))await openSession(last);updateInput();}catch(e){$('connection').classList.add('offline');$('connection').innerHTML='<i></i>服务未连接';toast(e.message,true);}})();
