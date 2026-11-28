/* Normal background playback; no scroll seeking or animated copy. */
(()=>{
  const video=document.getElementById('hero-video'),stage=document.getElementById('intro-stage'),welcome=document.getElementById('welcome');
  if(!video||!stage)return;
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');let visible=true;
  function update(){
    if(reduced.matches||!visible||document.hidden||welcome.hidden){video.pause();return;}
    video.muted=true;video.play().catch(()=>stage.classList.remove('video-ready'));
  }
  video.addEventListener('playing',()=>stage.classList.add('video-ready'));
  video.addEventListener('error',()=>stage.classList.remove('video-ready'));
  reduced.addEventListener('change',update);document.addEventListener('visibilitychange',update);
  new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;update();},{threshold:0}).observe(stage);
  new MutationObserver(update).observe(welcome,{attributes:true,attributeFilter:['hidden']});
  document.getElementById('enter-work').addEventListener('click',()=>document.getElementById('task-cards').scrollIntoView({block:'start',behavior:reduced.matches?'instant':'smooth'}));
  update();
})();
