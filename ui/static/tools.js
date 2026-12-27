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
    $("bench").scrollIntoView({block:"start",behavior:reduce.matches?"instant":"smooth"});
  }
  function renderLab(){
    machine?.pause();machine=null;
    const tabs=modes.map(([id,label,_,symbol])=>{
      const b=btn("btn",()=>{
        panel=panel===id?"":id;
        if(reviewFilter){reviewFilter="";renderCards();}
        renderLab();
      },icon(symbol),label);
      pressed(b,panel===id);return b;
    });
    put("bench",...tabs);
    const render={compare:comparison,machine:timeline,review:decisions,board:investigation}[panel];
    put("lab",...(render?[render()]:[]));
  }
  function comparison(){
    const ids=make("datalist");ids.id="opIds";
    for(const t of operations)ids.append(option(t.amount+" · "+t.sender,t.id));
    const sides=pair.map((id,i)=>{
      const t=txById.get(id), c=jumpTo(t.cases[0]);
      const select=field("input","Номер операции "+(i+1),id);
      select.setAttribute("list","opIds");select.setAttribute("autocomplete","off");
      select.onfocus=()=>select.select();
      select.onchange=()=>{
        const v=select.value.trim();
        if(!txById.has(v)){select.value=id;notify("Операция не найдена в выписке.");return;}
        if(v===pair[1-i]){select.value=id;notify("Выберите две разные операции.");return;}
        pair[i]=v;renderLab();
      };
      const score=div("grade",span("",t.score),make("small",""," / 100"));
      score.style.setProperty("--rate",t.score+"%");
      const next=c?btn("btn primary",()=>openCase(c,c.rows.findIndex(r=>r.id===t.id)),c.id+" · Открыть дело",icon("arrow"))
        :btn("btn",()=>inspect(t.receiver),"Получатель",icon("receive"));
      const actions=div("bar",btn("btn",()=>inspectTransfer(t),"Детали"),next);
      if(flags.board)actions.append(pinButton("tx",t.id));
      const explanation=normal.find(n=>n.ids.includes(id));
      const reasons=div("why",...t.reasons.map(reason=>make("p","",reason)));
      if(explanation)reasons.prepend(btn("textLink",()=>modal(explanation.title,
        note(t.id,explanation.explanation),btn("btn",()=>inspectTransfer(t),"Открыть операцию")),explanation.title));
      const receipt=div("card verdict",Engraving.rose(i?16:12,true),
        div("factLine",select,level(t)),
        div("quote",div("",make("strong","",t.amount),make("p","",t.sender+" → "+t.receiver),
        make("small","",t.time)),score),
        reasons,actions);
      receipt.dataset.risk=t.level;return receipt;
    });
    return div("duel",ids,...sides);
  }
  function timeline(){
    const id=focusAccount, account=accounts[id];
    const points=linkers[id].map(jumpTo).filter(Boolean).sort((a,b)=>a.start.localeCompare(b.start));
    const select=field("select","Связной");
    for(const key of linked)select.append(option(key,key));
    select.value=id;select.onchange=()=>launch("machine",select.value);
    const body=div("card timeline");
    const stepper=btn("btn primary",()=>machine.playing?machine.pause():machine.play());
    const slider=field("input","Дата участия");slider.type="range";slider.min=0;slider.max=points.length-1;
    slider.oninput=()=>machine.seek(+slider.value);
    const titleRow=div("bar",select,level(account),btn("btn",()=>inspect(id),"Счёт",icon("bank")));
    if(flags.board)titleRow.append(pinButton("account",id));
    const line=div("track"), story=div("episode"), number=span("ticker");
    const tabs=points.map((c,i)=>{
      const node=btn("event",()=>machine.seek(i),make("small","",c.date+"   /   "+c.id),
        make("strong","",c.roles[id]),span("",c.title));
      line.append(node);return node;
    });
    function update(state){
      dateIndex=state.drawn;
      const c=points[dateIndex], hits=c.rows.filter(r=>r.sender===id||r.receiver===id);
      slider.value=dateIndex;slider.setAttribute("aria-valuetext",c.date+" · "+c.roles[id]);
      number.textContent=(dateIndex+1)+" / "+points.length;
      stepper.replaceChildren(icon(state.playing?"pause":"play"),state.playing?"Пауза":dateIndex===points.length-1?"Сначала":"Пуск");
      tabs.forEach((tab,i)=>{tab.dataset.state=i===dateIndex?"active":i<dateIndex?"past":"future";pressed(tab,i===dateIndex);});
      if(line.scrollWidth>line.clientWidth)line.scrollTo({left:tabs[dateIndex].offsetLeft,behavior:reduce.matches?"instant":"smooth"});
      const events=div("flows");
      for(const r of hits){
        const event=btn("transfer",()=>openCase(c,c.rows.indexOf(r)),
          make("time","",r.clock),span("",r.sender),icon("arrow"),span("",r.receiver),make("strong","",r.amount));
        events.append(event);
      }
      story.replaceChildren(div("rolePrint",Engraving.rose(18,true),make("small","",id+"  /  "+c.date),
        make("strong","",c.roles[id]),make("p","",c.reasons[id]||c.name)),
        events,btn("btn",()=>openCase(c,c.rows.indexOf(hits[0])),c.id+" · В дело",icon("arrow")));
      if(!reduce.matches && story.animate)story.animate([{opacity:.4,transform:"translateY(6px)"},{opacity:1,transform:"none"}],{duration:340});
    }
    machine=new Playback(points.length,()=>Promise.resolve(),update,()=>notify("Выберите дату вручную."));
    machine.delay=3250;
    machine.position=machine.drawn=Math.min(dateIndex,points.length-1);
    body.append(div("factLine",titleRow,span("ticker","Связной   /   Смена ролей")),line,story,
      div("bar transportTime",stepper,slider,number));
    update(machine);return body;
  }
  function isRibbon(){
    return flags.journey && !current.wallets && rows.length>1 &&
      rows.every((r,i)=>!i||rows[i-1].receiver===r.sender) && rows.at(-1).receiver!==rows[0].sender;
  }
  function drawRibbon(active){
    // Масштаб одинаков по всей длине. Без предположений о причине изменения суммы.
    const band=svg("svg",{viewBox:"0 0 1000 200",preserveAspectRatio:"none","aria-hidden":"true"});
    const max=Math.max(...current.values), n=rows.length, width=1000/(n-1);
    const h=i=>90*rows[i].value/max;
    const area=div("ribbonArea",band),strip=div("ribbonSheet",area);
    strip.style.minWidth=n*125+"px";
    for(let i=0;i<n-1;i++){
      const x=i*width,u=x+width,m=(x+u)/2;
      const path="M"+x+" "+(100-h(i))+" C"+m+" "+(100-h(i))+" "+m+" "+(100-h(i+1))+" "+u+" "+(100-h(i+1))+
        " V"+(100+h(i+1))+" C"+m+" "+(100+h(i+1))+" "+m+" "+(100+h(i))+" "+x+" "+(100+h(i))+"Z";
      band.append(svg("path",{d:path,fill:i<active?"var(--past)":"var(--ghost)",opacity:i<active ? .5:.15}));
      for(let j=-8;j<=8;j++){
        const a=100+j*h(i)/8,b=100+j*h(i+1)/8;
        band.append(svg("path",{d:"M"+x+" "+a+" C"+m+" "+a+" "+m+" "+b+" "+u+" "+b,
          stroke:i<active?"var(--past)":"var(--ghost)",fill:"none","stroke-width":j%8 ? .9 : 2,opacity:i<active ? .84:.5}));
      }
    }
    rows.forEach((r,i)=>{
      const b=btn("cross",()=>playback.seek(i),span("",r.clock),make("strong","",r.amount),make("small","",r.sender+" → "+r.receiver));
      b.style.left=100*i/(n-1)+"%";b.dataset.state=i===active?"active":i<active?"past":"future";pressed(b,i===active);
      area.append(b);
    });
    put("stream",strip);
    const target=$("stream");
    if(target.scrollTo)target.scrollTo({left:(strip.scrollWidth-target.clientWidth)*active/(n-1),behavior:reduce.matches?"instant":"smooth"});
  }
  function caseActions(){
    $("pinCase").hidden=!flags.board;
    $("pinCase").onclick=()=>pin("case",current.id);
    $("machineCase").hidden=!flags.time_machine||!linkers[current.focus];
    $("machineCase").onclick=()=>launch("machine",current.focus);
    const actions=[btn("btn",()=>{const r=rows[playback.drawn];r.wallet?inspect(r.receiver):inspectTransfer(txById.get(r.id));},"Причины оценки")];
    if(flags.board)actions.push(btn("btn",()=>launch("board"),"Доска расследования",icon("graph")));
    if(flags.time_machine&&focusAccount)actions.push(btn("btn",()=>launch("machine"),"Роли · "+focusAccount));
    if(flags.journey&&isRibbon())actions.push(btn("btn",()=>changeMode("ribbon"),"Путь денег",icon("arrow")));
    const manual=field("input","Шаг");manual.type="range";manual.min=1;manual.max=rows.length;manual.value=1;
    manual.oninput=()=>playback.seek(+manual.value-1);
    const fallback=make("details","manual",make("summary","","Ручной режим"),manual);
    fallback.open=!!flags.manual_default;
    manual.id="manualStep";actions.push(fallback);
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
    return btn("btn",()=>pin(type,id),icon("graph"),"На доску");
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
