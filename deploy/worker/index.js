// Independent hosted runtime. Documents are provisioned to private R2, never bundled.
const TTL=30*86400, MODEL='anthropic/claude-haiku-5-5';
const now=()=>Date.now()/1000;
const id=()=>crypto.randomUUID().replaceAll('-','');
const json=(body,status=200)=>new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json; charset=utf-8'}});
function fail(status,text){throw Object.assign(new Error(text),{status});}
const plain=s=>String(s??'').replace(/([А-Яа-яЁё])-\s*\n\s*(?=[А-Яа-яЁё])/gu,'$1').replace(/\s+/g,' ').trim();
const STOP=new Set('какой какая какие как что это при для или по на из от до со не его если можно почему чем нужно сколько двигатель двигателя двигателе руководство ремонт проверки проверить'.split(' '));
const ROOTS=['крыш','подшип','коренн','давлен','масл','зазор','клапан','затяж','затяг','теплов','форсунк','топлив','вкладыш','охлажд','перегрев','смаз','дым','выхлоп'];
export function tokens(s){return (s.toLowerCase().replace(/(?<=[а-яё])-\s*\n\s*(?=[а-яё])/g,'').replaceAll('ё','е').match(/[а-яёa-z0-9]+/g)||[]).filter(w=>w.length>2&&!STOP.has(w)).map(w=>ROOTS.find(root=>w.startsWith(root))||w.slice(0,6));}
export function relevance(query,text){
  const q=query.toLowerCase(),t=text.toLowerCase().replace(/\s+/g,' ');let factor=1;
  if(q.includes('давлен')&&q.includes('масл')){
    if(/давлен[а-я]*\s+масл[а-я]*/.test(t))factor*=1.7;
    if(t.includes('систем')&&(t.includes('смаз')||t.includes('маслян')))factor*=1.25;
    if(t.includes('датчик')&&!q.includes('датчик'))factor*=.65;
    if(t.includes('фильтр')&&t.includes('герметич')&&!q.includes('фильтр'))factor*=.5;
  }
  if(/рис\.\s*\d/.test(t)&&['1 –','1–','1 -','1-'].some(s=>t.includes(s)))factor*=.65;
  if((q.includes('затяж')||q.includes('затяг'))&&/момент[а-я]*\s+затяж/.test(t))factor*=1.4;
  return factor;
}
const ALIASES={'затяж':'затяж момент затяг','клапан':'клапан зазор','масл':'масл давлен смаз','топлив':'топлив форсунк насос','вкладыш':'вкладыш подшипник','коренн':'коренн подшипник','перегрев':'перегрев охлажд','грм':'газораспредел цепь натяж'};
const FAULT_TERMS={F01:['клапан','коромысл','газораспредел'],F02:['масл','смаз','вкладыш','подшипник'],F03:['перегрев','охлажд','прокладк','температур'],F04:['ремн','ремен','шкив'],F05:['генератор','заряд','электрооборуд'],F06:['сцеплен'],F07:['коробк','передач'],F08:['топлив','форсунк','впрыск','тнвд'],F09:['турб','наддув'],F10:['компрессор','гидроусил','рулев','гур'],F11:['рециркуляц','egr','егр'],F12:['зажиган','свеч','искр'],F13:['бензин','топлив','форсунк','карбюратор'],F14:['цеп','натяжител','газораспредел']};
let corpusPromise,corpusCreated=0;
async function corpus(env){
  if(corpusPromise&&Date.now()-corpusCreated>60000)corpusPromise=null;
  if(!corpusPromise)corpusCreated=Date.now();
  if(!corpusPromise)corpusPromise=(async()=>{
    const read=async key=>{const obj=await env.BUCKET.get(key);if(!obj)fail(503,'База руководств ещё загружается.');return obj.json();};
    const [config,raw,rows]=await Promise.all([read('private/config.json'),read('private/vehicles.json'),read('private/chunks.json')]);
    const df={};let total=0;
    for(const r of rows){const counts={};for(const t of r.terms)counts[t]=(counts[t]||0)+1;r.dl=r.terms.length;total+=r.dl;r.terms=counts;for(const t of Object.keys(counts))df[t]=(df[t]||0)+1;}
    return {config,vehicles:Object.fromEntries(raw.vehicles.map(v=>[v.vehicle_id,v])),rows,df,avg:total/rows.length};
  })().catch(e=>{corpusPromise=null;throw e;});
  return corpusPromise;
}
export function search(c,engine,query,limit=5){
  const allowed=new Set(c.config.manuals.filter(m=>m.engines.includes(engine)).map(m=>m.id));
  const original=new Set(tokens(query));if(!original.size)return [];
  const expanded=new Set(original);for(const [k,v]of Object.entries(ALIASES))if(query.toLowerCase().includes(k))for(const t of tokens(v))expanded.add(t);
  const ranked=[];const n=c.rows.length;
  for(const r of c.rows){if(!allowed.has(r.manual_id))continue;const matched=[...original].filter(t=>r.terms[t]);if(matched.length<Math.min(2,original.size))continue;
    let score=0;for(const t of expanded){const tf=r.terms[t]||0;if(tf)score+=Math.log(1+(n-(c.df[t]||0)+.5)/((c.df[t]||0)+.5))*tf*2.2/(tf+1.2*(.25+.75*r.dl/c.avg));}
    score*=matched.length/original.size*relevance(query,r.text);if(score>1.5)ranked.push([score,r]);
  }
  ranked.sort((a,b)=>b[0]-a[0]);const out=[],seen=new Set();
  for(const [score,r]of ranked){const k=r.manual_id+':'+r.page;if(seen.has(k))continue;seen.add(k);const visual=r.text.startsWith('[Распознано OCR:');out.push({chunk_id:r.id,manual_id:r.manual_id,manual:r.title,pdf_page:r.page,quote:visual?'Сканированная таблица на оригинале страницы. Численные значения автоматического OCR не используются как норматив; откройте PDF-страницу для проверки.':r.text.trim(),requires_visual_check:visual,score:Math.round(score*1000)/1000,url:`/api/manuals/${r.manual_id}/pages/${r.page}`});if(out.length>=limit)break;}return out;
}
async function run(db,sql,...values){return db.prepare(sql).bind(...values).run();}
async function first(db,sql,...values){return db.prepare(sql).bind(...values).first();}
async function all(db,sql,...values){return (await db.prepare(sql).bind(...values).all()).results;}
async function save(env,chat){await run(env.DB,'UPDATE chats SET state=? WHERE id=?',JSON.stringify(chat.state),chat.id);}
async function message(env,chat,role,content){await run(env.DB,'INSERT INTO messages(chat_id,role,content,created) VALUES(?,?,?,?)',chat.id,role,JSON.stringify(content),now());}
function pair(c,vehicle,session){const v=c.vehicles[vehicle];if(!v||!v.sessions.some(s=>s.session_id===session))fail(404,'Машина или проверка не найдена.');return v;}
async function getChat(env,owner,chatId){
  const row=await first(env.DB,'SELECT * FROM chats WHERE id=? AND owner=? AND expires>?',chatId,owner,now());if(!row)fail(404,'Диалог не найден или срок хранения истёк.');
  row.state=JSON.parse(row.state);row.messages=(await all(env.DB,'SELECT role,content,created FROM messages WHERE chat_id=? ORDER BY id',chatId)).map(m=>({...m,content:JSON.parse(m.content)}));
  row.drafts=(await all(env.DB,'SELECT * FROM drafts WHERE chat_id=? ORDER BY created',chatId)).map(d=>({...d,payload:JSON.parse(d.payload)}));return row;
}
async function cleanup(env){await env.DB.batch([
  env.DB.prepare('DELETE FROM messages WHERE chat_id IN(SELECT id FROM chats WHERE expires<=?)').bind(now()),
  env.DB.prepare('DELETE FROM drafts WHERE chat_id IN(SELECT id FROM chats WHERE expires<=?)').bind(now()),
  env.DB.prepare('DELETE FROM chats WHERE expires<=?').bind(now()),
  env.DB.prepare('DELETE FROM mock_tickets WHERE created<=?').bind(now()-TTL)
]);}
async function postService(url,body,env){
  const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Mechanic-Service':env.SERVICE_TOKEN},body:JSON.stringify(body),signal:AbortSignal.timeout(20000)});
  if(!r.ok)fail(502,'Тестовый сервис недоступен или отклонил данные.');return {status:r.status,data:await r.json()};
}
async function diagnose(env,c,chat,origin){
  const v=pair(c,chat.vehicle_id,chat.session_id);
  let d;try{d=(await postService((env.MOCK_ML_URL||origin+'/mock-ml')+'/diagnose',{vehicle_id:chat.vehicle_id,session_id:chat.session_id},env)).data;}catch{fail(502,'Сервис диагностики недоступен.');}
  if(d.vehicle_id!==chat.vehicle_id||d.session_id!==chat.session_id||!['normal','anomaly','check_failed'].includes(d.status)||!['good','warning','bad'].includes(d.signal_quality)||typeof d.description!=='string'||typeof d.model_version!=='string')fail(502,'Неверный результат диагностики.');
  let text;
  if(d.status==='check_failed'){Object.assign(d,{anomaly_type:null,anomaly_title:null,anomaly_score:null,confidence:null});text='Проверка не выполнена. Заключение о двигателе не формируется. Повторите запись.';}
  else{if(![d.anomaly_score,d.confidence].every(n=>typeof n==='number'&&n>=0&&n<=1))fail(502,'Неверные показатели диагностики.');
    if(d.status==='normal'){if(d.anomaly_type!==null||d.anomaly_title!==null)fail(502,'Противоречивый результат диагностики.');text='Значимых отклонений не обнаружено. Продолжайте эксплуатацию по регламенту ТО.';}
    else{if(!/^F(0[1-9]|1[0-4])$/.test(d.anomaly_type)||!d.anomaly_title||d.signal_quality==='bad')fail(502,'Противоречивый результат диагностики.');text='Предполагаемое отклонение: '+d.anomaly_title+'. Требуется проверка механиком.';}}
  chat.state.diagnosis=d;chat.state.evidence=[];await save(env,chat);
  return {kind:'diagnosis',text,result:d,engine_model:v.engine_model,synthetic:true,limitation:'confidence — уверенность ML в результате проверки, а не вероятность конкретной поломки. Данные Mock ML синтетические.'};
}
async function searchTool(env,c,chat,query){
  if(typeof query!=='string'||!query.trim()||query.length>2000)fail(422,'Введите технический вопрос длиной до 2000 символов.');
  const engine=pair(c,chat.vehicle_id,chat.session_id).engine_model;const evidence=search(c,engine,query);
  const known=new Map((chat.state.evidence||[]).map(e=>[e.chunk_id,e]));for(const e of evidence)known.set(e.chunk_id,e);
  chat.state.evidence=[...known.values()].slice(-20);await save(env,chat);
  return {kind:'sources',query,engine_model:engine,evidence,text:evidence.length?'Найдены фрагменты руководства. Проверьте контекст и таблицы на оригинале страницы.':'В руководствах для этого двигателя достаточных данных не найдено. Норматив или разрешение на движение не сформированы; требуется дефектовка.'};
}
async function historyTool(env,c,owner,chat){
  const v=c.vehicles[chat.vehicle_id],selected=v.sessions.find(s=>s.session_id===chat.session_id);
  const sessions=v.sessions.filter(s=>s.checked_at<=selected.checked_at).map(s=>Object.fromEntries(['session_id','checked_at','status','anomaly_type','anomaly_title','anomaly_score','description'].map(k=>[k,s[k]])));
  const tickets=await all(env.DB,"SELECT d.ticket_id,d.created FROM drafts d JOIN chats c ON c.id=d.chat_id WHERE c.owner=? AND c.vehicle_id=? AND c.expires>? AND d.status='created' ORDER BY d.created DESC LIMIT 5",owner,chat.vehicle_id,now());
  return {kind:'history',vehicle_id:v.vehicle_id,engine_model:v.engine_model,sessions,tickets,text:'История из vehicles.json организаторов и заявки этого гостевого профиля. Динамика anomaly_score не подтверждает конкретную поломку и не является вероятностью отказа.'};
}
async function draft(env,chat,args){
  const d=chat.state.diagnosis||{};if(d.status!=='anomaly')fail(409,'Заявка допустима только после результата «отклонение».');
  const urgency=args.urgency||'medium';if(!['low','medium','high'].includes(urgency))fail(422,'Неверный приоритет.');
  const ids=args.chunk_ids;const evidence=new Map((chat.state.evidence||[]).map(e=>[e.chunk_id,e]));
  if(!Array.isArray(ids)||!ids.length||ids.length>10||ids.some(i=>!Number.isInteger(i)||!evidence.has(i)))fail(422,'Сначала найдите и выберите подтверждающие фрагменты руководства.');
  const selected=[...new Set(ids)].map(i=>evidence.get(i));const source=selected.map(e=>e.quote).join('\n');
  if(selected.some(e=>e.requires_visual_check||!(FAULT_TERMS[d.anomaly_type]||[]).some(t=>e.quote.toLowerCase().includes(t))))fail(422,'Выбранные источники не подтверждают проверки по текущему типу отклонения. Найдите подходящую процедуру; таблицу OCR сначала проверьте на оригинале.');
  const ops=args.operations?.length?args.operations:['Дефектовка по руководству: '+selected[0].quote];const parts=args.spare_parts||[];
  if(!Array.isArray(ops)||ops.some(o=>typeof o!=='string'||o.trim().length<8||!source.includes(o.replace(/^Дефектовка по руководству: /,''))))fail(422,'Работы должны подтверждаться выбранным фрагментом руководства.');
  if(!Array.isArray(parts)||parts.some(p=>typeof p!=='string'||p.trim().length<3||!source.includes(p)))fail(422,'Запчасти не подтверждены источником.');
  const payload={vehicle_id:chat.vehicle_id,session_id:chat.session_id,anomaly_type:d.anomaly_type,conclusion:'Предполагаемое отклонение: '+d.anomaly_title+'. Признаки Mock ML: '+d.description+'. Требуется дефектовка, причина не подтверждена.',urgency,operations:ops,spare_parts:parts,references:selected.map(e=>({manual:e.manual,pdf_page:e.pdf_page}))};
  const draft_id=id();await run(env.DB,'INSERT INTO drafts VALUES(?,?,?,?,?,?)',draft_id,chat.id,JSON.stringify(payload),'pending',null,now());
  return {kind:'draft',draft_id,payload,text:'Проверьте состав заявки. Отправка произойдёт только после отдельного подтверждения. Приоритет выбран для дефектовки и не является оценкой вероятности отказа.'};
}
async function confirm(env,chat,draftId,origin){
  const row=await first(env.DB,'SELECT * FROM drafts WHERE id=? AND chat_id=?',draftId,chat.id);if(!row)fail(404,'Черновик не найден.');
  if(row.status==='created')return {kind:'ticket',ticket_id:row.ticket_id,text:'Заявка уже создана.'};
  if(row.status!=='pending')fail(409,'Статус отправки требует проверки. Повторная отправка заблокирована.');
  const payload=JSON.parse(row.payload);if(chat.state.diagnosis?.status!=='anomaly'||chat.state.diagnosis.anomaly_type!==payload.anomaly_type)fail(409,'Диагностика изменилась. Подготовьте новый черновик.');
  const changed=await run(env.DB,"UPDATE drafts SET status='sending' WHERE id=? AND status='pending'",draftId);if(changed.meta.changes!==1)fail(409,'Заявка уже отправляется.');
  let receipt;try{const r=await postService((env.MOCK_TOIR_URL||origin+'/mock-toir')+'/tickets',payload,env);receipt=r.data;if(r.status!==201||receipt.status!=='created'||typeof receipt.ticket_id!=='string'||!receipt.ticket_id.trim())throw Error();}
  catch{await run(env.DB,"UPDATE drafts SET status='unknown' WHERE id=?",draftId);fail(502,'ТОиР не подтвердил создание. Результат отправки неизвестен; автоматический повтор отключён.');}
  await run(env.DB,"UPDATE drafts SET status='created',ticket_id=? WHERE id=?",receipt.ticket_id,draftId);
  return {kind:'ticket',ticket_id:receipt.ticket_id,payload,text:'Заявка зарегистрирована в Mock ТОиР.'};
}
async function complete(env,owner,messages,definitions){
  if(!env.MODEL_API_KEY)fail(503,'Модель ещё не подключена к стенду.');
  const payload={model:MODEL,messages,max_tokens:4096,reasoning_effort:'minimal',temperature:0,tools:definitions,tool_choice:'auto',response_format:{type:'json_object'}};
  const body=JSON.stringify(payload);const estimate=(new TextEncoder().encode(body).length+4096)*30+4096*150;
  if(new TextEncoder().encode(body).length>90000)fail(422,'Контекст слишком большой для выбранного тарифного предела. Начните новый разговор или сузьте вопрос. Запрос к модели не отправлен.');
  const budget=Math.min(400,Number(env.MODEL_PAID_BUDGET_RUB||0))*1e6;const rid=id();
  // One conditional INSERT makes concurrent reservations atomic across isolates.
  const reserved=await run(env.DB,"INSERT INTO spend(id,micro_rub,status,created,owner) SELECT ?,?,'reserved',?,? WHERE (SELECT COALESCE(SUM(micro_rub),0) FROM spend)+?<=? AND (SELECT COUNT(*) FROM spend WHERE owner=? AND created>?)<80",rid,estimate,now(),owner,estimate,budget,owner,now()-86400);
  if(reserved.meta.changes!==1)fail(429,'Достигнут бюджет API или дневной лимит профиля. Автоматическое продолжение отключено.');
  let response;try{response=await fetch('https://api.proxyapi.ru/v1/chat/completions',{method:'POST',headers:{Authorization:'Bearer '+env.MODEL_API_KEY,'Content-Type':'application/json'},body,signal:AbortSignal.timeout(70000)});}catch{fail(503,'Модель не ответила. Автоматический повтор отключён; вопрос сохранён.');}
  if(!response.ok){if([400,401,402,403,404,422,429].includes(response.status))await run(env.DB,"UPDATE spend SET micro_rub=0,status='rejected' WHERE id=?",rid);fail(503,response.status===402?'Исчерпан баланс API. Автопополнение не выполняется.':'Сервис модели отклонил запрос. Попробуйте позже.');}
  let data;try{data=await response.json();}catch{fail(503,'Неполный ответ модели. Автоматический повтор отключён.');}
  const usage=data.usage;
  if(Number.isInteger(usage?.prompt_tokens)&&Number.isInteger(usage?.completion_tokens)){
    const cost=Number.isFinite(usage.cost_rub)&&usage.cost_rub>=0?Math.ceil(usage.cost_rub*1e6):usage.prompt_tokens*30+usage.completion_tokens*150;
    await run(env.DB,"UPDATE spend SET micro_rub=?,status='measured',prompt_tokens=?,completion_tokens=? WHERE id=?",cost,usage.prompt_tokens,usage.completion_tokens,rid);
  }
  if(data.choices?.[0]?.finish_reason==='length')fail(503,'Ответ модели оборвался по лимиту вывода. Сузьте вопрос; это не означает отсутствия сведений в руководстве.');
  const m=data.choices?.[0]?.message;if(!m||typeof m!=='object')fail(503,'Неверный ответ модели.');
  return {role:m.role,content:m.content,tool_calls:m.tool_calls};
}
export function sourceExcerpt(source,quote){
  const text=plain(source),needle=plain(quote),start=text.indexOf(needle);if(start<0)return source;
  const heads=[...text.matchAll(/(?:^|\s)\d{1,2}\.\s+[А-ЯЁ]/g)].map(m=>m.index);
  const before=heads.filter(n=>n<=start),after=heads.filter(n=>n>=start+needle.length);
  if(!before.length)return source;return text.slice(Math.max(...before),after.length?Math.min(...after):text.length).trim();
}
export function grounded(answer,known){
  const evidence=[];
  for(const e of (Array.isArray(answer.evidence)?answer.evidence:[]).slice(0,5)){
    if(!Number.isInteger(e?.chunk_id))continue;const src=known.get(e.chunk_id);
    if(src&&typeof e.quote==='string'&&e.quote.trim().length>=12&&plain(src.quote).includes(plain(e.quote)))evidence.push({...src,quote:e.quote});
  }
  const verified=new Map(evidence.map(e=>[e.chunk_id,e]));const claims=[];
  for(const claim of (Array.isArray(answer.claims)?answer.claims:[]).slice(0,8)){
    if(!claim||!['causes','risks','checks','repair'].includes(claim.kind)||typeof claim.text!=='string'||!claim.text.length||claim.text.length>900||!Array.isArray(claim.source_ids)||!claim.source_ids.length||claim.source_ids.length>3||claim.source_ids.some(i=>!Number.isInteger(i)||!verified.has(i)))continue;
    const proof=claim.source_ids.map(i=>known.get(i).quote).join('\n');let text=claim.text,verbatim=false;
    if(/\d/.test(text)&&!plain(proof).includes(plain(text))){if(claim.kind!=='checks')continue;text=claim.source_ids.map(i=>sourceExcerpt(known.get(i).quote,verified.get(i).quote)).join('\n');verbatim=true;}
    if(!claims.some(v=>v.kind===claim.kind&&v.text===text))claims.push({kind:claim.kind,text,verbatim,sources:[...new Set(claim.source_ids)].map(i=>verified.get(i))});
  }return {evidence,claims};
}
export function parseAnswer(content){
  let text=String(content||'').trim().replace(/^```(?:json)?\s*/,'');
  let depth=0,quoted=false,escaped=false;
  if(!text.startsWith('{'))throw Error('Expected object');
  for(let i=0;i<text.length;i++){
    const ch=text[i];
    if(quoted){if(escaped)escaped=false;else if(ch==='\\')escaped=true;else if(ch==='"')quoted=false;continue;}
    if(ch==='"')quoted=true;else if(ch==='{')depth++;else if(ch==='}'&&--depth===0)return JSON.parse(text.slice(0,i+1));
  }throw Error('Incomplete object');
}
async function agent(env,c,owner,chat,text,origin){
  const v=c.vehicles[chat.vehicle_id],selected=v.sessions.find(s=>s.session_id===chat.session_id);
  const history=v.sessions.filter(s=>s.checked_at<=selected.checked_at).map(s=>Object.fromEntries(['session_id','checked_at','status','anomaly_type','anomaly_score','confidence','description'].map(k=>[k,s[k]])));
  const tickets=await all(env.DB,"SELECT d.ticket_id,d.payload FROM drafts d JOIN chats c ON c.id=d.chat_id WHERE c.owner=? AND c.vehicle_id=? AND c.expires>? AND d.status='created' ORDER BY d.created DESC LIMIT 5",owner,chat.vehicle_id,now());
  const messages=[{role:'system',content:c.config.system+'\nИстория — отдельные прошлые проверки, не диагноз текущей сессии. Не выводи вероятность отказа или технические причины из одного тренда.\nКонтекст: '+JSON.stringify({vehicle_id:chat.vehicle_id,session_id:chat.session_id,engine_model:v.engine_model,state:chat.state,vehicle_history:history,previous_tickets:tickets})}];
  for(const m of chat.messages.slice(-10))if(m.role==='user')messages.push({role:'user',content:m.content.text||''});messages.push({role:'user',content:text});
  const outputs=[],trace=[];
  for(let step=0;step<5;step++){
    const result=await complete(env,owner,messages,c.config.definitions);const calls=result.tool_calls||[];
    if(!calls.length){
      let answer;try{answer=parseAnswer(result.content);}catch{answer={insufficient:true,evidence:[]};}
      const g=grounded(answer,new Map((chat.state.evidence||[]).map(e=>[e.chunk_id,e])));
      if(g.evidence.length)outputs.push({kind:'answer',text:'По руководству для '+v.engine_model+':'+(answer.insufficient?' Найдены отдельные подтверждённые сведения; для полного ответа данных недостаточно.':''),...g});
      else if(!outputs.length||outputs.some(o=>o.kind==='sources')){
        const refusals={engine_mismatch:'Выбран двигатель '+v.engine_model+'. Для норматива другого двигателя сначала выберите соответствующее транспортное средство.',need_diagnosis:'Сначала получите результат выбранной диагностической проверки. Без него заключение о состоянии двигателя не формируется.',greeting:'Выберите транспорт и проверку. Можно получить диагностику, найти норматив в руководстве или подготовить заявку.'};
        outputs.push({kind:'answer',text:refusals[answer.reason]||'Подтверждённых данных для ответа недостаточно. Норматив или разрешение на движение не сформированы. Уточните вопрос; при подозрении на неисправность требуется дефектовка.',evidence:[]});
      }
      return {kind:'agent',outputs,trace};
    }
    if(calls.length>3)fail(503,'Модель запросила слишком много инструментов. Уточните вопрос.');
    messages.push({role:'assistant',content:result.content||'',tool_calls:calls});
    for(const call of calls){let output;const name=call.function?.name;
      try{const args=JSON.parse(call.function.arguments);if(!args||typeof args!=='object'||Array.isArray(args))throw Error();
        if(name==='diagnose')output=await diagnose(env,c,chat,origin);
        else if(name==='search_manuals')output=await searchTool(env,c,chat,args.query);
        else if(name==='draft_ticket')output=await draft(env,chat,args);
        else if(name==='vehicle_history')output=await historyTool(env,c,owner,chat);
        else throw Error();
        outputs.push(output);
        if(name==='diagnose'&&output.result.status==='check_failed')return {kind:'agent',outputs:[output],trace:[...trace,{tool:name,success:true}]};
      }catch(e){output={error:e.status?e.message:'Недопустимые аргументы инструмента.'};}
      trace.push({tool:name,success:!output.error,...(output.error?{error:output.error}:{})});messages.push({role:'tool',tool_call_id:call.id,content:JSON.stringify(output)});
    }
  }return {kind:'agent',outputs,trace,text:'Достигнут лимит шагов агента. Результаты инструментов сохранены.'};
}
function validTicket(b){
  return b&&typeof b.conclusion==='string'&&b.conclusion.trim()&&/^F(0[1-9]|1[0-4])$/.test(b.anomaly_type)&&['low','medium','high'].includes(b.urgency)&&Array.isArray(b.operations)&&b.operations.length&&b.operations.every(x=>typeof x==='string')&&Array.isArray(b.spare_parts)&&b.spare_parts.every(x=>typeof x==='string')&&Array.isArray(b.references)&&b.references.length&&b.references.every(x=>typeof x.manual==='string'&&x.manual.length&&Number.isInteger(x.pdf_page)&&x.pdf_page>=1);
}
const MIME={html:'text/html; charset=utf-8',js:'application/javascript; charset=utf-8',css:'text/css; charset=utf-8',json:'application/json',xlsx:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',mp4:'video/mp4',jpg:'image/jpeg',png:'image/png',webp:'image/webp',svg:'image/svg+xml',pdf:'application/pdf',zip:'application/zip',woff2:'font/woff2',gz:'application/gzip',bin:'application/octet-stream',txt:'text/plain; charset=utf-8'};
async function objectResponse(env,key,request,cache=false){
  const range=request.headers.get('range');const object=await env.BUCKET.get(key,range?{range:request.headers}:undefined);if(!object)fail(404,'Файл не найден.');
  const headers=new Headers({'Content-Type':MIME[key.split('.').pop()]||'application/octet-stream','Accept-Ranges':'bytes','ETag':object.httpEtag,'Cache-Control':cache?'public,max-age=3600':'private,no-store'});
  let status=200;if(range&&object.range){const {offset,length}=object.range;headers.set('Content-Range',`bytes ${offset}-${offset+length-1}/${object.size}`);headers.set('Content-Length',String(length));status=206;}else headers.set('Content-Length',String(object.size));
  return new Response(request.method==='HEAD'?null:object.body,{status,headers});
}
async function route(request,env,ctx,owner){
  const url=new URL(request.url),path=url.pathname,method=request.method;
  if(path.startsWith('/__provision/')){
    if(!env.PROVISION_TOKEN||request.headers.get('Authorization')!=='Bearer '+env.PROVISION_TOKEN)fail(404,'Не найдено.');
    if(path==='/__provision/status')return json({ready:true});
    if(path==='/__provision/usage')return json(await all(env.DB,'SELECT id,micro_rub,status,created,prompt_tokens,completion_tokens FROM spend ORDER BY created DESC LIMIT 100'));
    if(path==='/__provision/budget'&&method==='POST'){
      const b=await request.json();if(!Number.isInteger(b.micro_rub)||b.micro_rub<0||b.micro_rub>400e6)fail(422,'Неверная сумма.');
      await run(env.DB,"INSERT INTO spend(id,micro_rub,status,created,owner) VALUES('local-baseline',?,'imported',?,'local') ON CONFLICT(id) DO UPDATE SET micro_rub=MAX(micro_rub,excluded.micro_rub)",b.micro_rub,now());return json({imported:true});
    }
    if(path==='/__provision/object'&&method==='PUT'){
      const key=url.searchParams.get('key');if(!key||key.includes('..')||!(/^(private|public)\/[А-Яа-яЁёA-Za-z0-9_./ -]+$/.test(key)))fail(422,'Неверный путь.');
      await env.BUCKET.put(key,request.body);corpusPromise=null;return json({stored:true});
    }fail(404,'Не найдено.');
  }
  if(path.startsWith('/mock-')){
    if(request.headers.get('X-Mechanic-Service')!==env.SERVICE_TOKEN||!env.SERVICE_TOKEN)fail(404,'Не найдено.');const c=await corpus(env);
    if(path==='/mock-ml/diagnose'&&method==='POST'){
      const b=await request.json();if(typeof b.vehicle_id!=='string'||!b.vehicle_id.length||typeof b.session_id!=='string'||!b.session_id.length)fail(422,'Неверная схема.');
      const v=pair(c,b.vehicle_id,b.session_id),s=v.sessions.find(s=>s.session_id===b.session_id);return json(Object.fromEntries(['vehicle_id','session_id','status','anomaly_type','anomaly_title','anomaly_score','confidence','signal_quality','description','model_version'].map(k=>[k,s[k]])));
    }
    if(path==='/mock-toir/tickets'&&method==='POST'){
      const b=await request.json();if(!validTicket(b))fail(422,'Заявка не соответствует v6.');pair(c,b.vehicle_id,b.session_id);
      const row=await env.DB.prepare('INSERT INTO mock_tickets(payload,created) VALUES(?,?) RETURNING id').bind(JSON.stringify(b),now()).first();return json({ticket_id:'TKT-'+String(row.id).padStart(4,'0'),status:'created'},201);
    }fail(404,'Не найдено.');
  }
  if(path==='/api/health'){
    const c=await corpus(env);return json({status:'ok',model_configured:!!env.MODEL_API_KEY,model_provider:'proxyapi',model_name:MODEL,manuals_indexed:c.config.manuals.length,synthetic:true,storage:'D1 + private R2'});
  }
  if(path==='/api/vehicles'){const c=await corpus(env);return json(Object.values(c.vehicles).map(v=>({...Object.fromEntries(['vehicle_id','garage_no','make','model','engine_model'].map(k=>[k,v[k]])),sessions:v.sessions.map(s=>Object.fromEntries(['session_id','checked_at','status','anomaly_score'].map(k=>[k,s[k]])))})));}
  if(path==='/api/manuals'){const c=await corpus(env);return json(c.config.manuals);}
  if(path==='/api/chats'){
    if(method==='GET')return json(await all(env.DB,'SELECT id,title,vehicle_id,session_id,created,expires FROM chats WHERE owner=? AND expires>? ORDER BY created DESC',owner,now()));
    if(method==='POST'){const b=await request.json(),c=await corpus(env);pair(c,b.vehicle_id,b.session_id);const count=await first(env.DB,'SELECT COUNT(*) AS n FROM chats WHERE owner=? AND expires>?',owner,now());if(count.n>=100)fail(429,'Лимит 100 диалогов. Удалите ненужный диалог.');const cid=id();await run(env.DB,'INSERT INTO chats(id,owner,title,vehicle_id,session_id,created,expires,state) VALUES(?,?,?,?,?,?,?,?)',cid,owner,b.vehicle_id,b.vehicle_id,b.session_id,now(),now()+TTL,'{}');return json(await getChat(env,owner,cid),201);}
  }
  let match=path.match(/^\/api\/chats\/([a-zA-Z0-9_-]+)(\/actions)?$/);
  if(match){const chat=await getChat(env,owner,match[1]);
    if(method==='GET'&&!match[2])return json(chat);
    if(method==='DELETE'&&!match[2]){await env.DB.batch([env.DB.prepare('DELETE FROM messages WHERE chat_id=?').bind(chat.id),env.DB.prepare('DELETE FROM drafts WHERE chat_id=?').bind(chat.id),env.DB.prepare('DELETE FROM chats WHERE id=? AND owner=?').bind(chat.id,owner)]);return json({deleted:true});}
    if(method==='POST'&&match[2]){
      const b=await request.json();if(typeof b.action!=='string'||b.action.length>30||typeof (b.text||'')!=='string'||(b.text||'').length>2000)fail(422,'Неверный запрос.');
      const lock=await run(env.DB,'UPDATE chats SET busy_until=? WHERE id=? AND busy_until<?',now()+420,chat.id,now());if(lock.meta.changes!==1)fail(409,'Дождитесь завершения текущего действия.');
      try{const c=await corpus(env);const text=b.text||({diagnose:'Получить результат диагностики',draft:'Подготовить заявку',confirm:'Подтвердить отправку заявки'}[b.action]||b.action);await message(env,chat,'user',{kind:'text',text});let out;
        if(b.action==='chat')out=await agent(env,c,owner,chat,text,url.origin);
        else if(b.action==='diagnose')out=await diagnose(env,c,chat,url.origin);
        else if(b.action==='search')out=await searchTool(env,c,chat,text);
        else if(b.action==='draft')out=await draft(env,chat,{chunk_ids:b.chunk_ids});
        else if(b.action==='confirm')out=await confirm(env,chat,b.draft_id,url.origin);
        else fail(422,'Неизвестное действие.');await message(env,chat,'assistant',out);return json(out);
      }catch(e){if(e.status>=429){const out={kind:'unavailable',text:e.message};await message(env,chat,'assistant',out);return json(out);}throw e;}
      finally{await run(env.DB,'UPDATE chats SET busy_until=0 WHERE id=?',chat.id);}
    }
  }
  match=path.match(/^\/api\/manuals\/([a-z0-9-]+)\/pages\/(\d+)$/);
  if(match){const chat=await getChat(env,owner,url.searchParams.get('chat_id'));const c=await corpus(env),engine=c.vehicles[chat.vehicle_id].engine_model;
    if(!c.config.manuals.some(m=>m.id===match[1]&&m.engines.includes(engine)))fail(404,'Руководство не найдено для этого двигателя.');
    return objectResponse(env,`private/pages/${match[1]}/${Number(match[2])}.jpg`,request);
  }
  if(path.startsWith('/api/'))fail(404,'Не найдено.');
  if((method==='GET'||method==='HEAD')&&path.startsWith('/materials/'))return objectResponse(env,'public'+(path==='/materials/'?'/materials/index.html':path),request,true);
  if((method==='GET'||method==='HEAD')&&(path==='/'||path.startsWith('/static/')||path==='/cost.html'||path==='/economics.xlsx'))return objectResponse(env,'public/'+(path==='/'?'index.html':path.slice(1)),request,path!=='/');
  fail(404,'Не найдено.');
}
export default {
  async fetch(request,env,ctx){
    const url=new URL(request.url),method=request.method;
    if(['POST','PUT','PATCH','DELETE'].includes(method)){
      const origin=request.headers.get('origin');if(origin&&origin!==url.origin&&origin!=='https://digital-mechanic.vercel.app')return json({detail:'Запрос с другого сайта отклонён.'},403);
      const n=Number(request.headers.get('content-length')||0);if(n>(url.pathname.startsWith('/__provision/')?120e6:16000))return json({detail:'Запрос слишком большой.'},413);
    }
    let token=(request.headers.get('cookie')||'').match(/(?:^|;\s*)mechanic_user=([a-zA-Z0-9_-]{32,64})(?:;|$)/)?.[1];const fresh=!token;if(fresh)token=id()+id().slice(0,12);
    const hash=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(token));const owner=[...new Uint8Array(hash)].map(n=>n.toString(16).padStart(2,'0')).join('');
    let response;try{response=await route(request,env,ctx,owner);}catch(e){response=json({detail:e.status?e.message:'Сервис временно недоступен. Повторите попытку.'},e.status||500);}
    const headers=new Headers(response.headers);headers.set('X-Content-Type-Options','nosniff');headers.set('Referrer-Policy','same-origin');
    headers.set('Content-Security-Policy',"default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self'; img-src 'self' blob: data:; connect-src 'self' blob:; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'");
    if(url.pathname==='/static/voice/vosk-worker-0.0.8.js')headers.set('Content-Security-Policy',"default-src 'none'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self' blob:; worker-src 'none'");
    if(url.pathname.startsWith('/api/'))headers.set('Cache-Control','private,no-store');
    if(fresh&&!url.pathname.startsWith('/static/'))headers.append('Set-Cookie',`mechanic_user=${token}; Max-Age=${TTL}; Path=/; HttpOnly; Secure; SameSite=Strict`);
    // Every public request schedules expiration cleanup; expired rows are never readable.
    if(url.pathname==='/'||url.pathname==='/api/chats')ctx.waitUntil(cleanup(env).catch(()=>{}));
    return new Response(response.body,{status:response.status,headers});
  },
  async scheduled(event,env,ctx){ctx.waitUntil(cleanup(env));}
};
