/* No paid speech APIs. Vosk runs in a worker on the visitor's device. */
class MechanicVoice extends EventTarget {
  constructor() {
    super(); this.volume=.5; this.voiceURI=''; this.model=null; this.loading=null;
    this.stream=null; this.context=null; this.recognizer=null; this.text='';
    this.voicesChanged=()=>this.dispatchEvent(new Event('voices'));
    window.speechSynthesis?.addEventListener('voiceschanged',this.voicesChanged);
  }
  state(value,detail='') { this.dispatchEvent(new CustomEvent('state',{detail:{value,text:detail}})); }
  voices() { return window.speechSynthesis?.getVoices().filter(v=>/^ru(?:-|_)/i.test(v.lang)) || []; }
  async load() {
    if(this.model) return this.model;
    if(this.loading) return this.loading;
    this.loading=(async()=>{
      this.state('loading','Загружаем русскую модель распознавания на это устройство…');
      if(!window.Vosk) await new Promise((resolve,reject)=>{
        const script=document.createElement('script'); script.src='/static/voice/vosk-0.0.8.js';
        script.onload=resolve; script.onerror=()=>reject(new Error('Не загрузился модуль распознавания. Используйте текстовый ввод.'));
        document.head.append(script);
      });
      const manifestResponse=await fetch('/static/voice/model.json');
      if(!manifestResponse.ok) throw new Error('Модель распознавания недоступна. Используйте текстовый ввод.');
      const manifest=await manifestResponse.json(); const parts=[]; let received=0;
      let cache; try {cache=await caches.open('mechanic-voice-v1');} catch {}
      for(const part of manifest.parts) {
        const url=new URL(part.url,location.origin);
        if(url.origin!==location.origin) throw new Error('Недопустимый адрес модели.');
        let response=await cache?.match(url.href);
        if(!response) {response=await fetch(url.href);if(response.ok) await cache?.put(url.href,response.clone());}
        if(!response?.ok) throw new Error('Не удалось загрузить модель. Повторите попытку.');
        const bytes=await response.arrayBuffer();
        const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
        if(bytes.byteLength!==part.bytes || hash!==part.sha256) throw new Error('Проверка файла модели не прошла. Используйте текстовый ввод.');
        parts.push(bytes); received+=bytes.byteLength;
        this.state('loading',`Загрузка распознавания: ${Math.round(received/manifest.total_bytes*100)}%. Первый запуск — около 46 МБ.`);
      }
      const url=URL.createObjectURL(new Blob(parts,{type:'application/gzip'}));
      try {
        this.model=await new Promise((resolve,reject)=>{
          const model=new window.Vosk.Model(url,-1);
          const timer=setTimeout(()=>{model.terminate();reject(new Error('Распознавание не запустилось за 45 секунд. Используйте текстовый ввод.'));},45000);
          model.on('load',message=>{clearTimeout(timer);if(message.result)resolve(model);else{model.terminate();reject(new Error('Не удалось запустить русскую модель распознавания.'));}});
          model.on('error',message=>{clearTimeout(timer);this.dispatchEvent(new CustomEvent('diagnostic',{detail:{message:String(message.error || '')}}));model.terminate();reject(new Error('Ошибка запуска распознавания. Используйте текстовый ввод.'));});
        });
      } finally {URL.revokeObjectURL(url);}
      return this.model;
    })();
    try {return await this.loading;} finally {this.loading=null;}
  }
  async start() {
    if(this.stream || this.starting) return;
    this.starting=true; this.cancelled=false; this.stopSpeaking();
    try {
      const model=await this.load();
      if(this.cancelled) return;
      if(!navigator.mediaDevices?.getUserMedia) throw new Error('Микрофон недоступен в этом браузере. Используйте текстовый ввод.');
      this.stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,channelCount:1},video:false});
      if(this.cancelled) {this.stream.getTracks().forEach(t=>t.stop());this.stream=null;return;}
      this.context=new AudioContext(); await this.context.resume();
      this.recognizer=new model.KaldiRecognizer(this.context.sampleRate); this.text='';
      this.recognizer.on('result',message=>{
        const text=message.result?.text || ''; if(text) this.text+=(this.text?' ':'')+text;
        this.dispatchEvent(new CustomEvent('transcript',{detail:{text:this.text,final:true}}));
        this.flush?.();
      });
      this.recognizer.on('partialresult',message=>this.dispatchEvent(new CustomEvent('transcript',{detail:{text:[this.text,message.result?.partial].filter(Boolean).join(' '),final:false}})));
      this.source=this.context.createMediaStreamSource(this.stream);
      this.processor=this.context.createScriptProcessor(4096,1,1);
      this.processor.onaudioprocess=event=>{if(this.recognizer) this.recognizer.acceptWaveform(event.inputBuffer);};
      this.mute=this.context.createGain(); this.mute.gain.value=0;
      this.source.connect(this.processor); this.processor.connect(this.mute); this.mute.connect(this.context.destination);
      this.state('listening','Слушаю. Текст можно исправить перед отправкой.');
    } catch(error) {await this.stop(); throw error;}
    finally {this.starting=false;}
  }
  async stop() {
    this.cancelled=true;
    if(this.processor) {this.processor.onaudioprocess=null;this.processor.disconnect();}
    this.source?.disconnect(); this.mute?.disconnect();
    this.stream?.getTracks().forEach(track=>track.stop()); this.stream=null;
    if(this.recognizer) {
      await new Promise(resolve=>{
        const finish=()=>{clearTimeout(timer);this.flush=null;resolve();};
        const timer=setTimeout(finish,600); this.flush=finish;
        this.recognizer.retrieveFinalResult();
      });
      this.recognizer.remove(); this.recognizer=null;
    }
    if(this.context) {await this.context.close();this.context=null;}
    this.state('idle','Запись остановлена. Проверьте распознанный текст.');
  }
  speak(text) {
    this.stopSpeaking();
    const voices=this.voices(); const selected=voices.find(v=>v.voiceURI===this.voiceURI) || voices[0];
    if(!selected) throw new Error('На устройстве нет доступного русского голоса. Ответ остаётся в тексте.');
    const utterance=new SpeechSynthesisUtterance(text.slice(0,900));
    utterance.voice=selected; utterance.lang=selected.lang; utterance.volume=this.volume; utterance.rate=.95;
    utterance.onstart=()=>this.state('speaking','Озвучиваю ответ.');
    utterance.onend=()=>this.state('idle','Озвучивание завершено.');
    utterance.onerror=()=>this.state('idle','Озвучивание остановлено или недоступно. Текст сохранён.');
    window.speechSynthesis.speak(utterance);
  }
  stopSpeaking() {window.speechSynthesis?.cancel();}
}
window.MechanicVoice=MechanicVoice;
