"use strict";

// Геометрия автономного показа. Для каждого дела координаты зависят
// от всего маршрута и размера поля, а не от текущего кадра.
const Trail = (() => {
  const clip = (x, a, b) => Math.min(b, Math.max(x, a));
  const rowsOf = scene => scene.rows;
  const names = scene => [...new Set(rowsOf(scene).flatMap(t => [t.sender, t.receiver]))];
  const label = name => name.replace(/^◈\s*/, "");
  function shape(scene) {
    const bank = rowsOf(scene).filter(t => !t.wallet);
    if (bank.at(-1).receiver === bank[0].sender) return "circle";
    if (bank.every(t => t.sender === bank[0].sender)) return "fan";
    return "chain";
  }

  function plan(scene, w, h) {
    const ids=names(scene), kind=shape(scene);
    const columns=new Map();
    for(const {x,id} of scene.nodes){
      if(!columns.has(x))columns.set(x,[]);
      columns.get(x).push(id);
    }
    const count=Math.max(...Array.from(columns.values(),l=>l.length));
    const spread=kind!=="circle" && count>=4;
    const pad=scene.wallets?87:w<600?55:76;
    const cols=columns.size;
    const compact=kind==="chain" && count===1 && ids.length<=6 && ids.length>=4 && w<cols*112;
    const viewWidth=w, viewHeight=h;
    if(compact) {
      w=Math.max(w,scene.wallets?405:324);
      h=Math.max(h,275);
    } else if(spread) {
      w=Math.max(w,cols*200);
      h=Math.max(h,count*54+34);
    } else {
      w=Math.max(w,cols*113+(scene.wallets?78:0),330);
      if(kind!=="circle") h=Math.max(h,130*count+16);
    }
    // Счета друг под другом: круг уменьшаем так, чтобы под ним поместилась подпись в две строки.
    const room=kind!=="circle" && count>1?(h-84-58*(count-1))/(2*count):41;
    const r=spread?17:compact?21:Math.round(clip(Math.min(h*.11,w/(Math.max(3,cols)*4.1),room),19,41));
    const top=r+14,bottom=h-r-70;
    const x=t=>pad+(w-2*pad)*t;
    const y=t=>top+(bottom-top)*t;
    const nodes=Object.create(null);
    if(kind==="circle"){
      ids.forEach((name,i)=>{
        const angle=2*Math.PI*i/ids.length;
        nodes[name]=[x(.5+.49*Math.sin(angle)),y(.5-.49*Math.cos(angle))];
      });
    }else if(compact){
      const n=Math.ceil(ids.length/2);
      ids.forEach((name,i)=>{
        const a=i<n?i:2*n-i-1;
        nodes[name]=[x(a/(n-1)),i<n?top:bottom];
      });
    }else{
      [...columns.keys()].sort((a,b)=>a-b).forEach((k,i)=>{
        const col=columns.get(k);
        col.forEach((name,j)=>{
          const u=i/Math.max(1,cols-1);
          const v=col.length>1?j/(col.length-1):count===1&&cols>2?
            [.66,.08,.29,.92,.66,.12,.4][i%7]:.5;
          nodes[name]=spread?[176+(w-352)*u,35+(h-70)*v]:[x(u),y(v)];
        });
      });
    }
    const pairs=new Map();
    for(const row of scene.rows){
      const key=JSON.stringify([row.sender,row.receiver]);
      if(!pairs.has(key))pairs.set(key,[]);
      pairs.get(key).push(row);
    }
    const edges = rowsOf(scene).map(row => {
      const [ax,ay] = nodes[row.sender], [bx,by] = nodes[row.receiver];
      const sign = Math.sign(bx-ax) || 1, gap = r+8;
      const p = [ax+gap*sign,ay], q = [bx-gap*sign,by];
      const group=pairs.get(JSON.stringify([row.sender,row.receiver]));
      const lift=(group.indexOf(row)-(group.length-1)*.5)*Math.min(52,(h-100)/group.length);
      const dx = (q[0]-p[0])*.46;
      let a=[p[0]+dx,ay+lift], b=[q[0]-dx,by+lift];
      if (ax===bx) {
        const side=ax<w/2?-1:1;
        p[0]=ax+side*gap; q[0]=bx+side*gap;
        a=[ax+side*(pad-1),ay]; b=[bx+side*(pad-1),by];
      }
      const bezier=(start,c1,c2,end)=>Array.from({length:41},(_,j)=>{
        const t=j/40,u=1-t;
        return start.map((v,k)=>u*u*u*v+3*u*u*t*c1[k]+3*u*t*t*c2[k]+t*t*t*end[k]);
      });
      const line=bezier(p,a,b,q);
      const d="M"+p+" C"+a+" "+b+" "+q;
      const angle=Math.atan2(q[1]-b[1],q[0]-b[0])*180/Math.PI;
      return {line, d, angle, end:q, wallet:row.wallet};
    });
    return {nodes, edges, r, w, h, viewWidth, viewHeight, spread};
  }

  // Четыре серии остаются на одних осях. В каждом кадре меняются только линии.
  function plot(scene, layout, colors) {
    const {edges,w,h}=layout;
    const frames = scene.rows.map((frame,index)=>{
      const groups = [[],[],[],[]];
      for(let i=0;i<=index;i++){
        const edge = edges[i];
        groups[(i===index ? 2:0)+(edge.wallet ? 1:0)].push(...edge.line,null);
      }
      const data = groups.map((points,k)=>({
        type:"scatter",mode:"lines",hoverinfo:"skip",connectgaps:false,
        line:{color:k%2 ? colors.violet : k>1 ? colors.accent : colors.past,
              dash:k%2 ? "dot" : "solid",width:k>1 ? 3.4 : 2.4,simplify:false},
        opacity:k>1 ? 1 : .82,
        x:points.map(p=>p && p[0]), y:points.map(p=>p && p[1])
      }));
      return {name:String(index),traces:[0,1,2,3],data};
    });
    const axis = {visible:false,fixedrange:true,autorange:false};
    return {frames,layout:{width:w,height:h,autosize:false,showlegend:false,dragmode:false,hovermode:false,
      margin:{t:0,b:0,l:0,r:0,pad:0,autoexpand:false},
      paper_bgcolor:"rgba(0,0,0,0)",plot_bgcolor:"rgba(0,0,0,0)",
      xaxis:{...axis,range:[0,w]},yaxis:{...axis,range:[h,0]}}};
  }
  return {plan,plot,shape,rowsOf,names,label};
})();
if (typeof module !== "undefined") module.exports=Trail;
