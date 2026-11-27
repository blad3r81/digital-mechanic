/* Scrub a locally hosted stock clip. No animation work while the welcome is hidden. */
(()=>{
  const journey=document.getElementById('intro-journey');
  if(!journey)return;
  const stage=document.getElementById('intro-stage'),video=document.getElementById('hero-video');
  const copy=stage.querySelector('.intro-copy'),progress=document.getElementById('film-progress');
  const toggle=document.getElementById('video-motion');
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  const phases=['Получить результат проверки','Найти подтверждение в руководстве','Подготовить заявку на дефектовку'];
  let enabled=!reduced.matches,active=true,scheduled=false,wanted=0,started=false;
  function update(){
    scheduled=false;if(!active || document.getElementById('welcome').hidden)return;
    const top=parseFloat(getComputedStyle(stage).top)||0;
    const bounds=journey.getBoundingClientRect();
    const range=Math.max(1,journey.offsetHeight-stage.offsetHeight);
    const amount=Math.min(1,Math.max(0,(top-bounds.top)/range));
    progress.style.transform=`scaleX(${Math.max(.02,amount)})`;
    const phase=Math.min(2,Math.floor(amount*3));
    document.getElementById('film-phase-number').textContent=String(phase+1).padStart(2,'0');
    document.getElementById('film-phase-text').textContent=phases[phase];
    if(!enabled || reduced.matches)return;
    copy.style.transform=`translateY(${-amount*32}px)`;copy.style.opacity=String(1-amount*.55);
    if(Number.isFinite(video.duration) && video.duration>0){wanted=amount*Math.max(0,video.duration-.08);if(video.readyState>=2 && !video.seeking && Math.abs(video.currentTime-wanted)>.035)video.currentTime=wanted;}
  }
  function schedule(){if(!scheduled){scheduled=true;requestAnimationFrame(update);}}
  function apply(){
    const moving=enabled && !reduced.matches;stage.classList.toggle('motion-off',!moving);
    toggle.setAttribute('aria-pressed',String(!moving));
    toggle.textContent=moving?'Выключить движение':'Включить движение';
    toggle.disabled=reduced.matches;
    if(reduced.matches)toggle.textContent='Движение отключено';
    video.pause();copy.style.transform='';copy.style.opacity='';
    if(moving && !started){started=true;video.load();}
    schedule();
  }
  video.addEventListener('loadeddata',()=>{stage.classList.add('video-ready');schedule();});
  video.addEventListener('loadedmetadata',schedule);
  video.addEventListener('seeked',()=>{if(enabled && active && Math.abs(video.currentTime-wanted)>.05)schedule();});
  video.addEventListener('error',()=>{enabled=false;stage.classList.remove('video-ready');apply();toggle.disabled=true;toggle.textContent='Статичный фон';});
  toggle.addEventListener('click',()=>{enabled=!enabled;apply();});
  reduced.addEventListener('change',apply);
  new IntersectionObserver(entries=>{active=entries[0].isIntersecting;if(active)schedule();else video.pause();},{threshold:0}).observe(journey);
  window.addEventListener('scroll',schedule,{passive:true});window.addEventListener('resize',schedule,{passive:true});
  document.getElementById('enter-work').addEventListener('click',()=>document.getElementById('task-cards').scrollIntoView({block:'start'}));
  apply();
})();
