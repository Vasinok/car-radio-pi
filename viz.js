(function(){
  const cv = document.createElement('canvas');
  cv.id = 'viz-cv';
  cv.width = 800; cv.height = 480;
  // opacity:'0.78' — прозрачность холста (0.0 — прозрачно, 1.0 — сплошной). Почти невидим — 0.40, сильнее выделяется — 0.95.
  Object.assign(cv.style, {position:'fixed',inset:'0',width:'800px',height:'480px',pointerEvents:'none',zIndex:'0',opacity:'0.78'});
  document.body.insertBefore(cv, document.querySelector('.top'));
  const ctx = cv.getContext('2d');
  let sm = new Array(24).fill(0.05), t = 0;
  function draw(){
    requestAnimationFrame(draw);
    if(typeof activeIdx==='undefined' || activeIdx<0 || !['mesh','plasma','rainbow'].includes(bgMode)){
      ctx.clearRect(0,0,800,480); return;
    }
    const vu = (typeof vuLevels!=='undefined' && vuLevels.length) ? vuLevels : sm;
    for(let i=0;i<24;i++){ const v=Number(vu[i%vu.length])||0.04; sm[i]=v>sm[i]?sm[i]*0.25+v*0.75:sm[i]*0.78+v*0.22; }
    const bass=(sm[0]+sm[1]+sm[2])/3, mid=(sm[7]+sm[9]+sm[11])/3, hi=(sm[16]+sm[19]+sm[22])/3;
    // 0.025 + bass*0.12 — приращение t за кадр. Чем больше число, тем быстрее движение. Тишина — bass≈0, громкий бас — ускорение.
    t += 0.025 + bass*0.12;
    ctx.clearRect(0,0,800,480);
    if(bgMode==='mesh'){
      // «Матрица 3D»: зелёные оттенки hsla (тон ~115+r*4), прозрачность линий зависит от звука (0.28+b*0.55).
      for(let r=0;r<12;r++){
        ctx.beginPath();
        const yB=130+r*26, sc=0.55+r*0.055, b=sm[(r*2)%24];
        ctx.strokeStyle=`hsla(${115+r*4},100%,${44+b*35}%,${0.28+b*0.55})`;
        ctx.lineWidth=1.5+bass*1.8;
        for(let c=0;c<=24;c++){
          const x=c*(800/24), v=sm[c%24];
          const y=yB-Math.sin((c/24)*Math.PI)*(v*155*sc+Math.sin(c*0.55+t+r*0.5)*32*bass);
          c===0?ctx.moveTo(x,y):ctx.lineTo(x,y);
        }
        ctx.stroke();
      }
    }else if(bgMode==='plasma'){
      // «Плазма нитки»: 5 цветов (зелёный, голубой, фиолетовый, светло-зелёный, синий), линии пульсируют под музыку.
      const cols=['#22c55e','#38bdf8','#a855f7','#4ade80','#818cf8'];
      for(let l=0;l<5;l++){
        ctx.beginPath(); ctx.strokeStyle=cols[l]; ctx.lineWidth=2.0+bass*3.8;
        for(let x=0;x<=800;x+=10){
          const v=sm[Math.min(23,Math.floor((x/800)*24))], env=Math.sin((x/800)*Math.PI);
          const y=240+Math.sin(x*0.018+t*(1+l*0.25)+l*1.1)*env*(16+v*185)+Math.cos(x*0.04-t)*38*hi;
          x===0?ctx.moveTo(x,y):ctx.lineTo(x,y);
        }
        ctx.stroke();
      }
    }else if(bgMode==='rainbow'){
      // «Радужный спектр»: 48 цветных столбцов, hue плавно 140..375, яркость и прозрачность зависят от звука v.
      const bars=48, bw=800/bars;
      for(let i=0;i<bars;i++){
        const v=sm[i<24?i:47-i], h=14+v*215, hue=140+(i/bars)*235;
        ctx.fillStyle=`hsla(${hue},95%,${46+v*25}%,${0.35+v*0.6})`;
        ctx.fillRect(i*bw+3,240-h,bw-6,h*2);
      }
      for(let w=0;w<3;w++){
        ctx.beginPath(); ctx.strokeStyle=`rgba(255,255,255,${0.18+mid*0.5})`; ctx.lineWidth=1.6;
        for(let x=0;x<=800;x+=14){
          const v=sm[Math.min(23,Math.floor((x/800)*24))];
          const y=240+Math.sin(x*0.016+t+w*0.8)*(22+v*165)*Math.sin((x/800)*Math.PI);
          x===0?ctx.moveTo(x,y):ctx.lineTo(x,y);
        }
        ctx.stroke();
      }
    }
  }
  requestAnimationFrame(draw);
})();
