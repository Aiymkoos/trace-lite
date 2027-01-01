"use strict";

window.startRehearsal = function startRehearsal(demo,boot={},send=()=>{}) {
  const $ = id => document.getElementById(id);
  const root = document.documentElement;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const {cases,accounts,operations,linkers,normal,quality} = demo;
  for(const map of [accounts,linkers,...cases.map(c=>c.roles)])Object.setPrototypeOf(map,null);
  const bankCases = cases.filter(c=>!c.wallets);
  // Стабильная сортировка оставляет исходную хронологию при равных оценках.
  const byRisk=operations.slice().sort((a,b)=>b.score-a.score);
  const flags=demo.flags, txById=new Map(operations.map(t=>[t.id,t]));
  const annotations=boot.annotations||{};
  const reviews=annotations.reviews||{}, marks=new Set(Object.keys(reviews));
  let syncing=true, page=0, panel="", machine, reviewFilter="";
  let waiting=null;   // раздел, который мы сами только что открыли и о котором сообщили Streamlit
  const commit=(extra={})=>{
    if(!syncing)waiting={view:extra.view||screen,until:Date.now()+2000};
    if(!syncing)send({view:screen,caseId:current?.id,txId:rows[playback?.drawn]?.id,
      walletMode:!!current?.wallets,annotations:{reviews,board},...extra});
  };
  const icons = {
    profile:"M3 20h18M5 16V7h2v9M11 16V3h2v13m4 0v-5h2v5",
    db:"M4 5c0-4 16-4 16 0s-16 4-16 0Zm0 0v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0",
    signal:"M3 19v-3m6 3v-7m6 7V8m6 11V4",
    graph:"M8 6a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm14 2a3 3 0 1 1-6 0 3 3 0 0 1 6 0Zm-9 11a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM8 6l8 2M6 9l3 7m3 0 5-6",
    chart:"M20 12a8.5 8.5 0 1 1-9-9m4-1v7h7a8 8 0 0 0-7-7Z",
    sun:"M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5",
    moon:"M20.6 14.2A9 9 0 0 1 9.8 3.4a9 9 0 1 0 10.8 10.8Z",
    down:"m6 9 6 6 6-6",back:"M20 12H4m7-7-7 7 7 7",
    arrow:"M4 12h16m-7-7 7 7-7 7",right:"m9 6 6 6-6 6",
    wallet:"M4 6.5 17 3v4M6 7h13a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2M21 12h-6v4h6",
    flag:"M5 21V4c5-4 9 4 15 0v10c-6 4-10-4-15 0",
    clock:"M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 6v6l4 2",
    expand:"M8 4H4v4m12-4h4v4M4 16v4h4m8 0h4v-4",
    shrink:"M4 8h4V4m8 0v4h4M8 20v-4H4m16 0h-4v4",
    prev:"M5 5v14M19 5 9 12l10 7Z",next:"M19 5v14M5 5l10 7-10 7Z",
    play:"M6 4.6c0-1.1.9-1.6 1.9-1L20 11c.9.5.9 1.5 0 2L7.9 20.4c-1 .6-1.9.1-1.9-1Z",
    pause:"M5 4h4v16H5zm10 0h4v16h-4z",
    again:"M3.5 11A8.5 8.5 0 1 1 5 17M3 4v7h7",
    bank:"M3 9v-2l9-5 9 5v2H3ZM6 12v6m6-6v6m6-6v6M3 21h18",
    exchange:"M3 8h17l-5-5m6 13H4l5 5",
    receive:"M12 2v12m-5-5 5 5 5-5M4 15v5a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-5",
    link:"M9 14.5a5 5 0 0 1 0-7l4-4a5 5 0 0 1 7 7l-1.5 1.6M15 9.5a5 5 0 0 1 0 7l-4 4a5 5 0 0 1-7-7l1.5-1.6",
    close:"M6 6l12 12M6 18 18 6",check:"m4 12 5 5L20 6",
    search:"M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0Zm-2 6 6 6",
    download:"M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
    shield:"M12 22C9 21 4 17 4 12V5l8-3 8 3v7c0 5-5 9-8 10ZM9 12l2 2 4-4",
    file:"M5 3h10l4 4v14H5ZM9 11h6m-6 5h6",
    circle:"M20 5v5h-5M4 19v-5h5M5 9A8 8 0 0 1 20 10M4 14a8 8 0 0 0 15 1",
    chain:"M3 18h4l8-12h6M7 6h-4m18 12h-4",
    gather:"M3 4l8 8M3 12h8M3 20l8-8m0 0h9m-4-4 4 4-4 4",
    loop:"M4 13a8 8 0 0 1 14-6l2 2M20 4v5h-5M20 11a8 8 0 0 1-14 6l-2-2M4 20v-5h5",
    steps:"M3 5h18M5 20v-9m5 9v-9m5 9v-9m5 9v-9",
    spike:"M3 20h18M5 20v-4m5 4v-3m5 3V3m0 0-3 3m3-3 3 3m1 14v-4",
    pins:"M10 8c0 3-3 6-3 6s-3-3-3-6a3 3 0 0 1 6 0ZM20 14c0 3-3 6-3 6s-3-3-3-6a3 3 0 0 1 6 0ZM8 18h4",
    fan:"M3 12h17M6 12l9-8h5M6 12l9 8h5"
  };
  function svg(tag, attrs={}) {
    const n=document.createElementNS("http://www.w3.org/2000/svg",tag);
    for(const [k,v] of Object.entries(attrs)) n.setAttribute(k,v);
    return n;
  }
  function icon(key) {
    const part=svg("svg",{class:"ico",viewBox:"0 0 24 24","aria-hidden":"true"});
    const p=svg("path",{d:icons[key]});
    if(["play","pause","prev","next"].includes(key)) p.setAttribute("fill","currentColor");
    part.append(p);return part;
  }
  function make(tag,cls,...parts) {
    const n=document.createElement(tag);
    if(cls) n.className=cls;
    n.append(...parts);return n;
  }
  const span=(...p)=>make("span",...p);
  const div=(...p)=>make("div",...p);
  const btn=(cls,fn,...p)=>{const b=make("button",cls,...p);b.onclick=fn;return b;};
  const put=(id,...p)=>$(id).replaceChildren(...p);
  const pressed=(n,b)=>n.setAttribute("aria-pressed",String(b));
  function title(n,t){n.title=t;n.setAttribute("aria-label",t);}
  const level = item => span("pill "+({"высокий":"high","средний":"mid","низкий":"low"}[item.level]||""),item.score+" · "+item.level);
  const riskTag = c => span("riskTag",icon("signal"),"Риск "+c.risk);
  const preview = c => Trail.rowsOf(c);
  const jumpTo = id => bankCases.find(c=>c.id===id);
  const marked = c=>marks.has(c.id);
  let timer, presentation=null;
  function notify(message) {
    clearTimeout(timer);put("toast",message);$("toast").hidden=false;
    timer=setTimeout(()=>$("toast").hidden=true,3400);
  }
  for(const target of document.querySelectorAll("[data-icon]"))target.prepend(icon(target.dataset.icon));

  const resume=cases.find(c=>c.id===boot.caseId&&!!c.wallets===!!boot.walletMode);
  let current=resume||jumpTo(boot.caseId)||jumpTo(txById.get("T000743")?.cases[0])||bankCases[0];
  let screen="case", rows=current?preview(current):[], playback;
  let chart, nodes, sequences, ticks, movement, drawn=-1, wasPlaying=false;
  let markOnly=false, accountMode=false, compare=false, watch;
  let columns=[];
  function printFace(item){
    watch=Engraving.dial();
    put("filigree",Engraving.grid());
    put("dial",watch.ornament,watch.out);
    put("folio","Дело "+item.id+"  /  "+item.date);
    put("bars",Engraving.serial(item.id+rows.map(r=>r.id).join("")));
    const max=Math.max(...item.values);
    columns=rows.map((row,i)=>{
      const size=item.values[i]/max*100;
      const ink=span("columnInk");
      const col=btn("column"+(row.wallet?" probable":""),()=>playback.seek(i),
        span("columnTrack",ink,span("columnAmount",row.amount)),make("time","columnClock",row.clock));
      col.style.setProperty("--level",size+"%");
      col.style.setProperty("--ratio",String(size/100));
      col.style.setProperty("--index",String(i));
      title(col,(row.wallet?"Вероятная связь":"Перевод")+" · "+row.clock+" · "+row.amount+
        " · "+row.sender+" → "+Trail.label(row.receiver));
      return col;
    });
    put("profile",...columns);
    $("profile").style.setProperty("--count",String(rows.length));
    $("ribbonMode").hidden=!isRibbon();
    changeMode(false,false);
  }
  function changeMode(profile,animate=true){
    compare=profile;
    if(screen==="case")presentation?.switchTo(profile==="ribbon"?"ribbon":"route");
    $("world").hidden=!!profile;
    $("stream").hidden=profile!=="ribbon";
    pressed($("ribbonMode"),profile==="ribbon");
    if(profile==="ribbon")drawRibbon(Math.max(0,drawn));
    const bars=profile===true;
    pressed($("mapMode"),!profile);pressed($("barMode"),bars);
    $("nodes").hidden=profile;
    // Размер графа сохраняется для кадров Plotly на обороте.
    $("routes").style.visibility=profile?"hidden":"visible";
    $("key").hidden=profile;
    $("profileHint").hidden=!profile;
    $("profile").hidden=!bars;
    $("face").classList.toggle("comparison",profile);
    $("profileHint").textContent=profile==="ribbon"?"Ширина ленты пропорциональна сумме":current.wallets?"Пунктир — вероятная связь":"Сумма каждого шага в тенге";
    $("stage").setAttribute("aria-label",profile?"Суммы переводов в порядке времени":"Счета в деле. Выберите счёт для подробностей.");
    if(animate && !reduce.matches && $("stage").animate){
      const direction=profile?1:-1;
      $("stage").animate([
        {transform:"perspective(950px) rotateX("+direction*6+"deg) translateY("+direction*12+"px)",opacity:.08},
        {transform:"perspective(950px) rotateX(0deg) translateY(0)",opacity:1}
      ],{duration:380,easing:"cubic-bezier(.18,.77,.22,1)"});
    }
  }
  $("ribbonMode").onclick=()=>changeMode("ribbon");
  $("mapMode").title="Показать счета и переводы (M)";
  $("barMode").title="Сравнить суммы по шагам (M)";
  $("mapMode").onclick=()=>changeMode(false);
  $("barMode").onclick=()=>changeMode(true);
  // Единственный слой блика, без цикла отрисовки в покое.
  const light=$("shimmer");
  $("face").onpointermove=e=>{
    if(e.pointerType!=="mouse" || reduce.matches)return;
    const r=$("face").getBoundingClientRect();
    light.style.transform="translate3d("+(e.clientX-r.left)+"px,"+(e.clientY-r.top)+"px,0)";
    light.style.opacity="1";
  };
  $("face").onpointerleave=()=>{light.style.opacity="0";};
  if(reduce.addEventListener)reduce.addEventListener("change",()=>{
    if(reduce.matches){stopMotion();light.style.opacity="0";}
  });
  const colors = () => {
    const css=getComputedStyle(root);
    return Object.fromEntries(["accent","past","violet"].map(k=>[k,css.getPropertyValue("--"+(k==="accent"?"now":k)).trim()]));
  };
  const activeColor = isWallet => isWallet ? "var(--violet)" : "var(--now)";
  const doneColor = isWallet => isWallet ? "var(--violet)" : "var(--past)";
  const circleIcon = role => ({"источник":"bank","посредник":"exchange","получатель":"receive","кошелёк":"wallet"}[role]||"graph");

  // SVG задаёт пунктирный ориентир и подписи. Для активных линий используем
  // кадры Plotly. До их готовности тот же маршрут доступен без задержки.
  // На сайте Plotly в окно не загружаем: 4,7 МБ ради тех же линий. Их рисует SVG.
  function createChart(scene,layout,index) {
    const host=div("layer"), plot=div("plot");
    const guide=svg("svg",{class:"guide"}), over=svg("svg",{class:"arrows"});
    const tracer=div("tracer");tracer.hidden=true;
    for(let k=0;k<7;k++){
      const spark=span("ember");
      spark.style.setProperty("--tail",String(k));
      tracer.append(spark);
    }
    const paths=layout.edges.map(edge=>{
      const hint=svg("path",{d:edge.d});
      const sheath=svg("path",{d:edge.d,class:"sheath"});
      guide.append(hint,sheath);
      const line=svg("path",{d:edge.d,"stroke-width":3,"stroke-dasharray":edge.wallet?"3 6":"none",fill:"none"});
      const head=svg("path",{d:"M1 0 -10 -5 -8 0 -10 5Z",transform:"translate("+edge.end+") rotate("+edge.angle+")"});
      over.append(line,head);
      return {hint,line,head,sheath};
    });
    host.append(guide,plot,over,tracer);
    $("routes").replaceChildren(host);
    let native=false, disposed=false, ready=false, shown=index, painting=false;
    // При смене дела Plotly может ещё добавлять кадры в старый слой.
    let mounting=true, purged=false;
    function release(){
      if(!disposed || mounting || painting || purged)return;
      purged=true;
      if(typeof Plotly!=="undefined"&&plot.data)Plotly.purge(plot);
    }
    const view = () => {
      paths.forEach(({hint,line,head,sheath},i)=>{
        const active=i===shown, wallet=layout.edges[i].wallet;
        const color=active?activeColor(wallet):doneColor(wallet);
        hint.style.display=i>shown ? "" : "none";
        head.style.display=i<=shown ? "" : "none";
        head.style.fill=color;
        sheath.style.display=active && !wallet?"":"none";
        line.style.stroke=color;
        line.style.display=!native && i<=shown ? "" : "none";
      });
    };
    const spec=Trail.plot(scene,layout,colors());
    const fallback=()=>{
      if(disposed) return;
      native=false;ready=false;plot.hidden=true;view();
      notify("Включена резервная отрисовка. Шкала и пуск доступны.");
    };
    async function paint(i) {
      shown=i;
      if(!ready || disposed){view();return;}
      if(painting)return;
      painting=true;
      try {
        let target;
        do{
          target=shown;
          await Plotly.animate(plot,[spec.frames[target].name],{
            mode:"immediate", frame:{duration:0,redraw:true},transition:{duration:0}
          });
        }while(!disposed && target!==shown);
        if(!disposed){native=true;view();}
      }catch{fallback();}
      finally{painting=false;release();}
    }
    async function mount() {
      view();
      if(typeof Plotly==="undefined"){plot.hidden=true;mounting=false;return;}
      try{
        await Plotly.newPlot(plot,JSON.parse(JSON.stringify(spec.frames[index].data)),spec.layout,
          {displayModeBar:false,staticPlot:true,scrollZoom:false,responsive:false,displaylogo:false});
        if(disposed)return;
        await Plotly.addFrames(plot,spec.frames);
        if(disposed)return;
        ready=true;
        if(index===shown){native=true;view();}else await paint(shown);
      }catch{fallback();}
      finally{mounting=false;release();}
    }
    mount();
    return {paint,layout,tracer,dispose(){
      disposed=true;
      release();
      host.remove();
    }};
  }
  function stopMotion(){
    movement?.cancel();movement=null;
    if(chart)chart.tracer.hidden=true;
  }
  function beam(i,delay){
    stopMotion();
    if(!chart || reduce.matches || !chart.tracer.animate)return;
    const {tracer,layout}=chart;
    tracer.hidden=false;
    const keys=layout.edges[i].line.map(([x,y],k,a)=>({
      transform:"translate("+x+"px,"+y+"px)",opacity:Math.min(1,k/3,(a.length-1-k)/3)
    }));
    const group=Array.from(tracer.children,(dot,k)=>dot.animate(keys,{
      duration:delay*.77,delay:k*delay*.016,easing:"cubic-bezier(.37,.05,.26,1)",fill:"both"
    }));
    movement={cancel(){group.forEach(a=>a.cancel());}};
    group[0].onfinish=()=>ping(rows[i].receiver);    // деньги дошли до получателя
    group.at(-1).onfinish=()=>{tracer.hidden=true;};
  }
  function createNodes(){
    nodes=Trail.names(current).map(name=>{
      const role=current.roles[name], wallet=role==="кошелёк";
      const node=btn("node"+(wallet?" wallet":""),()=>inspect(name),
        Engraving.rim(role),icon(circleIcon(role)),span("nodeText",Trail.label(name),make("small","",role)));
      if(linkers[name])node.append(make("i","linkBadge",icon("link")));
      title(node,Trail.label(name)+" · "+role+(linkers[name]?" · Связной":"")+" · Подробнее");
      return {name,node};
    });
    $("nodes").replaceChildren(...nodes.map(n=>n.node));
  }
  function resize(force=false){
    if(screen!=="case" || !current || !playback)return;
    const {clientWidth:w,clientHeight:h}=$("stage");
    if(!w||!h)return;
    if(!force && chart?.layout.viewWidth===w && chart.layout.viewHeight===h)return;
    stopMotion();chart?.dispose();
    const min=Trail.plan(current,w,1).h;
    $("stage").style.minHeight=Math.max(255,min)+"px";
    const layout=Trail.plan(current,w,h);
    for(const layer of [$("nodes"),$("routes")]){
      layer.style.width=layout.w+"px";layer.style.height=layout.h+"px";
    }
    $("nodes").classList.toggle("spread",layout.spread);
    chart=createChart(current,layout,playback.drawn);
    follow(playback.drawn);
    $("nodes").style.setProperty("--r",layout.r+"px");
    for(const {name,node} of nodes){
      const [x,y]=layout.nodes[name];
      node.dataset.side=x===176?"left":x===layout.w-176?"right":"above";
      node.style.left=x+"px"; node.style.top=y+"px";
    }
    updateTicks();
  }
  function follow(i){
    const world=$("world"),layout=chart?.layout;
    if(!layout || compare || !world.scrollTo)return;
    const [x,y]=layout.nodes[layout.spread && i<rows.length-1?rows[i].sender:rows[i].receiver];
    world.scrollTo({top:y-layout.viewHeight/2,left:x-layout.viewWidth/2,behavior:reduce.matches?"instant":"smooth"});
  }
  function updateTicks(){
    if(!ticks)return;
    const width=$("ticks").clientWidth;
    const stride=Math.ceil(Math.max(1,rows.length-1)/Math.max(1,Math.floor(width/51)));
    const showAllTicks=stride===1;
    ticks.forEach((b,i)=>{
      const last=rows.length-1;
      b.hidden=!showAllTicks && i!==last && (i%stride!==0 || last-i<stride*.7);
    });
  }
  // Цифры суммы прокручиваются, как на счётчике. Полоску цифр рисует CSS, поэтому
  // в тексте страницы всегда стоит настоящая сумма.
  function rollAmount(text,before){
    const probe=make("i");
    if(!before||before===text||reduce.matches||!probe.animate){put("amount",text);return;}
    const old=before.replace(/\D/g,""),total=text.replace(/\D/g,"").length;
    let k=0;
    put("amount",span("digits",...Array.from(text,ch=>{
      if(!/\d/.test(ch))return ch;
      const place=total-1-k,from=Number(old.at(-1-place)||0),strip=make("i"),wheel=span("wheel",ch,strip);
      const turn=strip.animate([{transform:"translateY("+-from*1.1+"em)"},
        {transform:"translateY("+-(Number(ch)+(k>2?20:10))*1.1+"em)"}],
        {duration:480+k*85,easing:"cubic-bezier(.16,.8,.24,1)",fill:"both"});
      turn.onfinish=()=>wheel.classList.add("still");
      k++;return wheel;
    })));
  }
  function ping(name){
    const node=nodes.find(n=>n.name===name)?.node;
    if(!node)return;
    const wave=make("i","ping");
    wave.onanimationend=e=>{if(e.pseudoElement==="::after")wave.remove();};
    node.append(wave);
  }
  function updatePlayer(state){
    if(state!==playback)return;
    const i=state.drawn,row=rows[i],last=rows.length-1,changed=i!==drawn;
    const again=!state.playing && i===last;
    if(changed){
      document.querySelector(".viewer").classList.toggle("hypothesis",row.wallet);
      put("kind",(row.wallet?"Вероятная связь":"Перевод")+" · "+row.id);
      put("journey",row.sender,icon("arrow"),Trail.label(row.receiver));
      put("moment",row.clock);watch.set(row.clock);
      $("moment").setAttribute("aria-label","Время операции "+row.clock);
      put("statement",row.text);
      rollAmount(row.amount,drawn===-1?null:rows[drawn]?.amount);
      put("counter","Шаг "+(i+1)+" из "+rows.length);
      $("time").value=i;
      const manual=$("manualStep");
      if(manual){manual.value=i+1;manual.parentElement.firstElementChild.textContent="Ручной режим · Шаг "+(i+1);manual.setAttribute("aria-valuetext","Шаг "+(i+1));}
      $("time").style.setProperty("--pct",i*100/Math.max(1,last)+"%");
      $("time").setAttribute("aria-valuetext",$("counter").textContent+" · "+row.time);
      const seen=new Set(rows.slice(0,i).flatMap(r=>[r.sender,r.receiver]));
      for(const {name,node} of nodes)
        node.dataset.state=name===row.receiver?"to":name===row.sender?"from":seen.has(name)?"past":"future";
      sequences.forEach((b,k)=>{
        b.classList.toggle("done",k<i);
        if(i===k)b.setAttribute("aria-current","step");else b.removeAttribute("aria-current");
        ticks[k].classList.toggle("active",k===i);
        ticks[k].classList.toggle("done",k<i);
        columns[k].dataset.state=i===k?"current":k<i?"past":"future";
        if(i===k)columns[k].setAttribute("aria-current","step");else columns[k].removeAttribute("aria-current");
      });
      if(compare==="ribbon")drawRibbon(i);
      if(chart && drawn!==-1)follow(i);
      showStep(i);
    }
    put("play",icon(state.playing?"pause":again?"again":"play"),state.playing?"Пауза":again?"Повтор":i?"Дальше":"Пуск");
    $("play").disabled=$("time").disabled=$("speed").disabled=!last;
    if(!last)put("play","Один шаг");
    $("prev").disabled=i===0;$("next").disabled=i===last;
    if((changed && drawn!==-1) || (state.playing && !wasPlaying))beam(i,state.delay);
    else if(wasPlaying && !state.playing)stopMotion();
    drawn=i;wasPlaying=state.playing;
  }
  function meta(c) {
    return ["Дело "+c.id,c.date,c.duration].map(t=>span("",t));
  }
  // Признаки, которых нет в примерах из задания: их придумала команда.
  const OWN={"Круг":"Деньги вернулись к отправителю через чужие счета. Обычная оплата так не возвращается.",
    "Два города":"Один счёт за минуты сработал в двух далёких городах. Человек так быстро не доедет."};
  function ownTag(kind){const tag=span("ownTag","Наш признак");tag.title=OWN[kind];return tag;}
  // __STORY__
  const ownOf=tx=>tx.cases.map(id=>jumpTo(id)?.title).find(kind=>OWN[kind]);
  function markButtons(){
    const saved=current && marked(current);
    put("review",icon(saved?"check":"flag"),saved?reviews[current.id].status:"Принять решение");
    pressed($("review"),saved);
    $("review").classList.toggle("stamped",saved);
    put("sealReview","Отмечено");$("sealReview").hidden=!saved;
    $("bars").hidden=saved;
    $("review").title="Статус и заметки по делу";
    put("marked",icon("flag"),"Отмечено · "+marks.size);
    $("marked").hidden=!demo.review||!marks.size&&!markOnly;      // пока отметок нет, кнопка не нужна
    pressed($("marked"),markOnly);
  }
  function openCase(item,step=0,prepareOnly=false){
    if($("detail").open)$("detail").close();
    playback?.pause();
    stopMotion();chart?.dispose();chart=null;
    if(!prepareOnly)tour.leave();
    current=item;rows=preview(current);
    step=Math.max(0,Math.min(rows.length-1,step));
    drawn=-1;wasPlaying=false;
    $("stage").style.minHeight="";
    changeLens("route");
    if(!prepareOnly)changeScreen("case",step);
    caseActions();
    put("headline",item.title);
    put("focusTitle",item.id+" · "+item.title);
    put("risk",...riskTag(item).childNodes);
    put("context",...meta(item));
    const own=OWN[item.title];
    $("ownMark").hidden=$("ownNote").hidden=!own;
    if(own){put("ownMark",ownTag(item.title));put("ownNote",make("b","","Наш признак. "),own);}
    $("choose").setAttribute("aria-label",item.title+" · Выбрать другое дело");
    $("review").hidden=!demo.review;
    markButtons();
    printStory(item);printWhy(item);
    $("wallet").hidden=!cases.some(c=>c.id===item.id && c.wallets);
    pressed($("wallet"),!!item.wallets);
    $("walletKey").hidden=!item.wallets;
    $("stage").classList.toggle("wallets",!!item.wallets);
    $("linker").hidden=!linkers[item.focus];
    if(linkers[item.focus]){
      put("linker",make("i","",icon("link")),span("","Связной · "+item.focus,
        make("small","","Дел со счётом — "+linkers[item.focus].length)),icon("right"));
      $("linker").onclick=()=>inspect(item.focus);
    }
    printFace(item);
    createNodes();
    sequences=rows.map((r,i)=>{
      const ends=span("ends",r.sender,icon("arrow"),Trail.label(r.receiver));
      const b=btn("step",()=>{
        playback.seek(i);
        const stage=$("stage");
        if(stage.getBoundingClientRect && stage.getBoundingClientRect().top<0)
          document.querySelector(".viewer").scrollIntoView({block:"center",behavior:reduce.matches?"instant":"smooth"});
      },span("stepNum",String(i+1).padStart(2,"0")),
        span("stepBody",span("stepLine",make("time","",r.clock),r.amount),ends));
      b.style.setProperty("--active",activeColor(r.wallet));
      title(b,"Шаг "+(i+1)+" · "+r.time+" · "+r.sender+" → "+r.receiver+" · "+r.amount+" · "+r.text);
      return b;
    });
    put("sequence",...sequences);$("sequence").scrollTop=0;
    ticks=rows.map((r,i)=>{
      const b=btn("",()=>playback.seek(i),r.clock);
      b.style.left=100*i/Math.max(1,rows.length-1)+"%";
      title(b,"Шаг "+(i+1)+" · "+r.time);
      return b;
    });
    put("ticks",...ticks);
    $("time").max=rows.length-1;
    // При повороте экрана незавершённый кадр переносим на новую раскладку.
    const player=new Playback(rows.length,async i=>{
      let target;
      do{
        if(player!==playback)return;
        target=chart;
        await target?.paint(i);
      }while(chart && target!==chart);
    },updatePlayer,()=>notify("Выберите шаг на шкале."));
    playback=player;
    playback.drawn=playback.position=step;
    playback.speed(Number($("speed").value));
    updatePlayer(playback);
    if(!prepareOnly){
      resize(true);
      if(step>0)beam(step,playback.delay);else autoplay();
    }
  }
  // Остальные экраны используют те же записи. В HTML нет детекции и расчёта риска.
  function changeScreen(next,selectedStep=playback?.drawn){
    if(next!=="case")tour.leave();
    if(next==="quality" && !quality)return;
    if(next!=="risks"&&document.fullscreenElement?.classList.contains("timeLab")){
      document.exitFullscreen().catch(()=>{});
    }
    machine?.pause();
    if($("detail").open)$("detail").close();
    if(next!=="case"){
      playback?.pause();
      if(document.body.classList.contains("focus"))focusMode(false);
    }
    screen=next;
    for(const button of $("nav").children){
      const match=button.dataset.screen===next;
      $(button.dataset.screen).hidden=!match;
      if(match)button.setAttribute("aria-current","page");else button.removeAttribute("aria-current");
    }
    $("empty").hidden=next!=="case" || !!current;
    if(!current)$("case").hidden=true;
    $("shortcuts").hidden=next!=="case" || !current;
    if(next==="risks" || next==="data"){
      page=0;
      $(next==="risks"?"riskTable":"dataTable").append(ledger);
      renderLedger();
    }
    if(next==="risks"){
      renderRisks();
      if(panel==="machine"||panel==="compare")presentation?.switchTo(panel);
    }
    if(next==="quality")presentation?.switchTo("quality");
    if(next==="data")presentation?.switchTo("overview");
    commit({txId:rows[selectedStep]?.id});
    if(next==="case" && playback && drawn>=0){requestAnimationFrame(()=>resize());autoplay();}
    document.querySelector("main").scrollTop=0;
    window.scrollTo(0,0);
    if(boot.key&&!syncing)$(next).scrollIntoView({block:"start"});
  }
  let anchorY=0;
  document.addEventListener("click",e=>{
    if(!$("detail").open)anchorY=e.clientY||e.target.getBoundingClientRect?.().top||0;
  },true);
  function modal(heading,...children){
    presentation?.suspend();
    playback?.pause();machine?.pause();stopMotion();
    put("detailTitle",heading);put("detailBody",...children);
    const dialog=$("detail");
    if(!dialog.open)dialog.showModal();
    dialog.scrollTop=0;
    if(boot.key && dialog.getBoundingClientRect){
      const h=dialog.getBoundingClientRect().height;
      // Окно сайта выше экрана, поэтому середину берём у той части, которую человек видит сейчас.
      let y=anchorY-h*.42;
      try{
        const frame=window.frameElement?.getBoundingClientRect(),room=parent.innerHeight-(parent.innerWidth<=800?90:0);
        if(frame&&room>0)y=(room-h)/2-frame.top;
      }catch{}
      dialog.style.top=Math.max(8,Math.min(y,window.innerHeight-h-8))+"px";
      dialog.scrollIntoView({block:"nearest"});
    }
    $("close").focus({preventScroll:true});
  }
  function choice(c,detail,step=0){
    const b=btn("caseRow",()=>openCase(c,step),span("roundel",icon(Trail.shape(c))),
      span("",c.title,make("small","",detail)),icon("right"));
    if(current?.id===c.id && screen==="case")b.setAttribute("aria-current","true");
    return b;
  }
  function note(heading,detail){
    return div("note",make("strong","",heading),make("p","",detail));
  }
  function inspect(id){
    const a=accounts[id];
    if(!Object.hasOwn(accounts,id)){
      const index=rows.findIndex(r=>r.receiver===id && r.wallet);
      if(index<0)return;
      const r=rows[index];
      modal(Trail.label(id),note("Вероятная связь",r.sender+" → "+Trail.label(id)+" · "+r.amount+
        ". Совпадение не устанавливает владельца кошелька."),
        choice(current,r.id+" · "+r.time,index));
      return;
    }
    const inside=screen==="case" && current?.roles[id];
    const meta=div("detailMeta",level(a),span("",inside||a.role));
    if(a.group)meta.append(span("","Группа "+a.group));
    const blocks=[meta,make("p","",a.reasons.join(" · "))];
    if(a.gap)blocks.splice(1,0,note("Не все данные",a.gap));
    if(inside && current.reasons[id])blocks.push(note(current.id+" · "+inside,current.reasons[id]));
    accountTools(id,blocks);
    if(current)blocks.push(btn("btn",()=>{
      $("detail").close();
      if(screen!=="case")changeScreen("case");
      changeLens("links",id);
    },"Связи счёта",icon("graph")));
    const related=bankCases.filter(c=>c.roles[id]);
    if(related.length){
      blocks.push(make("h3","",linkers[id]?"Связной · роли в делах":"Роль в деле"));
      for(const c of related){
        const i=preview(c).findIndex(r=>[r.sender,r.receiver].includes(id));
        blocks.push(choice(c,c.date+" · "+c.roles[id],Math.max(0,i)));
      }
    }
    blocks.push(make("h3","","Операции счёта"));
    for(const t of operations.filter(t=>[t.sender,t.receiver].includes(id))){
      const sent=t.sender===id, c=jumpTo(t.cases[0]);
      const row=btn("caseRow",()=>{
        if(c)openCase(c,preview(c).findIndex(r=>r.id===t.id));else inspectTransfer(t);
      },span("roundel",icon(sent?"arrow":"receive")),
        span("",(sent?"На "+t.receiver:"От "+t.sender)+" · "+t.amount,
          make("small","",t.id+" · "+t.time)),icon("right"));
      blocks.push(row);
    }
    modal("Счёт "+id,...blocks);
  }
  function inspectTransfer(tx){
    const c=jumpTo(tx.cases[0]);
    const blocks=[div("detailMeta",level(tx),tx.time),
      note(tx.sender+" → "+tx.receiver+" · "+tx.amount,tx.reasons.join(" ")),
      ...(ownOf(tx)?[note("Наш признак · "+ownOf(tx),OWN[ownOf(tx)])]:[]),
      make("h3","","Участники")];
    for(const id of [tx.sender,tx.receiver])
      blocks.push(btn("caseRow",()=>inspect(id),span("roundel",icon("bank")),id,icon("right")));
    if(c)blocks.push(choice(c,"Открыть на этом переводе",preview(c).findIndex(r=>r.id===tx.id)));
    if(flags.board)blocks.push(pinButton("tx",tx.id));
    modal("Операция "+tx.id,...blocks);
  }
  // Цифры считаем один раз при появлении в поле зрения. В конце восстанавливаем
  // строку API без округлений, а доступное имя всегда содержит точную величину.
  const motions=new Map();
  const entrance=typeof IntersectionObserver==="undefined"?null:new IntersectionObserver(entries=>{
    let stagger=0;
    for(const entry of entries){
      const node=entry.target;
      if(!node.isConnected){entrance.unobserve(node);motions.delete(node);continue;}
      if(!entry.isIntersecting)continue;
      const start=motions.get(node);
      entrance.unobserve(node);motions.delete(node);
      if(!reduce.matches)start?.(Math.min(stagger++,6)*65);
    }
  },{threshold:.08});
  function reveal(node,draw){
    if(!entrance||reduce.matches)return;
    for(const item of motions.keys()){
      if(!item.isConnected && item.ownerDocument && item.dataset.tracked){
        entrance.unobserve(item);motions.delete(item);
      }
    }
    motions.set(node,draw);
    entrance.observe(node);
    queueMicrotask(()=>{if(node.isConnected)node.dataset.tracked="1";});
  }
  function countUp(node,ring=null){
    const original=node.textContent;
    const parts=original.match(/^(\d+(?:[ \u00a0\u202f]\d{3})*(?:,\d+)?)(.*)$/);
    if(!parts)return;
    const end=Number(parts[1].replace(/\s/g,"").replace(",","."));
    if(!Number.isFinite(end)||end<=0)return;
    const decimals=parts[1].split(",")[1]?.length||0;
    const fmt=new Intl.NumberFormat("ru-RU",{minimumFractionDigits:decimals,maximumFractionDigits:decimals});
    node.setAttribute("aria-label",original);
    reveal(node,()=>{
      let first=null;
      function frame(now){
        if(first===null)first=now;
        const t=reduce.matches||!node.isConnected?1:Math.min(1,(now-first)/880);
        const value=end*(1-(1-t)**3);
        node.textContent=t===1?original:fmt.format(value).replace(/[\u00a0\u202f]/g," ")+parts[2];
        if(ring)ring.style.setProperty("--rate",value+"%");
        if(t<1)requestAnimationFrame(frame);
      }
      requestAnimationFrame(frame);
    });
  }
  function stat(name,value,symbol,ratio){
    const output=make("strong","",value);
    countUp(output);
    const block=div("card stat",Engraving.radar(true),
      div("factLine",name,icon(symbol)),output);
    if(ratio!=null){
      const p=make("progress");p.max=1;p.value=ratio;p.setAttribute("aria-label",name);
      block.append(p);
    }
    return block;
  }
  function fact(header,body){return div("fact",make("strong","",header),make("p","",body));}
  function spark(c){
    const ink=svg("svg",{viewBox:"0 0 320 84",class:"spark","aria-hidden":"true"});
    const p=Trail.plan(c,860,450);
    const coords=Object.fromEntries(Object.entries(p.nodes).map(([id,[x,y]])=>[id,[12+x/p.w*296,8+y/p.h*74]]));
    const coordinates=Object.values(coords);
    // Поверх линий бежит огонёк: переводы загораются по порядку, как шли деньги.
    const steps=preview(c),runs=[];
    ink.style.setProperty("--steps",String(steps.length));
    steps.forEach((r,i)=>{
      const [x,y]=coords[r.sender],[u,v]=coords[r.receiver],m=(x+u)/2;
      const d="M"+x+" "+y+" C"+m+" "+y+" "+m+" "+v+" "+u+" "+v;
      ink.append(svg("path",{d,
        fill:"none",stroke:"currentColor",pathLength:1,"stroke-width":2.35,opacity:".7"}));
      const run=svg("path",{d,class:"run",fill:"none",pathLength:1});
      run.style.setProperty("--step",String(i));runs.push(run);
    });
    ink.append(...runs);
    coordinates.forEach(([cx,cy],i)=>{
      ink.append(svg("circle",{cx,cy,r:6,fill:i?"var(--panel)":"currentColor",stroke:"currentColor","stroke-width":2}));
    });
    return ink;
  }
  // Таблица стоит под делами. Кнопка ведёт прямо к ней: операции идут от самых рискованных.
  $("byRisk").onclick=()=>{
    unfold("riskTable");
    if(accountMode)$("transactions").onclick();
    $("riskTable").scrollIntoView({block:"start",behavior:reduce.matches?"instant":"smooth"});
  };
  function renderRisks(){
    markButtons();
    renderLab();
    renderKinds();
    renderCards();
  }
  function renderCards(){
    const query=$("caseQuery").value.trim().toLowerCase();
    const list=bankCases.filter(c=>(!kind||c.title===kind) && (!markOnly||marked(c)) && (!reviewFilter||reviews[c.id]?.status===reviewFilter)
      && [c.id,c.name,...Object.keys(c.roles),...c.rows.map(t=>t.id)].join(" ").toLowerCase().includes(query));
    put("caseCount","Дела · "+list.length+(reviewFilter?" · "+reviewFilter:""));
    // Суммы на первых карточках считаются от нуля.
    const items=list.map((c,i)=>{
      const meta=div("caseMeta",span("","Дело "+c.id),span("",c.date),span("",c.duration));
      const meter=span("meter",make("i",""));meter.style.setProperty("--rate",c.score+"%");
      const sum=span("caseValue",c.total);
      if(i<6)countUp(sum);
      const item=btn("card caseCard",()=>openCase(c),
        div("cardTop",badge(c),make("strong","",c.title),...(OWN[c.title]?[ownTag(c.title)]:[]),sum),
        make("p","cardWords",cardWords(c)),spark(c),
        div("cardRisk",riskTag(c),meter),meta,
        div("factLine",reviews[c.id]?.status||"Смотреть путь денег",icon("arrow")));
      item.style.setProperty("--i",String(i%6));
      return item;
    });
    const batch=6;
    let shown=Math.min(items.length,batch);
    const more=btn("btn",()=>{
      const first=shown;
      shown=Math.min(shown+batch,items.length);
      for(let i=first;i<shown;i++)items[i].hidden=false;
      updateMore();
      items[first]?.focus({preventScroll:true});
    });
    function updateMore(){
      more.hidden=shown===items.length;
      more.textContent="Показать ещё · "+(items.length-shown);
    }
    items.forEach((item,i)=>item.hidden=i>=shown);
    updateMore();put("moreCases",more);
    put("cards",...(items.length?items:[div("card empty","Дел по этим условиям нет. Попробуйте изменить фильтр.")]));
    const blocks=[];
    if(Object.keys(linkers).length){
      const linked=div("card panel",make("h2","","Связной"),
        make("p","muted","Счета, которые попали сразу в несколько дел. Их стоит проверить первыми."));
      for(const [id,ids] of Object.entries(linkers)){
        const open=btn("caseRow",()=>inspect(id),span("roundel",icon("link")),
          span("",id,make("small","",ids.join(" · "))),icon("right"));
        linked.append(open);
      }
      blocks.push(linked);
    }
    if(normal.length)blocks.push(div("card panel",make("h2","","Почему это не мошенничество"),
      ...normal.map(n=>fact(btn("textLink",()=>inspectTransfer(operations.find(t=>t.id===n.id)),n.title),n.explanation))));
    for(const block of blocks){
      const tail=Array.from(block.children).slice(4);
      if(tail.length){
        const more=make("details","expandList",make("summary","","Ещё · "+tail.length));
        more.append(...tail);block.append(more);
      }
    }
    put("extras",...blocks);
  }
  function renderLedger(){
    pressed($("accounts"),accountMode);pressed($("transactions"),!accountMode);
    const q=$("query").value.trim().toLocaleLowerCase("ru");
    const selected=$("filter").value;
    const groupSet=[...new Set(Object.values(accounts).map(a=>a.group).filter(Boolean))];
    const fields=accountMode?["Счёт","Роль",...(groupSet.length?["Группа"]:[]),"Риск","Причины"]:
      ["Операция","Дата и время","Отправитель","Получатель","Сумма","Риск","Причины"];
    const head=make("thead","",make("tr","",...fields.map(k=>make("th","",k))));
    const body=make("tbody");
    const records=[fields];
    let count=0;const per=10;body.style.setProperty("--from",String(page*per));
    function add(parts){
      count++;
      const row=make("tr","",...parts.map((part,i)=>{
        const cell=make("td","",part);cell.dataset.label=fields[i];return cell;
      }));
      row.dataset.kind=accountMode?"accounts":"operations";
      body.append(row);
    }
    const match=(entry,terms)=>(!selected||entry.level===selected) &&
      [...terms,entry.level,...entry.reasons].join(" ").toLocaleLowerCase("ru").includes(q);
    const link=id=>btn("textLink",()=>inspect(id),id);
    if(accountMode){
      for(const [id,a] of Object.entries(accounts).sort((a,b)=>b[1].score-a[1].score)){
        if(!match(a,[id,a.role,a.group,a.gap]))continue;
        const why=[a.gap,...a.reasons].filter(Boolean).join(" · ");   // сначала предупреждение о неточной оценке
        records.push([id,a.role,...(groupSet.length?[a.group||"Без группы"]:[]),a.score+" · "+a.level,why]);
        if(count<page*per||count>=(page+1)*per){count++;continue;}
        const group=span("pill",a.group||"Без группы");
        if(a.group)group.style.color="var(--"+["accent","sky","violet","gold"][groupSet.indexOf(a.group)%4]+")";
        add([link(id),a.role,...(groupSet.length?[group]:[]),level(a),why]);
      }
    }else{
      for(const t of screen==="risks"?byRisk:operations){
        if(!match(t,[t.id,t.time,t.sender,t.receiver,t.amount,...t.cases.map(id=>jumpTo(id)?.name)]))continue;
        records.push([t.id,t.time,t.sender,t.receiver,t.amount,t.score+" · "+t.level,t.reasons.join(" · ")]);
        if(count<page*per||count>=(page+1)*per){count++;continue;}
        add([btn("textLink",()=>inspectTransfer(t),t.id),t.time,link(t.sender),link(t.receiver),t.amount,level(t),t.reasons.join(" · ")||"—"]);
      }
    }
    const turn=offset=>{
      page+=offset;renderLedger();
      ledger.scrollIntoView({block:"start",behavior:reduce.matches?"instant":"smooth"});
    };
    const previous=btn("btn",()=>turn(-1),"Назад");
    const next=btn("btn",()=>turn(1),"Далее");
    previous.disabled=!page;next.disabled=count<=(page+1)*per;
    const download=btn("btn",()=>{
      const quote=v=>{
        const s=String(v);
        return '"'+(/^\s*[=+@-]/.test(s)?"'":"")+s.replaceAll('"','""')+'"';
      };
      const csv=records.map(row=>row.map(quote).join(";")).join("\r\n");
      saveFile(accountMode?"TRACE-accounts.csv":"TRACE-risks.csv","\uFEFF"+csv,"text/csv;charset=utf-8");
    },icon("download"),"Результаты CSV");
    download.disabled=!count;
    put("pager",download,previous,span("",count?1+page*per+"–"+Math.min(count,(page+1)*per)+" из "+count:"Нет строк"),next);
    put("ledger",body.children.length?make("table","",head,body):div("empty","Совпадений нет. Измените запрос или уровень риска."));
  }
  function renderQuality(){
    const q=quality;
    if(!q){document.querySelector('[data-screen="quality"]').hidden=true;return;}
    const spaced=n=>String(n).replace(/\B(?=(\d{3})+(?!\d))/g," ");
    const pct=n=>n==null?"—":(100*n).toLocaleString("ru-RU",{maximumFractionDigits:1})+"\u00a0%";
    const near=n=>Math.round(100*n);
    const noted=(block,text)=>{block.append(make("p","statNote",text));return block;};
    const metrics=div("stats qualityStats",noted(stat("Ложные тревоги",String(q.false_alarms),"flag"),"Обычные переводы, которые она отметила зря."),
      noted(stat("Точность",pct(q.precision),"chart",q.precision),q.precision==null?"Тревог не было.":"Из 100 тревог верных примерно "+near(q.precision)+"."),
      noted(stat("Полнота",pct(q.recall),"signal",q.recall),q.recall==null?"Подозрительных переводов в файле нет.":"Из 100 подозрительных находит примерно "+near(q.recall)+"."));
    // Каждая точка это один подозрительный перевод из проверки: горит, если программа его нашла.
    const dots=[];
    if(q.total>0&&q.total<=400)for(let i=0;i<q.total;i++){
      const dot=make("i",i<q.found?"hit":"");dot.style.setProperty("--i",String(i));dots.push(dot);
    }
    const score=make("strong","hitScore",q.found+" из "+q.total);
    countUp(score);
    const hero=div("card panel hitPanel",div("",score,
      make("p","muted","Столько подозрительных переводов программа нашла сама."+(dots.length?" Пустые точки она пропустила.":""))),
      ...(dots.length?[div("hits",...dots)]:[]));
    const details=div("card panel",make("h2","","Ошибки на проверке"));
    const table=make("table"),body=make("tbody");
    table.append(make("thead","",make("tr","",...["Тип","Операция","Данные и причины"].map(h=>make("th","",h)))),body);
    for(const [name,list] of [["Пропуск",q.missed],["Ложная тревога",q.false_alarm_items]]){
      for(const item of list)body.append(make("tr","",make("td","",name),make("td","",item.id),make("td","",item.explanation)));
    }
    details.append(body.children.length?table:div("note","В этом наборе ошибок нет."));
    const caveats=div("card panel",make("h2","","Ограничения"),
      ...q.limitations.map(item=>div("fact",make("p","",item))),
      note("Учебная выборка","Показатели относятся только к загруженной выборке с разметкой."));
    const mistakes=q.missed.length+q.false_alarm_items.length;
    const fold=make("details","fold",make("summary","","Где программа ошиблась · "+mistakes),div("qualityBody",details,caveats));
    fold.id="qualityFold";
    put("results",hero,metrics,...(q.fresh?[stricter(q,pct,spaced)]:[]),fold);
  }
  // Повторы из основной выписки все обычные. Без них переводов меньше, и найти схему труднее.
  function stricter(q,pct,spaced){
    const side=(name,r)=>div("strictSide",span("",name),make("strong","",r.found+" из "+r.total),
      make("p","muted",many(r.rows,"перевод","перевода","переводов").replace(String(r.rows),spaced(r.rows))+", ложных тревог "+r.false_alarms+", точность "+pct(r.precision)));
    return div("card panel stricter",div("",make("h2","","Проверка построже"),
      make("p","muted",spaced(q.repeated)+" из "+spaced(q.rows)+" переводов этого файла есть и в основной выписке. Мы убрали их и посчитали заново.")),
      side("Весь файл",q),side("Без повторов",q.fresh));
  }
  function focusMode(value){
    document.body.classList.toggle("focus",value);
    put("expand",icon(value?"shrink":"expand"));
    title($("expand"),value?"Свернуть граф (Esc)":"Развернуть граф (F)");
    window.scrollTo(0,0);resize(true);
  }
  function togglePlayback(){playback.playing?playback.pause():playback.play();}
  for(const button of document.querySelectorAll("[data-screen],[data-jump]"))
    button.onclick=()=>changeScreen(button.dataset.screen||button.dataset.jump);
  $("choose").onclick=()=>modal("Выберите дело",...bankCases.map(c=>choice(c,c.id+" · "+c.date+" · "+c.duration)));
  $("wallet").onclick=()=>{
    const other=cases.find(c=>c.id===current.id && !!c.wallets!==!!current.wallets);
    if(other)openCase(other,other.wallets?preview(other).findIndex(r=>r.wallet):Math.min(playback.drawn,preview(other).length-1));
  };
  $("theme").onclick=()=>{
    const light=root.dataset.theme==="night";
    root.dataset.theme=light?"day":"night";
    put("theme",icon(light?"moon":"sun"));
    title($("theme"),light?"Тёмная тема":"Светлая тема");
    document.querySelector('meta[name="theme-color"]').content=getComputedStyle(root).getPropertyValue("--bg").trim();
    if(screen==="case")resize(true);
    else{chart?.dispose();chart=null;}
  };
  $("review").onclick=()=>editReview(current);
  $("marked").onclick=()=>{reviewFilter="";markOnly=!markOnly;renderRisks();};
  $("close").onclick=()=>$("detail").close();
  $("detail").onclick=e=>{
    if(e.target!==$("detail"))return;
    const r=e.target.getBoundingClientRect();
    if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();
  };
  $("play").onclick=togglePlayback;
  $("whyTab").onclick=()=>sideTab("why");
  $("stepsTab").onclick=()=>sideTab("steps");
  $("prev").onclick=()=>playback.seek(playback.position-1);
  $("next").onclick=()=>playback.seek(playback.position+1);
  $("time").oninput=e=>playback.seek(Number(e.target.value));
  $("speed").onchange=e=>playback.speed(Number(e.target.value));
  $("expand").onclick=()=>focusMode(!document.body.classList.contains("focus"));
  document.addEventListener("visibilitychange",()=>{if(document.hidden){presentation?.suspend();machine?.pause();playback?.pause();stopMotion();}});
  document.addEventListener("keydown",e=>{
    if($("detail").open || e.metaKey || e.ctrlKey || e.altKey || e.target.isContentEditable)return;
    const select=e.target.tagName==="SELECT";
    if(["INPUT","TEXTAREA"].includes(e.target.tagName) && !e.target.readOnly && !["range","button"].includes(e.target.type))return;
    if(select && !(presentation?.active && /^(?:Escape|KeyP|Digit[1-9]|Numpad[1-9])$/.test(e.code)))return;
    if(presentation?.key(e)){e.preventDefault();return;}
    if(select)return;
    if(!presentation?.active&&flags.finder&&(e.key==="/"||e.code==="Slash")&&!e.repeat){
      e.preventDefault();lookup();return;
    }
    if(screen==="risks"&&panel==="machine"&&machine){
      if(e.target.type==="range")return;
      if(e.code==="Space"&&e.target.tagName!=="BUTTON"){
        if(!e.repeat)machine.playing?machine.pause():machine.play();
      }else if(e.code==="ArrowLeft")machine.seek(Math.ceil(machine.position)-1);
      else if(e.code==="ArrowRight")machine.seek(Math.floor(machine.position)+1);
      else if(e.code==="Home")machine.seek(0);
      else if(e.code==="End")machine.seek(machine.size);
      else return;
      e.preventDefault();return;
    }
    if(!playback || screen!=="case" || e.target.type==="range")return;
    if(e.code==="Space" && e.target.tagName!=="BUTTON"){if(!e.repeat)togglePlayback();}
    else if(e.code==="ArrowRight")playback.seek(playback.position+1);
    else if(e.code==="ArrowLeft")playback.seek(playback.position-1);
    else if(e.code==="Home")playback.seek(0);
    else if(e.code==="End")playback.seek(rows.length-1);
    else if(e.code==="Escape" && document.body.classList.contains("focus"))focusMode(false);
    else if(e.code==="KeyF" && !e.repeat)$("expand").click();
    else if(e.code==="KeyM" && !e.repeat)changeMode(!compare);
    else return;
    e.preventDefault();
  });
  $("caseQuery").oninput=renderCards;
  $("query").oninput=()=>{page=0;renderLedger();};
  $("filter").onchange=$("query").oninput;
  $("accounts").onclick=()=>{page=0;accountMode=true;renderLedger();};
  $("transactions").onclick=()=>{page=0;accountMode=false;renderLedger();};
  $("csv").onclick=()=>{
    const url=URL.createObjectURL(new Blob(["\uFEFF",demo.csv],{type:"text/csv;charset=utf-8"}));
    const a=make("a");a.href=url;a.download="transfers.csv";document.body.append(a);a.click();a.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1500);
  };
  for(const key of new Set([...operations,...Object.values(accounts)].map(t=>t.level))){
    const option=make("option","",key[0].toUpperCase()+key.slice(1));option.value=key;$("filter").append(option);
  }
  put("totals",stat("Операции",String(operations.length),"exchange"),stat("Счета",String(Object.keys(accounts).length),"bank"),
    stat("Сумма переводов",demo.total,"wallet"));
  const ledger=$("dataTable").children[0];
  put("filename",demo.name);
  $("marked").hidden=!flags.review;
  // __LINKS__
  // __TOOLS__
  // __TOUR__
  // __FINDER__
  // __PRESENTATION__
  presentation=createPresentation();
  renderQuality();
  if(current){
    const first=resume?Math.max(0,rows.findIndex(r=>r.id===boot.txId)):0;
    openCase(current,first,true);
  }
  changeScreen(boot.view||"risks");
  syncing=false;
  if(document.body.dataset.start==="show")presentation?.enter();
  if(typeof ResizeObserver!=="undefined"){
    const observer=new ResizeObserver(()=>{resize();updateTicks();links.resize();});
    observer.observe($("stage"));observer.observe($("ticks"));observer.observe($("linkStage"));
  }else window.addEventListener("resize",()=>{resize();updateTicks();links.resize();});
  let jumped=boot.jump?.click;
  return (view,jump)=>{
    // Дело, на которое нажали на первом экране.
    const wanted=jump&&jump.click!==jumped?jumpTo(jump.caseId):null;
    // Пока Streamlit не догнал наш клик, он присылает прошлый раздел. Возвращаться туда не нужно.
    if(waiting&&view===waiting.view)waiting=null;
    if(!wanted&&(view===screen||(waiting&&Date.now()<waiting.until)))return;
    syncing=true;
    if(wanted){jumped=jump.click;openCase(wanted,0,true);}
    changeScreen(view);
    // Меню на телефоне всегда внизу экрана: новый раздел открываем с начала, а не с середины.
    try{parent.document.querySelector("[data-testid=stMain]")?.scrollTo({top:0});}catch{}
    syncing=false;
  };
};
