  // Аналитические представления используют только результаты API.
  const board=annotations.board||{cards:[],lines:[]};
  const linked=Object.keys(linkers);
  function comparisonPair(){
    if(byRisk.length<2)return [];
    // В учебной выписке несколько максимумов. Для видео сохраняем знакомую пару.
    const preferred=txById.get("T000743");
    const top=preferred && preferred.score===byRisk[0].score && txById.has("T000277")?preferred:byRisk[0];
    const rest=byRisk.filter(t=>t!==top);
    const ordinary=rest.filter(t=>!t.cases.length && t.level!=="высокий");
    // Если все попали в дела, берём минимальную оценку, не называя платёж обычным.
    const pool=ordinary.length?ordinary:rest.filter(t=>t.score===rest.at(-1).score);
    const large=pool.reduce((a,b)=>b.value>a.value?b:a);
    return [large.id,top.id];
  }
  const pair=comparisonPair();
  let focusAccount=linked.includes("ACC0188")?"ACC0188":linked[0], dateIndex=0;
  const modes=[
    ["compare","Почему система так решила?",flags.compare&&operations.length>1,"signal"],
    ["machine","Машина времени",flags.time_machine&&focusAccount,"circle"],
    ["review","Центр решений",flags.review,"flag"],
    ["board","Доска расследования",flags.board,"graph"]
  ].filter(m=>m[2]);
  const SHORT={compare:"Сравнить два перевода и увидеть причины",machine:"Один счёт сразу в нескольких делах",
    review:"Дела, которые вы отметили",board:"Соединить дела и счета линиями"};
  const HINTS={
    compare:"Сравните два перевода: у каждого написаны причины, почему оценка такая.",
    machine:"Связной — это счёт, который попал сразу в несколько дел. Нажмите «Пуск» и увидите, кем он был в каждом.",
    review:"Здесь собраны дела, которые вы отметили: статус, заметка и журнал для скачивания.",
    board:"Ваша доска с карточками: добавьте дела и счета, подвиньте и соедините линиями."};
  panel=modes[0]?.[0]||"";
  const option=(label,value)=>{const o=make("option","",label);o.value=value;return o;};
  function field(tag,label,value=""){
    const n=make(tag,"field");
    title(n,label);n.value=value;return n;
  }
  function launch(mode,id){
    if(id){focusAccount=id;dateIndex=0;}
    if(mode!=="review")reviewFilter="";
    panel=mode;
    if(screen!=="risks")changeScreen("risks");
    else {if($("detail").open)$("detail").close();renderLab();}
    unfold("bench");
    $("bench").scrollIntoView({block:"start",behavior:reduce.matches?"instant":"smooth"});
  }
  function renderLab(){
    machine?.dispose();machine=null;
    const tabs=modes.map(([id,label,_,symbol])=>{
      const b=btn("btn",()=>{
        panel=panel===id?"":id;
        if(reviewFilter){reviewFilter="";renderCards();}
        renderLab();
      },icon(symbol),span("toolText",label,make("small","",SHORT[id])));
      b.classList.toggle("tool",true);pressed(b,panel===id);return b;
    });
    put("bench",...tabs);
    const render={compare:comparison,machine:timeline,review:decisions,board:investigation}[panel];
    put("lab",...(render?[render()]:[]));
    $("benchHint").hidden=!panel;put("benchHint",HINTS[panel]||"");
  }
  function comparison(){
    const ids=make("datalist");ids.id="opIds";
    for(const t of operations)ids.append(option(t.amount+" · "+t.sender,t.id));
    const sides=pair.map((id,i)=>{
      const t=txById.get(id), c=jumpTo(t.cases[0]);
      const select=field("input","Номер операции "+(i+1),id);
      select.setAttribute("list","opIds");select.setAttribute("autocomplete","off");
      select.readOnly=!!presentation?.active;
      select.onfocus=()=>select.select();
      select.onchange=()=>{
        const v=select.value.trim();
        if(!txById.has(v)){select.value=id;notify("Операция не найдена в выписке.");return;}
        if(v===pair[1-i]){select.value=id;notify("Выберите две разные операции.");return;}
        pair[i]=v;renderLab();
      };
      const digits=span("",String(t.score));
      const score=div("grade",digits,make("small",""," / 100"));
      countUp(digits,score);
      const amount=make("strong","",t.amount);countUp(amount);
      score.style.setProperty("--rate",t.score+"%");
      const next=c?btn("btn primary",()=>openCase(c,c.rows.findIndex(r=>r.id===t.id)),c.id+" · Открыть дело",icon("arrow"))
        :btn("btn",()=>inspect(t.receiver),"Получатель",icon("receive"));
      const actions=div("bar",btn("btn",()=>inspectTransfer(t),"Детали"),next);
      if(flags.board)actions.append(pinButton("tx",t.id));
      const explanation=normal.find(n=>n.ids.includes(id));
      const reasons=div("why",...t.reasons.map(reason=>make("p","",reason)),...(ownOf(t)?[ownTag(ownOf(t))]:[]));
      if(explanation)reasons.prepend(btn("textLink",()=>modal(explanation.title,
        note(t.id,explanation.explanation),btn("btn",()=>inspectTransfer(t),"Открыть операцию")),explanation.title));
      const receipt=div("card verdict",Engraving.radar(true),
        div("factLine",select,level(t)),
        div("quote",div("",amount,make("p","",t.sender+" → "+t.receiver),
        make("small","",t.time)),score),
        reasons,actions);
      receipt.dataset.risk=t.level;return receipt;
    });
    return div("duel",ids,...sides);
  }
  function timeline(){
    const id=focusAccount;
    const cases=linkers[id].map(jumpTo).filter(Boolean).sort((a,b)=>a.start.localeCompare(b.start));
    const frames=TimeMachine.sequence(cases);
    const ends=cases.map(c=>frames.findLastIndex(f=>f.scene===c)+1);
    const select=field("select","Связной");
    for(const key of linked)select.append(option(key,key));
    select.value=id;select.onchange=()=>launch("machine",select.value);
    select.disabled=!!presentation?.active;
    const body=div("card timeLab");
    const heading=div("bar",span("tmCaption","Связной"),select,level(accounts[id]));
    const actions=div("bar",btn("btn",()=>inspect(id),"Счёт",icon("bank")));
    if(flags.board)actions.append(pinButton("account",id));
    if(body.requestFullscreen){
      const full=btn("iconBtn",async()=>{
        try{
          if(document.fullscreenElement)await document.exitFullscreen();
          else await body.requestFullscreen();
        }catch{notify("Разверните окно браузера для показа.");}
      },icon("expand"));
      title(full,"Развернуть или свернуть граф");
      actions.append(full);
    }
    const timelineMap=div("tmMap",Engraving.radar(true));
    const canvas=svg("svg",{class:"tmCanvas",role:"group","aria-label":"Дела со счётом "+id});
    timelineMap.append(canvas);
    const receipt=div("tmReceipt"),card=div("tmReadout");
    const number=span("ticker");
    const counter=div("tmCounter");
    const open=btn("btn",()=>{},icon("arrow"));
    receipt.append(counter,card,open);
    const tabs=cases.map((c,i)=>{
      const b=btn("tmDate",()=>clock.seek(ends[i]),
        span("tmLabel",c.date+"  ·  "+c.id),make("strong","",c.roles[id]),span("tmKind",c.title));
      b.style.setProperty("--chapter",String(i));
      title(b,"Показать связи на "+c.date+" · "+c.roles[id]);
      return b;
    });
    const play=btn("btn primary",()=>clock.playing?clock.pause():clock.play());
    const slider=field("input","Ход переводов");
    slider.type="range";slider.min=0;slider.max=frames.length;slider.step=.01;
    slider.oninput=()=>clock.seek(Number(slider.value));
    slider.onkeydown=e=>{
      if(["ArrowRight","ArrowLeft"].includes(e.key)){
        e.preventDefault();
        clock.seek(e.key==="ArrowRight"?Math.floor(clock.position)+1:Math.ceil(clock.position)-1);
      }
    };
    const restart=btn("iconBtn",()=>clock.seek(0),icon("again"));title(restart,"К началу");
    const speed=field("select","Скорость машины времени");
    for(const rate of [.5,1,1.5,2])speed.append(option(String(rate).replace(".",",")+"×",rate));
    speed.value="1";speed.onchange=()=>{clock.rate=Number(speed.value);};
    const rail=div("tmRail",slider);
    for(const last of ends.slice(0,-1)){
      const divider=span("tmDivision");divider.style.left=(100*last/frames.length)+"%";rail.append(divider);
    }
    const clock=new TimeMachine.Clock(frames.length,paint);
    machine=clock;
    if(presentation?.active){clock.rate=1.5;speed.value="1.5";}
    const nodes=[],edges=[],trail=[];
    let lastStep=-1,previousPlay=null,lastPosition=-1,layoutMode,hubRole;
    const text=(value,x,y,cls)=>{
      const label=svg("text",{x,y,class:cls,"text-anchor":"middle"});
      label.textContent=value;return label;
    };
    function draw(narrow){
      if(layoutMode===narrow)return;
      layoutMode=narrow;
      nodes.length=edges.length=trail.length=0;
      const {width,height,points}=TimeMachine.layout(id,cases,narrow);
      const [cx,cy]=points.get(id);
      canvas.setAttribute("viewBox","0 0 "+width+" "+height);
      canvas.replaceChildren();
      const backdrop=svg("g",{class:"tmGuides","aria-hidden":"true"});
      for(const r of [.42,.7,.94])backdrop.append(svg("ellipse",{cx,cy,rx:r*(cx-12),ry:r*(cy-14)}));
      backdrop.append(svg("path",{d:"M0 "+cy+"H"+width+" M"+cx+" 0V"+height}));
      canvas.append(backdrop);
      const seen=new Map([[id,-1]]);
      const key=r=>JSON.stringify([r.sender,r.receiver]);
      const groups=new Map();
      for(const f of frames){
        if(!groups.has(key(f.row)))groups.set(key(f.row),[]);
        groups.get(key(f.row)).push(f);
      }
      for(const [i,frame] of frames.entries()){
        const {row}=frame;
        for(const name of [row.sender,row.receiver])if(!seen.has(name))seen.set(name,i);
        const same=groups.get(key(row));
        const bend=same.length>1?(same.indexOf(frame)-(same.length-1)/2)*Math.min(35,150/same.length):
          groups.has(JSON.stringify([row.receiver,row.sender]))?30:0;
        const path=TimeMachine.path(points,id,row,bend);
        const g=svg("g",{class:"tmEdge","data-case":frame.scene.id});
        const line=svg("path",{d:path.d,pathLength:1,class:"tmLink"});
        const ink=svg("path",{d:path.d,pathLength:1,class:"tmInk"});
        const arrow=svg("path",{d:"M0 0 -12 -5 -9 0 -12 5Z",transform:path.end,class:"tmArrow"});
        const hint=svg("title");hint.textContent=row.sender+" → "+row.receiver+" · "+row.amount;
        g.append(hint,line,ink,arrow);canvas.append(g);
        edges.push({g,path,ink});
      }
      for(const [name,[x,y]] of points){
        const hub=name===id;
        const g=svg("g",{class:hub?"tmPoint tmHub":"tmPoint",transform:"translate("+x+" "+y+")",
          role:"button","aria-label":"Открыть счёт "+name,"data-account":name});
        g.onclick=()=>{clock.pause();inspect(name);};
        g.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();g.onclick();}};
        const hint=svg("title");hint.textContent=name;g.append(hint);
        const label=text(name.length>11?name.slice(0,5)+"…"+name.slice(-4):name,0,hub?6:5,"tmName");
        if(hub){
          hubRole=text("",0,32,"tmRole");
          g.append(svg("circle",{r:80,class:"tmDial"}),svg("circle",{r:73,class:"tmDisc"}),
            svg("circle",{r:67,class:"tmInner"}),text("СВЯЗНОЙ",0,-23,"tmStamp"),label,hubRole);
        }else{
          g.append(svg("rect",{x:-56,y:-19,width:112,height:38,rx:19}),label);
        }
        nodes.push({g,name,first:seen.get(name)});canvas.append(g);
      }
      for(let i=8;i>=0;i--){
        const dot=svg("circle",{r:i===0?6:1+4*(1-i/9),class:"tmPulse",opacity:1-i/9});
        canvas.append(dot);trail.push({dot,i});
      }
      lastStep=-1;paint(clock);
    }
    function paint(state){
      const p=state.position, k=Math.max(0,Math.ceil(p)-1);
      const {chapter,scene}=frames[k];
      // На старте показываем перевод самого счёта, а не первый перевод дела: он бывает чужим.
      const own=scene.rows.findIndex(r=>r.sender===id||r.receiver===id);
      const step=p===0&&own>=0?own:frames[k].step,row=scene.rows[step];
      const mine=row.sender===id||row.receiver===id;
      const fraction=p-k,changed=k!==lastStep || (p===0)!==(lastPosition===0);
      const done=p>=frames.length;
      slider.value=p;
      slider.style.setProperty("--progress",p*100/frames.length+"%");
      if(changed || previousPlay!==state.playing || (lastPosition===frames.length)!==done){
        play.replaceChildren(icon(state.playing?"pause":done?"again":"play"),
          state.playing?"Пауза":done?"Сначала":p>0?"Дальше":"Пуск");
      }
      previousPlay=state.playing;
      if(changed){
        dateIndex=chapter;
        const role=scene.roles[id];
        const status=scene.date+" · "+row.clock+" · "+row.amount;
        slider.setAttribute("aria-valuetext",status);
        number.textContent=String(p===0?0:k+1).padStart(2,"0")+" / "+frames.length;
        counter.replaceChildren(span("",scene.id+"  /  "+scene.title),span("",scene.date));
        card.replaceChildren(make("strong","tmRoleTitle",role),make("p","tmReason",scene.reasons[id]||scene.name),
          div("tmTransfer",span("tmLabel",(mine?"":"Другой перевод этого дела  ·  ")+row.id+"  ·  "+row.clock),make("strong","",row.amount),
            div("tmEnds",row.sender,icon("arrow"),row.receiver)));
        open.replaceChildren(scene.id+" · В дело",icon("arrow"));
        open.onclick=()=>openCase(scene,step);
        hubRole.textContent=role;
        tabs.forEach((tab,i)=>{
          tab.dataset.state=i===chapter?"active":i<chapter?"past":"future";pressed(tab,i===chapter);
        });
        for(const node of nodes){
          const shown=node.first<0 || (p>0&&node.first<=k);
          node.g.setAttribute("visibility",shown?"visible":"hidden");
          node.g.setAttribute("tabindex",shown?"0":"-1");
          node.g.setAttribute("data-state",p&&[row.sender,row.receiver].includes(node.name)?"active":"past");
        }
        edges.forEach(({g,ink},i)=>{
          g.setAttribute("visibility",p&&i<=k?"visible":"hidden");
          g.setAttribute("data-state",i===k?"active":"past");
          if(i!==k)ink.setAttribute("stroke-dasharray","0 1");
        });
      }
      const t=Math.min(1,Math.max(0,(fraction-.045)/.82));
      const travel=t*t*(3-2*t);
      edges[k].ink.setAttribute("stroke-dasharray",(reduce.matches?1:travel)+" 1");
      for(const {dot,i} of trail){
        const offset=travel-i*.022;
        const visible=!reduce.matches&&offset>0&&offset<1&&fraction<.93;
        dot.setAttribute("visibility",visible?"visible":"hidden");
        if(visible)dot.setAttribute("transform","translate("+edges[k].path.at(offset)+")");
      }
      lastStep=k;lastPosition=p;
    }
    body.append(div("factLine tmHeading",heading,actions),
      div("tmScene",timelineMap,receipt),div("tmStrip",...tabs),
      div("tmTransport",play,restart,rail,number,speed));
    const breakpoint=matchMedia("(max-width: 680px)");
    if(dateIndex>0)clock.position=ends[Math.min(dateIndex,cases.length-1)];
    draw(breakpoint.matches);
    const resize=()=>draw(breakpoint.matches);
    breakpoint.addEventListener?.("change",resize);
    clock.dispose=()=>{clock.pause();breakpoint.removeEventListener?.("change",resize);};
    return body;
  }
  function isRibbon(scene=current){
    const chain=scene.rows;
    return flags.journey && !scene.wallets && chain.length>1 &&
      chain.every((r,i)=>!i||chain[i-1].receiver===r.sender) && chain.at(-1).receiver!==chain[0].sender;
  }
  // Геометрия зависит только от маршрута. При смене шага сохраняем
  // масштаб, положение полотна и клавиатурный фокус на выбранной сумме.
  let ribbon;
  function buildRibbon(){
    const band=svg("svg",{viewBox:"0 0 1000 200",preserveAspectRatio:"none","aria-hidden":"true"});
    const max=Math.max(1,...current.values), n=rows.length, width=1000/(n-1);
    const h=i=>90*current.values[i]/max;
    const area=div("ribbonArea",band),strip=div("ribbonSheet",area);
    // Крайние подписи должны полностью умещаться на полотне.
    const longest=Math.max(...rows.map(r=>r.amount.length));
    const pitch=Math.max(158,Math.ceil(longest*13+28));
    strip.style.setProperty("--pitch",pitch+"px");
    strip.style.minWidth=n*pitch+"px";
    const sections=[];
    for(let i=0;i<n-1;i++){
      const x=i*width,u=x+width,m=(x+u)/2;
      const path="M"+x+" "+(100-h(i))+" C"+m+" "+(100-h(i))+" "+m+" "+(100-h(i+1))+" "+u+" "+(100-h(i+1))+
        " V"+(100+h(i+1))+" C"+m+" "+(100+h(i+1))+" "+m+" "+(100+h(i))+" "+x+" "+(100+h(i))+"Z";
      const section=svg("g",{class:"weave"});
      section.append(svg("path",{d:path,fill:"currentColor",opacity:.42}));
      for(let j=-8;j<=8;j++){
        const a=100+j*h(i)/8,b=100+j*h(i+1)/8;
        const d="M"+x+" "+a+" C"+m+" "+a+" "+m+" "+b+" "+u+" "+b;
        section.append(svg("path",{d,stroke:"currentColor",fill:"none","stroke-width":j%8 ? .9 : 2}));
        if(j%4===0)section.append(svg("path",{class:"thread",d,pathLength:1,fill:"none","stroke-width":2.5}));
      }
      sections.push(section);band.append(section);
    }
    const stops=rows.map((r,i)=>{
      const b=btn("cross",()=>playback.seek(i),span("",r.clock),make("strong","",r.amount),make("small","",r.sender+" → "+r.receiver));
      title(b,"Шаг "+(i+1)+" · "+r.time+" · "+r.sender+" → "+r.receiver+" · "+r.amount);
      b.style.left=100*i/(n-1)+"%";
      area.append(b);return b;
    });
    put("stream",strip);
    return {scene:current,strip,sections,stops};
  }
  function drawRibbon(active){
    if(!ribbon || ribbon.scene!==current)ribbon=buildRibbon();
    const {strip,sections,stops}=ribbon;
    sections.forEach((section,i)=>section.setAttribute("data-state",
      i===active-1?"active":i<active?"past":"future"));
    stops.forEach((b,i)=>{
      b.dataset.state=i===active?"active":i<active?"past":"future";pressed(b,i===active);
      if(i===active)b.setAttribute("aria-current","step");else b.removeAttribute("aria-current");
    });
    const target=$("stream");
    if(target.scrollTo && strip.scrollWidth>target.clientWidth){
      const left=stops[active].offsetLeft+(stops[active].offsetParent?.offsetLeft||0)-target.clientWidth/2;
      target.scrollTo({left,behavior:reduce.matches?"instant":"smooth"});
    }
  }
  function caseActions(){
    $("pinCase").hidden=!flags.board;
    $("pinCase").onclick=()=>pin("case",current.id);
    $("machineCase").hidden=!flags.time_machine||!linkers[current.focus];
    $("machineCase").onclick=()=>launch("machine",current.focus);
    const act=(label,note,symbol,fn)=>{
      const b=btn("btn",fn,icon(symbol),span("toolText",label,make("small","",note)));
      b.classList.toggle("tool",true);return b;
    };
    const actions=[act("Причины оценки","Почему риск такой","signal",()=>{const r=rows[playback.drawn];r.wallet?inspect(r.receiver):inspectTransfer(txById.get(r.id));})];
    if(boot.key&&!current.wallets)actions.push(act("А что если?","Изменить сумму и время","again",()=>{
      const r=rows[playback.drawn];
      commit({view:"case",tryTx:r.id});
      // Ползунки нарисованы под делом, в самой странице Streamlit.
      try{parent.document.querySelector(".st-key-tryBox")?.scrollIntoView({block:"start",behavior:reduce.matches?"instant":"smooth"});}catch{}
    }));
    if(tour.available)actions.push(act("Расследование за минуту","Подсказки по шагам","play",()=>tour.start()));
    const more=[];
    if(flags.board)more.push(btn("btn",()=>launch("board"),"Доска расследования",icon("graph")));
    if(flags.time_machine&&focusAccount)more.push(btn("btn",()=>launch("machine"),"Роли · "+focusAccount));
    if(flags.journey&&isRibbon())more.push(btn("btn",()=>changeMode("ribbon"),"Путь денег",icon("arrow")));
    const manual=field("input","Шаг");manual.type="range";manual.min=1;manual.max=rows.length;manual.value=1;
    manual.oninput=()=>playback.seek(+manual.value-1);
    const fallback=make("details","manual",make("summary","","Ручной режим"),manual);
    fallback.open=!!flags.manual_default;
    manual.id="manualStep";more.push(fallback);
    actions.push(make("details","more",make("summary","","Ещё"),div("bar",...more)));
    put("caseActions",...actions);
  }
  const statuses=["На рассмотрении","Требует уточнения","Проверено","Передано на проверку"];
  function saveFile(name,value,type="application/json"){
    const url=URL.createObjectURL(new Blob([value],{type}));
    const link=make("a");link.href=url;link.download=name;document.body.append(link);link.click();link.remove();
    setTimeout(()=>URL.revokeObjectURL(url),1500);
  }
  function editReview(c){
    const select=field("select","Статус дела");
    for(const status of statuses)select.append(option(status,status));
    select.value=reviews[c.id]?.status||statuses[0];
    const text=field("textarea","Заметка аналитика",reviews[c.id]?.note||"");
    text.placeholder="Что нужно проверить?";text.maxLength=1500;
    const done=()=>{
      $("detail").close();markButtons();if(screen==="risks")renderRisks();
      commit();notify("Изменения сохранены в этой сессии.");
    };
    const save=btn("btn primary",()=>{
      reviews[c.id]={status:select.value,note:text.value.trim()};
      marks.add(c.id);done();
    },"Сохранить");
    const actions=div("bar",save);
    if(marked(c))actions.append(btn("btn",()=>{
      delete reviews[c.id];marks.delete(c.id);done();
    },"Снять отметку и удалить заметку"));
    modal("Решение · "+c.id,note(c.title,c.name),div("formBox",select,text,actions));
  }
  function decisions(){
    const root=div("card panel");
    const options=div("counts");
    for(const status of statuses){
      const count=Object.values(reviews).filter(item=>item.status===status).length;
      const b=btn("event",()=>{reviewFilter=reviewFilter===status?"":status;renderRisks();},
        make("strong","",String(count)),span("",status));
      pressed(b,reviewFilter===status);options.append(b);
    }
    const exportBtn=btn("btn",()=>{
      const escape=v=>'"'+(/^[\s]*[+=@-]/.test(v)?"'":"")+v.replaceAll('"','""')+'"';
      const records=Object.entries(reviews).map(([id,r])=>[id,r.status,r.note].map(escape).join(";"));
      saveFile("TRACE-decisions.csv","\uFEFFДело;Статус;Заметка\r\n"+records.join("\r\n"),"text/csv;charset=utf-8");
    },icon("download"),"Журнал CSV");
    exportBtn.disabled=!marks.size;
    const select=field("select","Выбрать дело");
    bankCases.forEach(c=>select.append(option(c.id+" · "+c.title,c.id)));
    const edit=btn("btn",()=>editReview(jumpTo(select.value)),"Изменить статус");
    edit.disabled=!bankCases.length;
    const list=div("journal");
    for(const c of bankCases.filter(c=>marked(c)&&(!reviewFilter||reviews[c.id].status===reviewFilter))){
      const item=reviews[c.id];
      list.append(btn("caseRow",()=>editReview(c),span("roundel",icon("flag")),span("",c.id+" · "+item.status,
        make("small","",item.note||c.title)),icon("right")));
    }
    root.append(options,div("bar",select,edit,exportBtn),list,make("p","muted","Статусы и заметки хранятся до обновления вкладки. Скачайте журнал перед выходом."));
    return root;
  }
  function accountTools(id,blocks){
    const actions=div("bar");
    if(flags.time_machine&&linkers[id])actions.append(btn("btn",()=>launch("machine",id),"Машина времени"));
    if(flags.fingerprint)actions.append(btn("btn",()=>fingerprint(id),"Отпечаток счёта"));
    if(flags.board)actions.append(pinButton("account",id));
    blocks.push(actions);
  }
  function fingerprint(id){
    const a=accounts[id], tx=operations.filter(t=>t.sender===id||t.receiver===id);
    const peers=new Set(tx.map(t=>t.sender===id?t.receiver:t.sender));
    const hours=Array.from({length:24},(_,i)=>tx.filter(t=>t.hour===i));
    const svgBox=svg("svg",{viewBox:"0 0 300 300",class:"fingerprint",role:"img","aria-label":"По часам, от полуночи по часовой стрелке"});
    const high=Math.max(...hours.map(v=>v.length),1);
    for(const r of [56,84,112,136])svgBox.append(svg("circle",{cx:150,cy:150,r,fill:"none",stroke:"var(--border)","stroke-dasharray":"2 4"}));
    const lines=div("hourRows");
    hours.forEach((items,i)=>{
      const n=items.filter(t=>t.receiver===id).length, k=items.length-n;
      const group=svg("g",{transform:"rotate("+i*15+" 150 150)"});
      for(const [x,count,color] of [[146,n,"past"],[154,k,"accent"]]){
        group.append(svg("path",{d:"M"+x+" 94v-"+(4+68*count/high),stroke:"var(--"+color+")","stroke-width":5,
          "stroke-linecap":"round",opacity:count?1:.12}));
      }
      if(i%3===0){
        const label=svg("text",{x:150,y:13,"text-anchor":"middle",transform:"rotate("+(-i*15)+" 150 10)"});
        label.textContent=String(i).padStart(2,"0");group.append(label);
      }
      svgBox.append(group);
      if(items.length)lines.append(btn("caseRow",()=>modal(id+" · "+i+":00",
        btn("btn",()=>fingerprint(id),"К отпечатку"),...items.map(t=>btn("caseRow",()=>inspectTransfer(t),t.id+" · "+t.amount))),
        String(i).padStart(2,"0")+":00",span("","Входящих "+n+" · исходящих "+k),icon("right")));
    });
    const center=svg("text",{x:150,y:155,"text-anchor":"middle"});center.textContent=id;svgBox.append(center);
    modal("Отпечаток счёта",svgBox,div("bar",level(a),"Контрагентов · "+peers.size),
      div("totalsPair",fact("Пришло · "+a.nIn,a.incoming),fact("Ушло · "+a.nOut,a.outgoing)),
      note("Активность по часам","Бирюзовый показывает входящие операции, янтарный — исходящие. Выберите час для детализации."),lines,
      btn("btn",()=>inspect(id),"Вернуться к счёту"));
  }
  // На доске только вручную добавленные материалы. Связи — гипотезы аналитика.
  function pinButton(type,id){
    return btn("btn boardPin",()=>pin(type,id),icon("graph"),"На доску");
  }
  function pin(type,id){
    const key=type+"-"+id;
    if(board.cards.some(c=>c.key===key)){launch("board");return;}
    const i=board.cards.length;
    board.cards.push({key,type,id,x:22+i%3*291,y:24+Math.floor(i/3)*202,note:""});
    commit();notify("Добавлено на доску · "+id);
    if(panel==="board"&&screen==="risks")renderLab();
  }
  function investigation(){
    const root=div("card panel"), map=div("boardMap"), boardArea=div("boardScroll",map);
    const net=svg("svg",{class:"wires","aria-hidden":"true"});
    map.append(net);
    const bind=field("select","Начало связи"),end=field("select","Конец связи");
    const legend=div("bar");
    const lookup=key=>board.cards.find(c=>c.key===key);
    function redraw(){
      const h=Math.max(380,...board.cards.map(c=>c.y+210));
      map.style.height=h+"px";net.replaceChildren();
      for(const line of board.lines){
        const a=lookup(line.from),b=lookup(line.to);
        if(!a||!b)continue;
        net.append(svg("path",{d:"M"+(a.x+125)+" "+(a.y+12)+" L"+(b.x+125)+" "+(b.y+12),
          stroke:"var(--accent)","stroke-width":2,"stroke-dasharray":"6 4"}));
      }
    }
    function update(){commit();renderLab();}
    for(const c of board.cards){
      for(const select of [bind,end])select.append(option(c.id,c.key));
      const item=c.type==="tx"?txById.get(c.id):c.type==="case"?jumpTo(c.id):accounts[c.id];
      const label={tx:"Операция",case:"Дело",account:"Счёт"}[c.type];
      const handle=btn("handle",()=>{},icon("graph"),label+"  /  "+c.id);
      title(handle,"Перетащите карточку или используйте клавиши со стрелками");
      const jump=()=>c.type==="tx"?inspectTransfer(item):c.type==="case"?openCase(item):inspect(c.id);
      const note=field("textarea","Заметка · "+c.id,c.note);note.maxLength=500;note.placeholder="Ваша заметка…";
      note.oninput=()=>{c.note=note.value;};note.onchange=commit;
      const drop=btn("iconBtn",()=>{
        board.cards=board.cards.filter(x=>x!==c);
        board.lines=board.lines.filter(l=>l.from!==c.key&&l.to!==c.key);update();
      },icon("close"));title(drop,"Убрать карточку и её связи");
      const card=div("pin",div("factLine",handle,drop),btn("textLink",jump,item.amount||item.title||item.role,icon("arrow")),note);
      function place(x,y){
        c.x=Math.max(4,Math.min(636,x));c.y=Math.max(5,y);
        card.style.left=c.x+"px";card.style.top=c.y+"px";redraw();
      }
      let origin;
      handle.onpointerdown=e=>{
        map.append(card);handle.setPointerCapture(e.pointerId);origin=[e.clientX-c.x,e.clientY-c.y];
      };
      handle.onpointermove=e=>{if(origin)place(e.clientX-origin[0],e.clientY-origin[1]);};
      handle.onpointerup=handle.onpointercancel=()=>{origin=null;commit();};
      handle.onkeydown=e=>{
        const dir={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
        if(dir){e.preventDefault();place(c.x+dir[0]*12,c.y+dir[1]*12);commit();}
      };
      map.append(card);place(c.x,c.y);
    }
    if(board.cards.length>1)end.value=board.cards[1].key;
    const connect=btn("btn",()=>{
      const from=bind.value,to=end.value;
      if(from===to||board.lines.some(l=>[l.from,l.to].includes(from)&&[l.from,l.to].includes(to))){
        notify("Выберите две разные карточки без связи.");return;
      }
      board.lines.push({from,to});update();
    },"Связать");
    connect.disabled=board.cards.length<2;
    const download=btn("btn",()=>saveFile("TRACE-board.json",JSON.stringify({type:"Гипотезы аналитика",...board},null,2)),icon("download"),"Выгрузить JSON");
    download.disabled=!board.cards.length;
    for(const line of board.lines){
      legend.append(btn("btn",()=>{board.lines=board.lines.filter(l=>l!==line);update();},
        lookup(line.from).id+" · "+lookup(line.to).id,icon("close")));
    }
    const pick=field("select","Добавить дело");
    bankCases.forEach(c=>pick.append(option(c.id+" · "+c.title,c.id)));
    const add=btn("btn",()=>pin("case",pick.value),"Добавить дело");add.disabled=!bankCases.length;
    root.append(div("bar",pick,add,download),make("p","muted",
      "Карточки можно перетаскивать. Пунктир обозначает вашу гипотезу. Чтобы убрать связь, нажмите на пару под доской."),
      board.cards.length?boardArea:note("Соберите материалы","Добавляйте дела, счета и операции кнопкой «На доску»."),
      div("bar",bind,end,connect),legend);
    redraw();return root;
  }
