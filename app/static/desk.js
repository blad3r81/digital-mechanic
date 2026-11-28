'use strict';
const desk={filter:'all',manuals:[],page:null};
const deskStatus=v=>{const s=[...v.sessions].sort((a,b)=>new Date(b.checked_at)-new Date(a.checked_at))[0];return {session:s,key:s.status==='check_failed'?'failed':s.status==='anomaly'&&s.anomaly_score>=.85?'quarantine':s.status};};
const deskLabels={normal:'Норма',anomaly:'Требует внимания',quarantine:'Карантин',failed:'Повторить запись'};
const originalWelcome=showWelcome;
showWelcome=function(){if(state.busy)return;$('fleet-view').hidden=true;originalWelcome();};
const originalRenderChat=renderChat;
renderChat=function(){originalRenderChat();$('fleet-view').hidden=true;const v=state.vehicles.find(v=>v.vehicle_id===state.chat?.vehicle_id);if(v){$('result-content').append(trendView(v));const mobile=node('details',undefined,'mobile-trend');mobile.append(node('summary','История проверок транспорта'),trendView(v));$('messages').append(mobile);}};
function trendView(v){
  const samples=[...v.sessions].sort((a,b)=>new Date(a.checked_at)-new Date(b.checked_at)).slice(-5);
  const box=node('section',undefined,'trend');box.append(node('h3','Последние проверки'));
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 280 124');svg.setAttribute('role','img');svg.setAttribute('aria-label',`Оценка отклонения для ${v.vehicle_id}. Пропуски означают сбой записи.`);
  const title=document.createElementNS(ns,'title');title.textContent='anomaly_score по последним проверкам';svg.append(title);
  for(const y of [16,60,104]){const line=document.createElementNS(ns,'line');for(const [k,val]of Object.entries({x1:28,x2:268,y1:y,y2:y,stroke:'#ccd0c4'}))line.setAttribute(k,val);svg.append(line);}
  let points=[];const flush=()=>{if(points.length>1){const line=document.createElementNS(ns,'polyline');line.setAttribute('points',points.join(' '));line.setAttribute('fill','none');line.setAttribute('stroke','currentColor');line.setAttribute('stroke-width','2');svg.append(line);}points=[];};
  for(const [i,s]of samples.entries()){const x=28+i*240/Math.max(1,samples.length-1);if(typeof s.anomaly_score!=='number'){flush();continue;}const y=104-s.anomaly_score*88;points.push(x+','+y);const circle=document.createElementNS(ns,'circle');for(const [k,val]of Object.entries({cx:x,cy:y,r:4,fill:'currentColor'}))circle.setAttribute(k,val);svg.append(circle);const label=document.createElementNS(ns,'text');label.setAttribute('x',x);label.setAttribute('y',Math.max(12,y-10));label.setAttribute('text-anchor','middle');label.setAttribute('font-size','12');label.setAttribute('fill','currentColor');label.textContent=s.anomaly_score.toFixed(2);svg.append(label);}flush();
  box.append(svg,node('p','anomaly_score · 0–1. Пропуск — сбой записи. Оценка не является вероятностью отказа.','trend-caption'));
  const details=node('details'),table=node('table'),head=node('tr');for(const label of ['Проверка','Дата','Оценка'])head.append(node('th',label));table.append(head);
  for(const s of samples){const tr=node('tr');tr.append(node('td',s.session_id),node('td',new Date(s.checked_at).toLocaleDateString('ru-RU')),node('td',s.anomaly_score==null?'Сбой':s.anomaly_score.toFixed(2)));table.append(tr);}
  details.append(node('summary','Данные проверок'),table);box.append(details);return box;
}
function renderFleet(){
  const filters=$('fleet-filters');filters.replaceChildren();
  const counts={all:state.vehicles.length,normal:0,anomaly:0,quarantine:0,failed:0};for(const v of state.vehicles)counts[deskStatus(v).key]++;
  for(const key of ['all','normal','anomaly','quarantine','failed']){const b=button(`${key==='all'?'Весь парк':deskLabels[key]} · ${counts[key]}`,()=>{desk.filter=key;renderFleet();},'fleet-filter');b.setAttribute('aria-pressed',String(desk.filter===key));filters.append(b);}
  const q=$('fleet-search').value.trim().toLowerCase(),list=$('fleet-list');list.replaceChildren();
  const priority={quarantine:0,anomaly:1,failed:2,normal:3};
  const vehicles=state.vehicles.filter(v=>(desk.filter==='all'||deskStatus(v).key===desk.filter)&&[v.vehicle_id,v.make,v.model,v.engine_model].join(' ').toLowerCase().includes(q)).sort((a,b)=>priority[deskStatus(a).key]-priority[deskStatus(b).key]||(deskStatus(b).session.anomaly_score||0)-(deskStatus(a).session.anomaly_score||0));
  if(!vehicles.length)list.append(node('p','По этому фильтру транспорта нет.','empty'));
  for(const v of vehicles){const {session,key}=deskStatus(v),b=button('',()=>startChat(v.vehicle_id,session.session_id),'fleet-row');
    const identity=node('span',undefined,'fleet-identity');identity.append(node('strong',`${v.make} · ${v.vehicle_id}`),node('span',[v.model,v.engine_model].filter(Boolean).join(' · ')));
    b.append(identity,node('span',deskLabels[key],'fleet-status '+key),node('span',`${session.session_id} · ${new Date(session.checked_at).toLocaleDateString('ru-RU')} · ${session.anomaly_score==null?'Нет оценки':session.anomaly_score.toFixed(2)}`,'fleet-last'));list.append(b);
  }
}
function openFleet(){if(state.busy)return;$('welcome').hidden=true;$('chat-view').hidden=true;$('fleet-view').hidden=false;renderFleet();sidebar(false);window.scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});}
async function openLibrary(){
  if(state.busy)return;
  try{
    if(!desk.manuals.length)desk.manuals=await api('manuals');
    const list=$('library-list');list.replaceChildren();
    for(const m of desk.manuals){const b=button('',async()=>{
      try{let v=state.vehicles.find(v=>v.vehicle_id===state.chat?.vehicle_id&&m.engines.includes(v.engine_model));
        if(!v){v=state.vehicles.find(v=>m.engines.includes(v.engine_model));if(!v)throw new Error('Для руководства нет транспорта в демоданных.');await startChat(v.vehicle_id,deskStatus(v).session.session_id);}
        $('library-dialog').close();openPage({manual_id:m.id,manual:m.title,pdf_page:1,pages:m.pages});
      }catch(error){fail(error);}
    },'library-item');b.append(node('strong',m.engines.join(' / ')),node('span',`${m.title} · ${m.pages} PDF-страниц`));list.append(b);}
    $('library-dialog').showModal();
  }catch(error){fail(error);}
}
const originalOpenPage=openPage;
openPage=function(source){desk.page=source;$('page-number').value=source.pdf_page;const total=source.pages||desk.manuals.find(m=>m.id===source.manual_id)?.pages;const number=$('page-number');if(total)number.max=total;else number.removeAttribute('max');$('page-prev').disabled=source.pdf_page<=1;$('page-next').disabled=!!total&&source.pdf_page>=total;originalOpenPage(source);};
function movePage(number){if(!desk.page||!Number.isInteger(number)||number<1)return;const max=Number($('page-number').max)||1000;if(number>max)return;openPage({...desk.page,pdf_page:number});}
$('page-prev').addEventListener('click',()=>movePage(desk.page.pdf_page-1));$('page-next').addEventListener('click',()=>movePage(desk.page.pdf_page+1));$('page-navigation').addEventListener('submit',e=>{e.preventDefault();movePage(Number($('page-number').value));});
$('open-fleet').addEventListener('click',openFleet);$('fleet-card').addEventListener('click',openFleet);$('fleet-back').addEventListener('click',showWelcome);$('fleet-search').addEventListener('input',renderFleet);$('open-library').addEventListener('click',openLibrary);$('library-card').addEventListener('click',openLibrary);
