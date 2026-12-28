"use strict";

// Граф «Связи счёта». Кого показать, решают те же правила, что в tracelite/graph.py:
// первый и второй круг, через магазины дальше не идём, сначала самые рискованные.
// Оценок здесь нет: они приходят готовыми.
const Links=(()=>{
  const byRisk=scores=>(a,b)=>scores(b)-scores(a)||(a<b?-1:a>b?1:0);

  function model(operations,accounts,shops=[],limit=40){
    const near=new Map(),pairs=new Map();
    const touch=(a,b)=>{if(!near.has(a))near.set(a,new Set());near.get(a).add(b);};
    for(const t of operations){
      touch(t.sender,t.receiver);touch(t.receiver,t.sender);
      const key=t.sender+"\n"+t.receiver;
      if(!pairs.has(key))pairs.set(key,{source:t.sender,target:t.receiver,count:0,value:0,score:0,risky:false,ids:[]});
      const e=pairs.get(key);
      e.count++;e.value+=t.value;e.score=Math.max(e.score,t.score);e.ids.push(t.id);
      if(t.level==="высокий")e.risky=true;
    }
    return {near,pairs:[...pairs.values()],accounts,shops:new Set(shops),limit};
  }

  function network(m,account,depth){
    const score=id=>m.accounts[id]?.score||0, order=byRisk(score);
    const parents=new Map();
    let ring=[account];
    for(let step=0;step<depth;step++){
      const next=[];
      for(const a of ring.slice().sort(order)){
        if(a!==account && m.shops.has(a))continue;
        for(const b of [...(m.near.get(a)||[])].sort())if(b!==account && !parents.has(b)){parents.set(b,a);next.push(b);}
      }
      ring=next;
    }
    const shown=new Set([account]);
    for(const a of [...parents.keys()].sort(order)){
      const extra=[a,parents.get(a)].filter(x=>!shown.has(x));
      if(shown.size+extra.length<=m.limit)extra.forEach(x=>shown.add(x));
    }
    const edges=m.pairs.filter(e=>shown.has(e.source)&&shown.has(e.target));
    return {account,ids:[...shown],parents,edges,hidden:parents.size+1-shown.size,places:rings(m,account,parents,shown)};
  }

  // Слева те, кто только присылал деньги, справа те, кто только получал, остальные сверху и снизу.
  function rings(m,account,parents,shown){
    const sides=new Map();
    const from=new Set(),to=new Set();
    for(const e of m.pairs){if(e.target===account)from.add(e.source);if(e.source===account)to.add(e.target);}
    for(const a of from)sides.set(a,"left");
    for(const a of to)sides.set(a,"right");
    [...from].filter(a=>to.has(a)).sort().forEach((a,i)=>sides.set(a,i%2?"bottom":"top"));
    const first=[...shown].filter(a=>parents.get(a)===account).sort();
    const second=[...shown].filter(a=>a!==account && parents.get(a)!==account)
      .sort((a,b)=>first.indexOf(parents.get(a))-first.indexOf(parents.get(b))||(a<b?-1:1));
    const places=new Map([[account,[0,0]]]);
    circle(first,a=>sides.get(a),1,places);
    circle(second,a=>sides.get(parents.get(a)),2,places);
    return places;
  }
  function circle(list,sideOf,radius,places){
    const groups={left:[],right:[],top:[],bottom:[]};
    for(const a of list)groups[sideOf(a)].push(a);
    const flanks=Math.max(groups.left.length,groups.right.length),poles=Math.max(groups.top.length,groups.bottom.length);
    const width=180*flanks/Math.max(flanks+poles,1);
    const arcs={left:[180-width/2,width],right:[width/2,-width],top:[180-width/2,width-180],bottom:[180+width/2,180-width]};
    for(const [side,group] of Object.entries(groups)){
      const [start,size]=arcs[side];
      group.forEach((a,i)=>{
        const angle=(start+size*(i+.5)/group.length)*Math.PI/180;
        const crowded=Math.abs(size)*Math.PI/180*radius/group.length<.2;
        const r=crowded?radius+.4*(i%2):radius;
        places.set(a,[r*Math.cos(angle),r*Math.sin(angle)]);
      });
    }
  }

  // Группа: выбранный счёт закреплён в центре, остальных расставляют пружины. Без случайных чисел.
  function group(m,account){
    const number=m.accounts[account]?.group;
    if(!number)return null;
    const ids=[account,...Object.keys(m.accounts).filter(a=>a!==account && m.accounts[a].group===number).sort()];
    const inside=new Set(ids),edges=m.pairs.filter(e=>inside.has(e.source)&&inside.has(e.target));
    const at=new Map([[account,[0,0]]]), level=new Map([[account,0]]);
    for(const a of level.keys())for(const b of [...(m.near.get(a)||[])].sort())
      if(inside.has(b)&&!level.has(b))level.set(b,level.get(a)+1);
    ids.slice(1).forEach((a,i)=>{
      const t=i*2.39996,r=.35+.5*(level.get(a)||1);
      at.set(a,[r*Math.cos(t),r*Math.sin(t)]);
    });
    const links=[...new Set(edges.map(e=>[e.source,e.target].sort().join("\n")))].map(k=>k.split("\n"));
    const want=1.05;
    for(let step=0;step<320;step++){
      const heat=.16*(1-step/320), push=new Map(ids.map(a=>[a,[0,0]]));
      for(let i=0;i<ids.length;i++)for(let j=i+1;j<ids.length;j++){
        const p=at.get(ids[i]),q=at.get(ids[j]);
        const dx=p[0]-q[0],dy=p[1]-q[1],d=Math.max(.02,Math.hypot(dx,dy)),f=want*want/d/d;
        const u=push.get(ids[i]),v=push.get(ids[j]);
        u[0]+=dx*f;u[1]+=dy*f;v[0]-=dx*f;v[1]-=dy*f;
      }
      for(const [a,b] of links){
        const p=at.get(a),q=at.get(b),dx=p[0]-q[0],dy=p[1]-q[1],d=Math.max(.02,Math.hypot(dx,dy)),f=d/want;
        const u=push.get(a),v=push.get(b);
        u[0]-=dx*f;u[1]-=dy*f;v[0]+=dx*f;v[1]+=dy*f;
      }
      for(const a of ids.slice(1)){
        const [x,y]=push.get(a),d=Math.hypot(x,y)||1,k=Math.min(d,heat)/d,p=at.get(a);
        p[0]+=x*k;p[1]+=y*k;
      }
    }
    return {account,ids,parents:new Map(),edges,hidden:0,places:lay(at),group:number};
  }
  // Экран шире, чем выше: поворачиваем рисунок длинной стороной вдоль экрана и ставим посередине.
  function lay(at){
    const all=[...at.values()],n=all.length;
    const mx=all.reduce((s,p)=>s+p[0],0)/n,my=all.reduce((s,p)=>s+p[1],0)/n;
    let a=0,b=0,c=0;
    for(const [x,y] of all){a+=(x-mx)**2;b+=(x-mx)*(y-my);c+=(y-my)**2;}
    const turn=-Math.atan2(2*b,a-c)/2,cos=Math.cos(turn),sin=Math.sin(turn);
    const out=new Map([...at].map(([id,[x,y]])=>[id,[(x-mx)*cos-(y-my)*sin,(x-mx)*sin+(y-my)*cos]]));
    const xs=[...out.values()].map(p=>p[0]),ys=[...out.values()].map(p=>p[1]);
    const ox=(Math.min(...xs)+Math.max(...xs))/2,oy=(Math.min(...ys)+Math.max(...ys))/2;
    for(const p of out.values()){p[0]-=ox;p[1]-=oy;}
    return out;
  }
  return {model,network,group};
})();
if(typeof module!=="undefined")module.exports=Links;
