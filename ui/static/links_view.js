  // «Связи счёта» на весь стол дела. Линии и огоньки рисует canvas, счета остаются кнопками:
  // до них можно дойти клавишей Tab.
  const linkData=Links.model(operations,accounts,demo.shops||[],demo.graphLimit||40);
  const RISK_COLORS={high:"#ff6b84",mid:"#ffd166",low:"#7fa9b8",calm:"127,169,184",risky:"255,107,132"};
  const links=(()=>{
    const host=$("links"),stage=$("linkStage"),canvas=$("linkCanvas"),layer=$("linkNodes");
    const pen=canvas.getContext?.("2d")||null;
    let account=null,mode=2,net=null,nodes=new Map(),lines=[],hover=null,frame=null,started=0,settled=false;
    let W=0,H=0,visible=true,history=[],still=null,pulse=0;
    const RISE=820,STEP=16;
    const kind=id=>{
      const a=accounts[id];
      // Источник может быть жертвой, поэтому красным он не бывает.
      return a.role==="источник"||a.level==="средний"?"mid":a.level==="высокий"?"high":"low";
    };
    const ease=t=>t>=1?1:1-Math.pow(1-t,3)*Math.cos(t*2.4);
    const dot=color=>{
      if(!pen)return null;
      const c=document.createElement("canvas");c.width=c.height=36;
      const g=c.getContext("2d"),r=g.createRadialGradient(18,18,0,18,18,18);
      r.addColorStop(0,"#fff");r.addColorStop(.2,"rgba("+color+",.95)");r.addColorStop(.5,"rgba("+color+",.28)");r.addColorStop(1,"rgba("+color+",0)");
      g.fillStyle=r;g.fillRect(0,0,36,36);return c;
    };
    const ember=dot(RISK_COLORS.risky);
    const views=[[1,"1 переход"],[2,"2 перехода"],["group","Вся группа"]].map(([id,label])=>{
      const b=btn("",()=>{mode=id;build();},label);b.dataset.mode=id;return b;
    });
    $("linkModes").replaceChildren(...views);
    $("linkBack").onclick=()=>{const last=history.pop();if(last)center(last,false);};

    function fit(){
      const w=stage.clientWidth,h=stage.clientHeight,k=Math.min(2,window.devicePixelRatio||1);
      if(!w||!h)return false;
      W=w;H=h;canvas.width=Math.round(w*k);canvas.height=Math.round(h*k);pen?.setTransform(k,0,0,k,0,0);
      return true;
    }
    function build(){
      if(!account||host.hidden)return;
      views.forEach(b=>pressed(b,b.dataset.mode===String(mode)));
      const found=mode==="group"?Links.group(linkData,account):Links.network(linkData,account,mode);
      $("linkNone").hidden=!!found;
      net=found||{account,ids:[account],edges:[],hidden:0,places:new Map([[account,[0,0]]])};
      if(!fit())return;
      const narrow=W<560,padX=narrow?50:92,padY=54;
      let far=.001,wide=.001,tall=.001;
      for(const [x,y] of net.places.values()){far=Math.max(far,Math.hypot(x,y));wide=Math.max(wide,Math.abs(x));tall=Math.max(tall,Math.abs(y));}
      const spread=net.group?[wide,tall]:[far,far];
      const sx=Math.min((W/2-padX)/spread[0],net.ids.length<5?310:900),sy=Math.min((H/2-padY)/spread[1],net.ids.length<5?170:600);
      const before=nodes,origin=before.get(account);
      const cx=W/2,cy=H/2,start=origin?[origin.x,origin.y]:[cx,cy];
      nodes=new Map();
      const near=new Set([account,...net.edges.filter(e=>e.source===account||e.target===account).flatMap(e=>[e.source,e.target])]);
      const order=net.ids.slice().sort((a,b)=>Math.hypot(...net.places.get(a))-Math.hypot(...net.places.get(b))||(a<b?-1:1));
      order.forEach((id,i)=>{
        const [px,py]=net.places.get(id),old=before.get(id);
        const a=accounts[id],type=kind(id);
        const el=old?.el||btn("lnNode",()=>id===account?inspect(id):center(id),span("lnDot"),span("lnName",id));
        el.onpointerenter=el.onfocus=()=>{hover=id;focusInfo();};
        el.onpointerleave=el.onblur=()=>{hover=null;focusInfo();};
        el.dataset.kind=type;
        el.classList.toggle("chosen",id===account);
        el.classList.toggle("named",net.ids.length<15||near.has(id)||type==="high");
        const tx=cx+px*sx,ty=cy-py*sy;
        el.dataset.side=id===account?"below":Math.abs(tx-cx)<W*.09||(!net.group&&far>1.9&&Math.hypot(px,py)<1.9)?ty<=cy?"above":"below":tx<cx?"left":"right";
        title(el,id+" · оценка "+a.score+", "+a.level+" риск · "+a.role+(id===account?" · открыть карточку":" · сделать центром"));
        nodes.set(id,{id,el,type,from:old?[old.x,old.y]:start,to:[tx,ty],x:0,y:0,delay:old?0:120+i*STEP,fresh:!old});
      });
      layer.replaceChildren(...[...nodes.values()].map(n=>n.el));
      const both=new Set(net.edges.map(e=>e.source+"\n"+e.target));
      lines=net.edges.map((e,i)=>({...e,a:nodes.get(e.source),b:nodes.get(e.target),
        bend:both.has(e.target+"\n"+e.source)?.16:.05,phase:(i*.37)%1}));
      const plain=make("strong","",account);
      $("linkTitle").replaceChildren("Связи счёта ",plain);
      const high=net.ids.filter(id=>accounts[id].level==="высокий").length;
      $("linkCount").textContent=(net.group?"Группа "+net.group+". ":"")+"Счетов: "+net.ids.length+", с высоким риском: "+high+
        (net.hidden?". Ещё "+net.hidden+" не поместились":"");
      $("linkHint").textContent=net.group?"Эти счета чаще переводят друг другу, чем остальным. Группа не значит «сообщники» и не влияет на оценку.":
        "Нажмите на счёт, и он станет центром. Огоньки бегут по переводам с высоким риском.";
      $("linkBack").disabled=!history.length;
      hover=null;focusInfo();
      settled=false;still=null;started=0;pulse=1;run();
    }
    function center(id,remember=true){
      if(remember&&account&&account!==id)history.push(account);
      account=id;build();
      commit({view:"case",inspectAccount:id});
    }
    function focusInfo(){
      const id=hover||account,a=accounts[id];
      if(!a)return;
      const near=new Set([id]);
      for(const e of net.edges)if(e.source===id||e.target===id){near.add(e.source);near.add(e.target);}
      for(const n of nodes.values())n.el.classList.toggle("dim",!!hover&&!near.has(n.id));
      layer.classList.toggle("looking",!!hover);
      put("linkInfo",span("lnWhat",hover&&hover!==account?"Под курсором":"В центре"),make("strong","lnId",id),
        div("bar",level(a),span("lnRole",a.role)),
        div("lnSums",div("",make("small","","Получил"),make("b","",a.incoming),make("small","",a.nIn+" "+many(a.nIn,"перевод","перевода","переводов"))),
          div("",make("small","","Отправил"),make("b","",a.outgoing),make("small","",a.nOut+" "+many(a.nOut,"перевод","перевода","переводов")))),
        div("lnWhy",...a.reasons.slice(0,3).map(r=>make("p","",r))),
        btn("btn",()=>inspect(id),"Карточка счёта",icon("bank")));
      if(settled){still=null;if(!frame)run();}
    }
    const many=(n,one,few,lots)=>n%10===1&&n%100!==11?one:n%10>1&&n%10<5&&(n%100<12||n%100>14)?few:lots;

    function curve(l){
      const {a,b}=l,dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy)||1;
      const mx=(a.x+b.x)/2-dy*l.bend,my=(a.y+b.y)/2+dx*l.bend;
      const cut=(p,r)=>{const u=mx-p.x,v=my-p.y,k=r/(Math.hypot(u,v)||1);return [p.x+u*k,p.y+v*k];};
      const size=n=>n.id===account?25:n.type==="low"?11:15;
      return {p:cut(a,size(a)),q:cut(b,size(b)+5),m:[mx,my],d};
    }
    function drawLines(g,grown){
      for(const l of lines){
        const c=curve(l);l.c=c;
        if(c.d<34)continue;
        const mine=!hover||l.source===hover||l.target===hover;
        const alpha=(l.risky?.92:hover&&mine?.85:.34)*(mine?1:.12)*grown;
        g.strokeStyle="rgba("+(l.risky?RISK_COLORS.risky:hover&&mine?"163,211,228":RISK_COLORS.calm)+","+alpha+")";
        g.fillStyle=g.strokeStyle;g.lineWidth=l.risky?2.2:hover&&mine?1.8:1;
        g.beginPath();g.moveTo(...c.p);g.quadraticCurveTo(...c.m,...c.q);g.stroke();
        const angle=Math.atan2(c.q[1]-c.m[1],c.q[0]-c.m[0]),s=l.risky?9:6;
        g.beginPath();g.moveTo(c.q[0]+Math.cos(angle)*5,c.q[1]+Math.sin(angle)*5);
        g.lineTo(c.q[0]-Math.cos(angle-.42)*s,c.q[1]-Math.sin(angle-.42)*s);
        g.lineTo(c.q[0]-Math.cos(angle+.42)*s,c.q[1]-Math.sin(angle+.42)*s);g.fill();
      }
    }
    function paint(now){
      frame=null;
      if(!pen||host.hidden)return;
      if(!started)started=now;
      const time=now-started;
      if(!settled){
        let busy=false;
        for(const n of nodes.values()){
          const t=reduce.matches?1:Math.max(0,Math.min(1,(time-n.delay)/RISE)),k=ease(t);
          if(t<1)busy=true;
          n.x=n.from[0]+(n.to[0]-n.from[0])*k;n.y=n.from[1]+(n.to[1]-n.from[1])*k;
          n.el.style.transform="translate("+n.x.toFixed(1)+"px,"+n.y.toFixed(1)+"px)";
          n.el.style.opacity=n.fresh?Math.min(1,t*3).toFixed(2):"1";
        }
        settled=!busy;still=null;
      }
      pen.clearRect(0,0,W,H);
      if(settled){
        // Линии больше не меняются: рисуем их один раз, дальше двигаются только огоньки.
        if(!still){
          still=document.createElement("canvas");still.width=canvas.width;still.height=canvas.height;
          const g=still.getContext("2d");g.scale(canvas.width/W,canvas.height/H);drawLines(g,1);
        }
        pen.drawImage(still,0,0,W,H);
      }else drawLines(pen,reduce.matches?1:Math.min(1,time/600));
      const home=nodes.get(account);
      if(pulse>0&&!reduce.matches){
        const t=Math.min(1,time/1100);
        for(const lag of [0,.22]){
          const k=Math.max(0,Math.min(1,(t-lag)/(1-lag)));
          if(!k)continue;
          pen.strokeStyle="rgba(37,244,200,"+.55*(1-k)+")";pen.lineWidth=1.6;
          pen.beginPath();pen.arc(home.x,home.y,24+k*Math.min(W,H)*.46,0,7);pen.stroke();
        }
        if(t===1)pulse=0;
      }
      let sparks=false;
      if(!reduce.matches&&time>500)for(const l of lines){
        if(!l.risky||!l.c||l.c.d<34||(hover&&l.source!==hover&&l.target!==hover))continue;
        sparks=true;
        const {p,m,q,d}=l.c,speed=Math.max(1100,d*7);
        for(let i=0;i<(d>260?2:1);i++){
          const t=(time/speed+l.phase+i*.5)%1,u=1-t;
          const x=u*u*p[0]+2*u*t*m[0]+t*t*q[0],y=u*u*p[1]+2*u*t*m[1]+t*t*q[1],s=22*Math.min(1,t*6,(1-t)*6);
          pen.drawImage(ember,x-s/2,y-s/2,s,s);
        }
      }
      if((!settled||sparks||pulse>0)&&visible&&!document.hidden)run();
    }
    function run(){if(!frame&&pen)frame=requestAnimationFrame(paint);}
    // Граф за краем экрана не рисуем. Следить начинаем при первом показе.
    let watcher=null;
    const watch=()=>{
      if(watcher||typeof IntersectionObserver==="undefined")return;
      watcher=new IntersectionObserver(([e])=>{visible=e.isIntersecting;if(visible)run();});watcher.observe(stage);
    };
    document.addEventListener("visibilitychange",()=>{if(!document.hidden)run();});
    return {
      show(id,view){watch();history=[];nodes=new Map();account=id;if(view)mode=view;build();},
      resize(){if(!host.hidden&&account&&(stage.clientWidth!==W||stage.clientHeight!==H))build();},
      stop(){if(frame)cancelAnimationFrame(frame);frame=null;},
      get account(){return account;}
    };
  })();
  const riskiest=c=>Object.keys(c.roles).filter(id=>Object.hasOwn(accounts,id)).reduce((a,b)=>accounts[b].score>accounts[a].score?b:a);
  function changeLens(name,id){
    const on=name==="links",was=!$("links").hidden;
    if(on){playback?.pause();stopMotion();}
    $("desk").hidden=on;$("links").hidden=!on;
    pressed($("routeLens"),!on);pressed($("linksLens"),on);
    if(on)links.show(id||links.account||riskiest(current));
    else if(was){links.stop();if(screen==="case")requestAnimationFrame(()=>resize());}
  }
  $("routeLens").onclick=()=>changeLens("route");
  $("linksLens").onclick=()=>changeLens("links",riskiest(current));
