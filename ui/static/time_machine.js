"use strict";

// Один такт — один перевод. Кадр вычисляется из позиции часов, поэтому перемотка
// назад удаляет будущие связи, а пауза сохраняет даже положение световой точки.
const TimeMachine=(()=>{
  class Clock {
    constructor(size,render,host=globalThis){
      this.size=size;
      this.render=render;
      this.host=host;
      this.playing=false;
      this.position=0;
      this.frame=null;
      this.previous=null;
      this.rate=1;
      this.tick=this.tick.bind(this);
    }
    play(){
      if(this.playing || !this.size)return;
      if(this.position>=this.size)this.position=0;
      this.previous=null;
      this.playing=true;
      this.render(this);
      this.frame=this.host.requestAnimationFrame(this.tick);
    }
    tick(now){
      if(!this.playing)return;
      const delta=this.previous===null?0:Math.max(0,now-this.previous);
      this.previous=now;
      this.position=Math.min(this.size,this.position+delta*this.rate/1170);
      if(this.position===this.size)this.playing=false;
      this.render(this);
      this.frame=this.playing?this.host.requestAnimationFrame(this.tick):null;
    }
    pause(){
      if(!this.playing)return;
      this.playing=false;
      if(this.frame!==null)this.host.cancelAnimationFrame(this.frame);
      this.frame=null;
      this.render(this);
    }
    seek(value){
      this.pause();
      this.position=Math.min(this.size,Math.max(0,value));
      this.render(this);
    }
  }

  function sequence(cases){
    return cases.flatMap((scene,chapter)=>scene.rows.map((row,step)=>({row,chapter,step,scene})));
  }

  // Независимая от текущего шага раскладка. Три сектора для двух вееров
  // и замкнутой цепочки, концентрические ряды для произвольного набора связей.
  function layout(focus,cases,narrow){
    const width=narrow?550:1080, height=narrow?690:464;
    const cx=width/2,cy=height/2;
    const points=new Map([[focus,[cx,cy]]]);
    const sets=cases.map(c=>[...new Set(c.rows.flatMap(r=>[r.sender,r.receiver]))].filter(x=>x!==focus));
    const all=[...new Set(sets.flat())];
    const fans=cases.slice(0,2).map(c=>c.rows[0].sender);
    const dual=cases.length===3 && sets.every((s,i)=>s.length===[5,5,3][i]) && all.length===13 &&
      fans[0]!==focus && fans[1]===focus &&
      cases.slice(0,2).every((c,i)=>c.rows.every(r=>r.sender===fans[i])) &&
      cases[2].rows.at(-1).receiver===cases[2].rows[0].sender;
    if(dual){
      const a=sets[0], b=sets[1], c=sets[2];
      const first=narrow?[[206,177],[74,50],[208,50],[342,50],[476,50]]:
        [[295,222],[160,59],[83,168],[83,288],[160,404]];
      const second=narrow?[[68,450],[82,562],[213,631],[360,631],[482,536]]:
        [[805,47],[973,123],[998,226],[973,332],[805,411]];
      const third=narrow?[[424,229],[479,343],[424,452]]:
        [[694,338],[540,418],[386,338]];
      for(const [names,slots] of [[a,first],[b,second],[c,third]]){
        names.forEach((name,i)=>points.set(name,slots[i]));
      }
    }else if(narrow && all.length>10 && all.length<=16){
      const slots=[[69,72],[206,43],[344,43],[481,72],
        [482,186],[482,295],[482,395],[482,504],
        [481,618],[344,647],[206,647],[69,618],
        [68,504],[68,395],[68,295],[68,186]];
      all.forEach((name,i)=>points.set(name,slots[Math.floor(i*slots.length/all.length)]));
    }else{
      const perRing=narrow?10:16;
      const layers=Math.max(1,Math.ceil(all.length/perRing));
      const w=width+(layers-1)*290,h=height+(layers-1)*192;
      points.set(focus,[w/2,h/2]);
      all.forEach((name,i)=>{
        const layer=Math.floor(i/perRing);
        const n=Math.min(perRing,all.length-layer*perRing);
        const angle=2*Math.PI*(i%perRing)/n+(n%2?0:Math.PI/n);
        points.set(name,[
          w/2+((narrow?203:458)+layer*145)*Math.cos(angle),
          h/2+((narrow?294:189)+layer*96)*Math.sin(angle)
        ]);
      });
      return {width:w,height:h,points};
    }
    return {width,height,points};
  }

  function path(points,focus,row,bend=0){
    const [ax,ay]=points.get(row.sender),[bx,by]=points.get(row.receiver);
    const dx=bx-ax,dy=by-ay,length=Math.hypot(dx,dy)||1;
    // Не проводим чужое ребро сквозь печать связного.
    if(row.sender!==focus && row.receiver!==focus){
      const [cx,cy]=points.get(focus);
      const d=((cx-ax)*(-dy)+(cy-ay)*dx)/length;
      const along=((cx-ax)*dx+(cy-ay)*dy)/length;
      if(along>0&&along<length&&Math.abs(d)<100){
        bend+=(d>0?-1:1)*2.25*(100-Math.abs(d));
      }
    }
    const mx=(ax+bx)/2-dy/length*bend,my=(ay+by)/2+dx/length*bend;
    function port(name,x,y){
      const u=mx-x,v=my-y;
      const k=name===focus ? 84/Math.max(1,Math.hypot(u,v)):
        Math.min(62/Math.max(.001,Math.abs(u)),25/Math.max(.001,Math.abs(v)));
      return [x+u*k,y+v*k];
    }
    const p=port(row.sender,ax,ay),q=port(row.receiver,bx,by);
    const at=t=>{
      const k=1-t;
      return [k*k*p[0]+2*k*t*mx+t*t*q[0], k*k*p[1]+2*k*t*my+t*t*q[1]];
    };
    return {d:"M"+p+" Q"+mx+","+my+" "+q,at,
      end:"translate("+q+") rotate("+Math.atan2(q[1]-my,q[0]-mx)*180/Math.PI+")"};
  }
  return {Clock,sequence,layout,path};
})();
if(typeof module!=="undefined")module.exports=TimeMachine;
