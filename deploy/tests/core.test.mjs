import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {grounded,search,tokens,sourceExcerpt,parseAnswer} from '../worker/index.js';
const config=JSON.parse(readFileSync('../work/cloud-objects/private/config.json'));
const rows=JSON.parse(readFileSync('../work/cloud-objects/private/chunks.json'));
const df={};let total=0;
for(const r of rows){const terms={};for(const t of r.terms)terms[t]=(terms[t]||0)+1;r.dl=r.terms.length;total+=r.dl;r.terms=terms;for(const t of Object.keys(terms))df[t]=(df[t]||0)+1;}
const corpus={config,rows,df,avg:total/rows.length};
test('all six manuals and all five engines use only their own sources',()=>{
  assert.equal(new Set(rows.map(r=>r.manual_id)).size,6);
  for(const engine of ['ЯМЗ-236М2','ЯМЗ-536','ЗМЗ-5234.10','ЗМЗ-40904.10','ЗМЗ-40905.10']){
    for(const q of ['момент затяжки крышек коренных подшипников','давление масла','зазор клапанов']){
      const results=search(corpus,engine,q);assert.ok(results.length,engine+q);
      for(const e of results)assert.ok(config.manuals.find(m=>m.id===e.manual_id).engines.includes(engine));
    }
  }
});
test('nonexistent norm has no fabricated sources',()=>{assert.deepEqual(search(corpus,'ЯМЗ-236М2','квазиклапан xyz999 супернорматив'),[]);});
test('invented number and unit never become an instruction',()=>{
  const src={chunk_id:1,quote:'Давление масла должно быть от 0,4 до 0,5 МПа при испытании фильтра.'};
  const r=grounded({evidence:[{chunk_id:1,quote:src.quote}],claims:[{kind:'checks',text:'Проверить давление 999 бар.',source_ids:[1]},{kind:'risks',text:'Риск поломки 99 процентов.',source_ids:[1]}]},new Map([[1,src]]));
  assert.equal(r.claims.length,1);assert.equal(r.claims[0].text,src.quote);assert.equal(r.claims[0].verbatim,true);
});
test('unverified or foreign source cannot be cited',()=>{
  assert.deepEqual(grounded({evidence:[{chunk_id:999,quote:'несуществующая цитата'}],claims:null},new Map()),{evidence:[],claims:[]});
});
test('numeric paragraph retains later conditions but stops before another engine subsection',()=>{
  const source='1. Температура воды 80 градусов.\n2. Давление масла 400 кПа. После длительной эксплуатации не ниже 300 кПа.\n3. Только для ЯМЗ-238: другое правило.';
  const excerpt=sourceExcerpt(source,'Давление масла 400 кПа.');assert.ok(excerpt.includes('300 кПа'));assert.ok(!excerpt.includes('ЯМЗ-238'));assert.ok(!excerpt.includes('воды'));
});
test('parser discards trailing prose and accepts braces inside a JSON string',()=>{
  assert.deepEqual(parseAnswer('```json\n{"evidence":[],"note":"{x}"}\n``` unsupported prose'),{evidence:[],note:'{x}'});
});
