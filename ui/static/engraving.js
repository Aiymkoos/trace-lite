"use strict";

// Векторное оформление: радар, часы, ободки. Всё рисуется локально.
// В этих линиях нет весов связей, баллов риска или сумм.
const Engraving = (() => {
  const PI=Math.PI;
  const svg=(tag,attrs={})=>{
    const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
    return el;
  };
  const artwork=(viewBox,cls)=>svg("svg",{viewBox,class:cls,fill:"none","aria-hidden":"true",focusable:"false"});
  const point=(x,y)=>x.toFixed(2)+" "+y.toFixed(2);
  const at=(t,r)=>point(r*Math.cos(t),r*Math.sin(t));
  const line=(d,attrs={})=>svg("path",{d,...attrs});
  const ring=(r,attrs={})=>svg("circle",{r,...attrs});
  const stroke=(color,width,opacity=1)=>({stroke:color,"stroke-width":width,opacity});
  const gold="var(--accent)", sea="var(--past)";

  // Засечки по краям карты. Сама сетка нарисована в cyber.css. Это оформление, данных в нём нет.
  function grid(){
    const out=artwork("0 0 1200 600","ribbons");
    out.setAttribute("preserveAspectRatio","none");
    let d="";
    for(let x=0;x<=1200;x+=60)d+="M"+x+" 0V"+(x%300?6:14)+"M"+x+" 600V"+(x%300?594:586);
    for(let y=0;y<=600;y+=60)d+="M0 "+y+"H"+(y%300?5:12)+"M1200 "+y+"H"+(y%300?1195:1188);
    out.append(line(d,{...stroke(sea,1,.4),"vector-effect":"non-scaling-stroke"}));
    return out;
  }
  // Радар: кольца, перекрестие и луч. Луч крутится только у часов.
  let sweeps=0;
  function radar(small=false){
    const out=artwork("-110 -110 220 220",small?"rosette mark":"rosette");
    for(const r of [34,58,82,106])out.append(ring(r,stroke("currentColor",small?1:.7,r===106?.85:.5)));
    let ticks="";
    for(let i=0;i<72;i++){
      const a=i*PI/36;
      ticks+="M"+at(a,i%6?103:99)+" L"+at(a,106);
    }
    out.append(line("M-106 0H106M0 -106V106",stroke("currentColor",small?.9:.6,.4)),
      line(ticks,stroke("currentColor",.8,.7)));
    if(!small){
      const id="sweep"+(++sweeps), fade=svg("linearGradient",{id,x1:"0",y1:"1",x2:"1",y2:"0"});
      fade.append(svg("stop",{"stop-color":"currentColor","stop-opacity":"0"}),
        svg("stop",{offset:"1","stop-color":"currentColor","stop-opacity":".5"}));
      const turn=svg("g",{class:"radarSweep"});
      turn.append(line("M0 0 L"+at(-PI/2-.95,106)+" A106 106 0 0 1 "+at(-PI/2,106)+" Z",{fill:"url(#"+id+")"}),
        line("M0 0V-106",stroke("currentColor",1.2,.9)));
      out.append(fade,turn);
    }
    return out;
  }
  function dial(){
    const out=artwork("-60 -60 120 120","watch");
    out.append(ring(56,{fill:"var(--seal)",...stroke(gold,1)}),ring(53,stroke(gold,.5)),
      ring(41,stroke(gold,.4,.54)),ring(32,stroke(gold,.5,.33)),ring(16,stroke(sea,.5,.6)));
    for(let i=0;i<60;i++){
      const major=i%5===0;
      const a=i*PI/30;
      out.append(line("M"+at(a,major?42:47)+" L"+at(a,50),stroke(gold,major?1.8:.7,major?1:.75)));
    }
    const hour=line("M-1 6 -2.8 -17 0 -27 2.8 -17 1 6Z",{class:"hand hour",fill:"var(--foil-a)"});
    const minute=line("M0 8V-37",{class:"hand minute",...stroke(gold,1.65),"stroke-linecap":"round"});
    out.append(hour,minute,ring(3,{fill:gold}),ring(1.1,{fill:"var(--seal)"}));
    const ornament=radar();
    return {ornament,out,set(time){
      const [h,m]=time.split(":").map(Number);
      // Не сбрасываем оборот на переходе через 00 минут.
      hour.style.transform="rotate("+(h*30+m*.5)+"deg)";
      minute.style.transform="rotate("+((h*60+m)*6)+"deg)";
    }};
  }
  function rim(role){
    const out=artwork("-54 -54 108 108","rim");
    const d=role==="источник"?12:role==="посредник"?18:24;
    let ticks="";
    for(let i=0;i<d;i++){
      const t=i*PI*2/d;
      ticks+="M"+at(t,43)+" L"+at(t,47);
    }
    out.append(ring(51,stroke("currentColor",1.45)),line(ticks,stroke("currentColor",1.7)),
      ring(39,stroke("currentColor",.8)));
    return out;
  }
  // Расстановка штрихов повторяет идентификаторы дела. Это орнамент.
  function serial(value){
    const out=artwork("0 0 152 21","printing");
    let x=0;
    for(let i=0;x<149;i++){
      const code=value.charCodeAt(i%value.length);
      const width=1+((code+i)%3);
      out.append(svg("rect",{width,height:21,x,fill:"currentColor"}));
      x+=width+1+((code+i)%2);
    }
    return out;
  }
  return {grid,radar,dial,rim,serial};
})();
if(typeof module!=="undefined")module.exports=Engraving;
