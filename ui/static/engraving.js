"use strict";

// Векторная гравировка автономного показа. Все штрихи рисуются локально.
// В декоративных кривых нет весов связей, баллов риска или сумм.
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

  // Собственные контуры цифр. Текст остаётся в документе для чтения и копирования.
  const digits={
    0:"M29 0C47 0 57 16 57 40S47 80 29 80 1 64 1 40 11 0 29 0ZM29 3C18 3 15 17 15 40S18 77 29 77 43 63 43 40 40 3 29 3Z",
    1:"M2 79V76C14 76 17 74 17 69V14L2 20V16L28 0H30V69C30 74 33 76 44 76V79Z",
    2:"M2 79V75C17 59 39 41 39 21 39 11 34 5 25 5 15 5 9 10 9 15 19 16 18 30 9 30 4 30 1 26 1 20 1 10 11 0 27 0 43 0 53 8 53 21 53 38 35 49 13 68H41Q50 68 54 56H57L53 79Z",
    3:"M4 18C7 6 16 0 29 0 43 0 52 7 52 18 52 28 45 34 34 38 49 40 56 46 56 57 56 72 44 80 26 80 12 80 1 74 1 65 1 60 4 57 8 57 17 57 17 69 11 70 13 74 19 77 26 77 37 77 42 70 42 58 42 46 35 41 20 41V37C32 37 39 30 39 19 39 9 35 4 26 4 17 4 11 9 7 20Z",
    4:"M1 59V55L37 0H45V53H57V59H45V69Q45 76 55 76V79H20V76Q32 76 32 69V59ZM6 53H32V14Z",
    5:"M8 1H53L49 12H11L9 34C14 31 20 29 27 29 44 29 55 38 55 54 55 70 42 80 26 80 12 80 1 74 1 65 1 60 4 57 8 57 16 57 18 67 11 70 13 74 20 77 26 77 36 77 41 69 41 55 41 42 34 35 23 35 16 35 11 37 6 40L4 39Z",
    6:"M53 3C30 6 18 19 15 40 20 35 26 32 34 32 48 32 57 41 57 55 57 70 45 80 30 80 12 80 1 66 1 45 1 20 19 1 53 0ZM29 36C22 36 15 41 15 49 15 66 19 77 30 77 39 77 43 69 43 55 43 43 39 36 29 36Z",
    7:"M1 23L5 1H56V5C36 34 32 52 31 73 31 82 16 82 16 73 16 54 31 34 48 12H15C9 12 6 16 4 23Z",
    8:"M18 41C7 35 3 29 3 20 3 8 15 0 29 0 43 0 54 7 54 18 54 26 48 32 39 36 51 42 57 48 57 58 57 71 44 80 28 80 11 80 1 73 1 62 1 53 7 46 18 41ZM35 34C41 30 44 26 44 18 44 9 38 3 29 3 20 3 15 8 15 15 15 22 21 27 35 34ZM22 43C14 48 12 54 12 62 12 71 19 77 29 77 39 77 45 71 45 64 45 56 39 52 22 43Z",
    "₸":"M1 9H57V15H1ZM1 21H57V27H35V68Q35 76 45 76V79H13V76Q23 76 23 68V27H1Z",
    ",":"M2 92Q11 87 9 79C-3 79-2 65 7 65 20 65 17 87 3 95Z"
  };
  function amount(value){
    const chars=[...value];
    if(chars.some(ch=>!digits[ch]&&ch!=="9"&&ch!==" "))return null;
    const out=artwork("0 -3 1 89","numerals");
    let x=0;
    for(const ch of chars){
      if(ch===" "){x+=18;continue;}
      const currency=ch==="₸",path=digits[ch==="9"?6:ch];
      const group=svg("g",{transform:"translate("+x+" 0)"+(ch==="9"?" rotate(180 29 40)":""),
        "fill-rule":"evenodd",class:currency?"tenge":"glyph"});
      group.append(line(path,{fill:currency?"currentColor":"url(#foil)"}),
        line(path,{fill:"url(#hatching)",opacity:".19",color:"var(--engraved)"}));
      out.append(group);x+=ch==="1"?48:ch===","?20:62;
    }
    out.setAttribute("viewBox","-1 -3 "+x+" "+(value.includes(",")?100:86));
    return out;
  }

  // Две переплетённые волны с огибающей. Координаты не зависят от времени кадра.
  function ribbons(shape){
    const out=artwork("0 0 1200 600","ribbons");
    out.setAttribute("preserveAspectRatio","none");
    const shift=shape==="circle"?.74:shape==="fan"?1.34:0;
    for(const k of [0,1]){
      const group=svg("g",stroke(k?gold:sea,k?.85:1,k?.36:.41));
      for(let row=0;row<42;row++){
        let d="";
        const f=row/41;
        for(let i=0;i<=120;i++){
          const u=i/120,t=PI*u*2;
          const y=k ? 103+51*Math.sin(1.32*t-1.4+shift)+48*Math.sin(.86*t+2*f+.7)+
            (f-.5)*(110+76*Math.cos(2*t+.8)) :
            497+67*Math.sin(1.3*t+shift-.8)+65*Math.cos(1.8*t+1.9*f)+
            (f-.5)*(105+55*Math.sin(2*t-1.6));
          d+=(i?"L":"M")+point(1200*u,y);
        }
        group.append(line(d));
      }
      out.append(group);
    }
    return out;
  }
  // Многослойная розетка на основе замкнутой полярной кривой.
  function rose(petals,small=false){
    const out=artwork("-110 -110 220 220",small?"rosette mark":"rosette");
    const paths=small?9:23, steps=small?128:460;
    for(const side of [0,1]){
      const g=svg("g",stroke(side?sea:gold,small?.87:.43,side?.72:.88));
      for(let k=0;k<paths;k++){
        const f=k/(paths-1);
        let d="";
        for(let j=0;j<steps;j++){
          const t=2*PI*j/steps;
          const wave=(side?1:-1)*f*2*PI;
          const amp=side?12:18;
          const r=(side?57:76)+(f-.5)*16+amp*Math.sin(petals*t+wave)+
            (side?6:4)*Math.sin(petals*t*2-wave/2);
          d+=(j?"L":"M")+at(t,r);
        }
        g.append(line(d+"Z"));
      }
      out.append(g);
    }
    return out;
  }
  function dial(caseType){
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
    const ornament=rose(({circle:16,fan:12,chain:18})[caseType]);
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
  return {ribbons,rose,dial,amount,rim,serial};
})();
if(typeof module!=="undefined")module.exports=Engraving;
