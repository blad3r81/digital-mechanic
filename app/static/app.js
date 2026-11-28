'use strict';
const $=id=>document.getElementById(id);
const state={vehicles:[],chats:[],chat:null,busy:false,selected:new Set(),lastSpeech:''};
const voice=new window.MechanicVoice();
const node=(tag,text,className)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;if(className)el.className=className;return el;};
function button(text,action,className='quiet') {const el=node('button',text,className);el.type='button';el.addEventListener('click',action);return el;}
function fail(error) {$('error').hidden=false;$('error').textContent=error.message || 'Действие не выполнено. Повторите попытку.';}
async function api(path,options={}) {
  const response=await fetch('/api/'+path,{...options,headers:{'Content-Type':'application/json',...options.headers}});
  let data;try{data=await response.json();}catch{throw new Error('Сервер вернул неполный ответ. Повторите попытку.');}
  if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Запрос не выполнен. Проверьте выбранный транспорт и повторите попытку.');
  return data;
}
function sidebar(open) {
  const panel=$('sidebar'),restore=panel.contains(document.activeElement);
  panel.classList.toggle('open',open);panel.inert=!open;
  $('menu').setAttribute('aria-expanded',String(open));$('history-backdrop').hidden=!open;
  if(open)$('sidebar-close').focus();else if(restore)$('menu').focus();
}
function showWelcome() {if(state.busy)return;state.chat=null;state.selected.clear();$('chat-view').hidden=true;$('welcome').hidden=false;sidebar(false);renderHistory();}
function fillVehicles() {
  $('vehicle').replaceChildren(...state.vehicles.map(v=>{const o=node('option',`${v.garage_no} · ${[v.make,v.model].filter(Boolean).join(' ')} · ${v.vehicle_id}`);o.value=v.vehicle_id;return o;}));
  fillSessions();
}
function fillSessions(sessionId) {
  const v=state.vehicles.find(v=>v.vehicle_id===$('vehicle').value);if(!v)return;
  $('session').replaceChildren(...v.sessions.map(s=>{const o=node('option',`${s.session_id} · ${new Date(s.checked_at).toLocaleDateString('ru-RU')}`);o.value=s.session_id;return o;}));
  if(sessionId)$('session').value=sessionId;
}
async function startChat(vehicleId,sessionId) {
  if(state.busy)return;
  try {
    state.chat=await api('chats',{method:'POST',body:JSON.stringify({vehicle_id:vehicleId || $('vehicle').value,session_id:sessionId || $('session').value})});
    state.selected.clear();renderChat();await refreshHistory();sidebar(false);
  }catch(error){fail(error);}
}
async function refreshHistory() {state.chats=await api('chats');renderHistory();}
function renderHistory() {
  const history=$('history');history.replaceChildren();
  if(!state.chats.length){history.append(node('p','Здесь будет ваша история разговоров','empty'));return;}
  for(const chat of state.chats) {
    const v=state.vehicles.find(v=>v.vehicle_id===chat.vehicle_id);
    const row=node('div',undefined,'history-row');
    const link=button('',async()=>{
      if(state.busy)return;
      try{state.chat=await api('chats/'+chat.id);state.selected.clear();renderChat();renderHistory();sidebar(false);}catch(error){fail(error);}
    },'history-chat');
    const stamp=new Date(chat.created*1000).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
    link.append(node('strong',v?`${v.make} · ${v.vehicle_id}`:chat.vehicle_id),node('span',`${chat.session_id} · ${stamp}`));
    if(state.chat?.id===chat.id)link.setAttribute('aria-current','page');
    const remove=button('×',async()=>{
      if(state.busy)return;
      const dialog=$('delete-dialog');$('delete-chat-name').textContent=`${chat.vehicle_id} / ${chat.session_id}`;
      $('delete-confirm').onclick=async()=>{try{await api('chats/'+chat.id,{method:'DELETE'});dialog.close();if(state.chat?.id===chat.id)showWelcome();await refreshHistory();}catch(error){fail(error);}};
      dialog.showModal();
    },'history-delete');remove.setAttribute('aria-label',`Удалить разговор ${chat.vehicle_id} ${chat.session_id}`);
    row.append(link,remove);history.append(row);
  }
}
function sourceCard(source,selectable=true) {
  const card=node('article',undefined,'source-entry');
  const open=button('',()=>openPage(source),'source-card');
  open.append(node('strong',source.manual),node('span',`PDF · страница ${source.pdf_page}`));card.append(open);
  const details=node('details');details.append(node('summary','Показать фрагмент'),node('blockquote',source.quote,'source-quote'));card.append(details);
  if(selectable) {
    const label=node('label',undefined,'select-source');const check=node('input');check.type='checkbox';check.checked=state.selected.has(source.chunk_id);
    check.addEventListener('change',()=>{if(check.checked)state.selected.add(source.chunk_id);else state.selected.delete(source.chunk_id);});
    label.append(check,document.createTextNode('Использовать в заявке'));card.append(label);
  }
  return card;
}
function diagnosisCard(output,compact=false) {
  const d=output.result;const card=node('section',undefined,'verdict status-'+d.status);
  const labels={normal:'Значимых отклонений нет',anomaly:'Обнаружено отклонение',check_failed:'Проверка не выполнена'};
  card.append(node(compact?'h3':'h2',labels[d.status] || d.status));
  if(d.status==='anomaly')card.append(node('p',d.anomaly_title),node('p',d.description));
  else card.append(node('p',output.text));
  if(d.status!=='check_failed') {
    const stats=node('div',undefined,'stats');
    for(const [label,value] of [['Оценка отклонения',d.anomaly_score],['Уверенность ML',d.confidence]]) {
      if(value===null || value===undefined)continue;const item=node('div',undefined,'stat');item.append(node('span',label),node('strong',Number(value).toFixed(2)));stats.append(item);
    }card.append(stats);
  }
  card.append(node('p',`${output.engine_model} · ${d.session_id}`,'metadata'));
  if(!compact)card.append(node('p',output.limitation,'metadata'));
  return card;
}
function outputView(output) {
  const box=node('div');
  if(output.kind==='agent') {for(const item of output.outputs || [])box.append(outputView(item));if(output.text)box.append(node('p',output.text));return box;}
  if(output.kind==='diagnosis') {box.append(diagnosisCard(output));state.lastSpeech=output.text;}
  else if(output.kind==='history') {
    box.append(node('p',output.text));
    if(typeof trendView==='function')box.append(trendView({vehicle_id:output.vehicle_id,sessions:output.sessions}));
    const list=node('ul');for(const s of output.sessions || [])list.append(node('li',`${s.session_id} · ${new Date(s.checked_at).toLocaleDateString('ru-RU')} · ${s.status==='check_failed'?'Сбой записи':s.status==='normal'?'Норма':s.anomaly_title} · ${s.anomaly_score==null?'без оценки':s.anomaly_score.toFixed(2)}`));box.append(list);
    box.append(node('p',output.tickets?.length?'Созданные заявки: '+output.tickets.map(t=>t.ticket_id).join(', '):'Созданных заявок в этом профиле пока нет.'));
  }
  else if(output.kind==='sources' || output.kind==='answer') {
    if(output.text)box.append(node('p',output.text));
    const labels={causes:'Вероятные причины',risks:'Риски',checks:'Что проверить',repair:'Возможные действия'};
    if(output.claims?.length) {
      for(const kind of Object.keys(labels)) {
        const claims=output.claims.filter(c=>c.kind===kind);if(!claims.length)continue;
        const section=node('section',undefined,'grounded-section');section.append(node('h3',labels[kind]));
        for(const claim of claims) {
          if(claim.verbatim)section.append(node('p','Дословно из руководства','metadata'));
          section.append(node(claim.verbatim?'blockquote':'p',claim.text,claim.verbatim?'source-quote':undefined));
          const refs=node('div',undefined,'claim-references');
          for(const source of claim.sources || [])refs.append(button(`${source.manual} · PDF ${source.pdf_page}`,()=>openPage(source),'quiet'));
          section.append(refs);
        }box.append(section);
      }
    }
    for(const source of output.evidence || [])box.append(sourceCard(source));
    if(output.kind==='answer' && !state.lastSpeech)state.lastSpeech=[output.text,output.evidence?.[0]?.quote?.replace(/\s+/g,' ')].filter(Boolean).join(' ').slice(0,800);
  } else if(output.kind==='draft') {
    const payload=output.payload;const card=node('section',undefined,'verdict');
    card.append(node('h3','Заявка готова к проверке'),node('p',payload.conclusion),node('p',`Приоритет: ${{low:'низкий',medium:'средний',high:'высокий'}[payload.urgency]}`,'metadata'));
    const details=node('details');details.append(node('summary','Состав заявки'),node('pre',JSON.stringify(payload,null,2),'draft-json'));card.append(details);
    const record=state.chat.drafts?.find(d=>d.id===output.draft_id);
    if(record?.status==='created')card.append(node('p',`Создана заявка ${record.ticket_id}`,'ticket'));
    else if(record && record.status!=='pending')card.append(node('p','Результат отправки требует проверки. Повторная отправка заблокирована.'));
    else {const confirm=button('Подтвердить и отправить',()=>runAction({action:'confirm',draft_id:output.draft_id}),'primary');confirm.disabled=state.busy;card.append(confirm);}
    card.append(node('p','До подтверждения заявка не отправляется.','metadata'));box.append(card);
  } else if(output.kind==='ticket') {box.append(node('h3',`Заявка ${output.ticket_id}`,'ticket'),node('p',output.text));state.lastSpeech=`Заявка ${output.ticket_id} зарегистрирована.`;}
  else box.append(node('p',output.text || 'Результат сохранён.'));
  return box;
}
function renderChat() {
  if(!state.chat)return;
  $('welcome').hidden=true;$('chat-view').hidden=false;
  $('vehicle').value=state.chat.vehicle_id;fillSessions(state.chat.session_id);
  const messages=$('messages');messages.replaceChildren();state.lastSpeech='';
  if(!state.chat.messages.length)messages.append(node('p','Выберите проверку и получите результат диагностики или задайте вопрос по руководству.','empty'));
  for(const message of state.chat.messages) {
    const article=node('article',undefined,'message '+message.role);article.append(node('div',message.role==='user'?'ВЫ':'ЦИФРОВОЙ МЕХАНИК','speaker'));
    article.append(message.role==='user'?node('p',message.content.text):outputView(message.content));messages.append(article);
  }
  const diagnosis=state.chat.state.diagnosis;
  const panel=$('result-content');panel.replaceChildren();
  if(diagnosis)panel.append(diagnosisCard({result:diagnosis,engine_model:state.vehicles.find(v=>v.vehicle_id===state.chat.vehicle_id)?.engine_model,text:diagnosis.status==='check_failed'?'Повторите запись. Заключение о двигателе не формируется.':diagnosis.status==='normal'?'Продолжайте обслуживание по регламенту.':'Требуется проверка механиком.'},true));
  else panel.append(node('p','Результат появится после запроса диагностики.','empty'));
  const sources=state.chat.state.evidence || [];
  if(sources.length) {panel.append(node('h3','Источники'));for(const source of sources.slice(-3))panel.append(sourceCard(source,false));}
  const latestDraft=state.chat.drafts?.at(-1);
  if(latestDraft)panel.append(outputView({kind:'draft',draft_id:latestDraft.id,payload:latestDraft.payload}));
  if(diagnosis?.status==='anomaly' && sources.length) {
    const draft=button('Подготовить заявку',()=>{
      if(!state.selected.size){fail(new Error('Выберите подтверждающий фрагмент в сообщениях.'));return;}
      runAction({action:'chat',text:'Подготовь заявку на дефектовку. Используй выбранные источники chunk_ids: '+[...state.selected].join(', ')+'. Отправку я подтвержу отдельно.'});
    },'primary');draft.disabled=state.busy;panel.append(draft);
    const mobileDraft=draft.cloneNode(true);mobileDraft.addEventListener('click',()=>draft.click());mobileDraft.classList.add('inline-draft');messages.append(mobileDraft);
  }
  if(state.lastSpeech)messages.append(button('Озвучить краткий ответ',()=>{try{voice.speak(state.lastSpeech);$('voice-dialog').showModal();}catch(error){fail(error);}},'quiet speak-answer'));
  messages.scrollTop=messages.scrollHeight;
}
function setBusy(value) {
  state.busy=value;$('composer').setAttribute('aria-busy',String(value));
  for(const id of ['diagnose','vehicle','session','new-chat'])$(id).disabled=value;
  $('composer').querySelector('[type="submit"]').disabled=value;
}
async function runAction(request) {
  if(state.busy || !state.chat)return;
  $('error').hidden=true;const chatId=state.chat.id;const typedAtStart=$('prompt').value;setBusy(true);
  const pending=node('div','Механик разбирается в запросе…','pending');pending.setAttribute('role','status');$('messages').append(pending);pending.scrollIntoView({block:'nearest'});
  try {
    const output=await api(`chats/${chatId}/actions`,{method:'POST',body:JSON.stringify(request)});
    state.chat=await api('chats/'+chatId);
    if(output.kind!=='unavailable' && $('prompt').value===typedAtStart && (request.text===typedAtStart || request.text?.endsWith(': '+typedAtStart)))$('prompt').value='';
    setBusy(false);renderChat();await refreshHistory();
    const results=output.kind==='agent'?output.outputs||[]:[output];
    if(results.some(item=>item.kind==='diagnosis')) {
      const cards=$('messages').querySelectorAll('.message.assistant .verdict');const card=cards[cards.length-1];
      if(card)$('messages').scrollTop+=card.getBoundingClientRect().top-$('messages').getBoundingClientRect().top-16;
    }
  }catch(error){setBusy(false);fail(error);}
  finally {pending.remove();setBusy(false);}
}
function openPage(source) {$('page-title').textContent=`${source.manual} · PDF ${source.pdf_page}`;$('page-image').alt=`${source.manual}, PDF-страница ${source.pdf_page}`;$('page-image').src=`/api/manuals/${encodeURIComponent(source.manual_id)}/pages/${source.pdf_page}?chat_id=${encodeURIComponent(state.chat.id)}`;$('page-dialog').showModal();}
$('close-page').addEventListener('click',()=>$('page-dialog').close());
$('page-image').addEventListener('error',()=>fail(new Error('Не удалось открыть оригинал страницы. Повторите попытку.')));
$('new-chat').addEventListener('click',showWelcome);
$('menu').addEventListener('click',()=>sidebar(!$('sidebar').classList.contains('open')));
$('sidebar-close').addEventListener('click',()=>sidebar(false));
$('history-backdrop').addEventListener('click',()=>sidebar(false));
document.addEventListener('focusin',event=>{if($('sidebar').classList.contains('open')&&!$('sidebar').contains(event.target))$('sidebar-close').focus();});
document.addEventListener('keydown',event=>{if(event.key==='Escape')sidebar(false);});
$('privacy').addEventListener('click',()=>$('privacy-dialog').showModal());
document.querySelectorAll('[data-close]').forEach(el=>el.addEventListener('click',()=>$(el.dataset.close).close()));
$('vehicle').addEventListener('change',()=>{fillSessions();startChat();});
$('session').addEventListener('change',()=>startChat());
$('diagnose').addEventListener('click',()=>runAction({action:'chat',text:'Получи результат диагностики выбранной проверки. Для отклонения найди рекомендуемые проверки в руководстве.'}));
$('composer').addEventListener('submit',event=>{event.preventDefault();const text=$('prompt').value.trim();if(text)runAction({action:'chat',text:$('search-mode').checked?'Найди ответ по руководству выбранного двигателя: '+text:text});});
$('prompt').addEventListener('keydown',event=>{if(event.key==='Enter' && !event.shiftKey && !event.isComposing){event.preventDefault();$('composer').requestSubmit();}});
document.querySelectorAll('[data-scenario]').forEach(el=>el.addEventListener('click',async()=>{
  if(state.busy || !state.vehicles.length)return;
  const desired=el.dataset.scenario==='failed'?'check_failed':'anomaly';
  let vehicle=state.vehicles.find(v=>v.engine_model==='ЯМЗ-236М2' && v.sessions.some(s=>s.status===desired)) || state.vehicles.find(v=>v.sessions.some(s=>s.status===desired));
  const session=vehicle.sessions.find(s=>s.status===desired);await startChat(vehicle.vehicle_id,session.session_id);
  if(el.dataset.scenario==='manual'){$('prompt').value='Какие проверки давления масла описаны в руководстве?';$('prompt').focus();}
  else await runAction({action:'chat',text:'Получи результат диагностики выбранной проверки. Если обнаружено отклонение, найди рекомендуемые проверки в руководстве.'});
}));
function refreshVoices() {
  const voices=voice.voices();$('voices').replaceChildren(...voices.map(v=>{const option=node('option',v.name);option.value=v.voiceURI;return option;}));
  if(voices.some(v=>v.voiceURI===voice.voiceURI))$('voices').value=voice.voiceURI;
  $('voice-preview').disabled=!voices.length;
  $('voice-status').textContent=voices.length?`Русских голосов на устройстве: ${voices.length}.`:'Русский голос пока недоступен. Можно пользоваться текстовым ответом.';
}
voice.addEventListener('voices',refreshVoices);
voice.addEventListener('state',event=>{$('orb').className='orb '+event.detail.value;$('voice-status').textContent=event.detail.text;$('dictate').textContent=event.detail.value==='listening'?'Остановить запись':'Диктовка';});
let transcriptPrefix='';
voice.addEventListener('transcript',event=>{const text=[transcriptPrefix,event.detail.text].filter(Boolean).join(' ');$('prompt').value=text.slice(0,2000);$('voice-transcript').value=$('prompt').value;});
$('voice-transcript').addEventListener('input',()=>$('prompt').value=$('voice-transcript').value.slice(0,2000));
$('voice-settings').addEventListener('click',()=>{refreshVoices();$('voice-transcript').value=$('prompt').value;$('voice-dialog').showModal();});
$('voices').addEventListener('change',()=>{voice.voiceURI=$('voices').value;});
$('volume').addEventListener('input',()=>{voice.volume=Number($('volume').value);});
$('voice-preview').addEventListener('click',()=>{try{voice.speak('Проверка завершена. Откройте руководство и подтвердите дальнейшие действия.');}catch(error){$('voice-status').textContent=error.message;}});
$('voice-stop').addEventListener('click',()=>{voice.stopSpeaking();voice.stop();});
$('voice-dialog').addEventListener('close',()=>{voice.stopSpeaking();voice.stop();});
$('dictate').addEventListener('click',async()=>{
  if(voice.stream || voice.starting){await voice.stop();return;}
  transcriptPrefix=$('prompt').value.trim();$('voice-transcript').value=transcriptPrefix;$('voice-dialog').showModal();
  try{await voice.start();}catch(error){$('voice-status').textContent=error.message;}
});
async function init() {
  try {
    const [health,vehicles]=await Promise.all([api('health'),api('vehicles')]);state.vehicles=vehicles;fillVehicles();await refreshHistory();
    $('connection').textContent=health.model_configured?(health.model_provider==='proxyapi'?'Claude · ProxyAPI':health.model_provider==='gigachat'?'GigaChat · Freemium':'Модель настроена'):'Модель не настроена';
    if(health.manuals_indexed!==6)$('connection').textContent+=' · проверьте руководства';
    refreshVoices();
  }catch(error){$('connection').textContent='Нет связи с сервером';$('welcome').prepend(node('p',error.message,'startup-error'));}
}
init();
