(function(){
  // Guard against duplicate overlays: never run inside an iframe, and never
  // run twice in the same document (e.g. if the content script is injected
  // more than once).
  if (window.top !== window) return;
  if (document.getElementById('cr-call-ov')) return;
  let sec=0,act=false,wasPlaying=false;
  const cols=['#2563eb','#dc2626','#059669','#d97706','#7c3aed','#0891b2'];
  const el=document.createElement('div');
  el.id='cr-call-ov';
  el.style.cssText='display:none;position:fixed;inset:0;background:radial-gradient(circle at top,#171c26 0%,#0b0d12 100%);z-index:2147483647;flex-direction:column;justify-content:space-between;align-items:center;padding:34px 20px 42px;text-align:center;font-family:sans-serif;color:#fff';
  el.innerHTML=`<div style="display:flex;flex-direction:column;align-items:center;gap:10px">
    <div id="cr-av" style="width:96px;height:96px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:40px;font-weight:800;color:#fff"></div>
    <div id="cr-nm" style="font-size:34px;font-weight:800;max-width:720px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis"></div>
    <div id="cr-st" style="font-size:19px;color:#94a3b8;font-weight:600"></div></div>
    <div style="display:flex;justify-content:center;align-items:center;gap:90px;width:100%">
    <button id="cr-end" style="width:84px;height:84px;border:0;border-radius:50%;background:#dc2626;color:#fff;font-size:34px;cursor:pointer">✕</button>
    <button id="cr-ans" style="width:84px;height:84px;border:0;border-radius:50%;background:#16a34a;color:#fff;font-size:34px;cursor:pointer">📞</button></div>`;
  document.body.appendChild(el);
  document.getElementById('cr-end').onclick=()=>fetch('http://localhost:8080/api/call?a=hangup');
  document.getElementById('cr-ans').onclick=()=>fetch('http://localhost:8080/api/call?a=answer');
  setInterval(()=>{if(act)sec++},1000);
  setInterval(async()=>{
    try{
      const d=await(await fetch('http://localhost:8080/api/state')).json();
      const v=document.querySelector('video');
      if(d.call&&d.call.active){
        if(v&&!v.paused){wasPlaying=true;v.pause()}
        el.style.display='flex';
        const disp=d.call.name||d.call.number;
        document.getElementById('cr-nm').innerText=disp;
        const av=document.getElementById('cr-av');
        av.innerText=(disp[0]||'📞').toUpperCase();
        av.style.background=cols[(disp.charCodeAt(0)||0)%cols.length];
        if(d.call.state==='active'){
          if(!act){act=true;sec=0}
          document.getElementById('cr-st').innerText='Розмова • '+String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0');
        }else{act=false;document.getElementById('cr-st').innerText=d.call.state==='incoming'?'Вхідний дзвінок':'Виклик...'}
        document.getElementById('cr-ans').style.display=d.call.state==='incoming'?'block':'none';
      }else{
        el.style.display='none';act=false;
        if(wasPlaying&&v){wasPlaying=false;v.play()}
      }
    }catch(e){}
  },900);
})();
