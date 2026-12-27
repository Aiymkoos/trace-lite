  // Индекс существует только в памяти этой выписки. Запросы не отправляются на сервер.
  let directory;
  function normalize(value){
    return String(value??"").toLocaleLowerCase("ru").replace(/ё/g,"е")
      .replace(/(\d)[\s\u00a0\u202f]+(?=\d{3}(?:\s|₸|$))/g,"$1")
      .replace(/\s+/g," ").trim();
  }
  function indexEntries(){
    const items=[];
    function push(kind,key,caption,detail,iconName,terms,action){
      items.push({kind,key:normalize(key),caption,detail,iconName,action,
        words:[key,detail,...terms].map(normalize).join(" | ")});
    }
    for(const c of bankCases)push("Дело",c.id,c.id+" · "+c.title,c.total+"  /  "+c.date,
      "graph",[c.name,...Object.keys(c.roles)],()=>openCase(c));
    for(const [id,a] of Object.entries(accounts)){
      const role=linkers[id]?"Связной · "+a.role:a.role;
      push("Счёт",id,id,role+" · "+a.score+" · "+a.level,"bank",
        [a.group,...a.reasons],()=>inspect(id));
    }
    for(const tx of byRisk){
      const scene=jumpTo(tx.cases[0]);
      const step=scene?.rows.findIndex(r=>r.id===tx.id);
      const linked=!!scene&&step>=0;
      const location=linked?scene.id+" · Шаг "+(step+1):"Детали операции";
      push("Перевод",tx.id,tx.id+" · "+tx.amount,
        tx.sender+" → "+tx.receiver+"   /   "+location,"exchange",
        [tx.amount,tx.time,tx.city,tx.channel,tx.level,...tx.reasons],
        ()=>linked?openCase(scene,step):inspectTransfer(tx));
    }
    for(const c of cases.filter(item=>item.wallets)){
      c.rows.forEach((r,i)=>{
        if(r.wallet)push("Вероятная связь",r.id,r.id+" · "+r.receiver,c.id+" / "+r.amount,
          "wallet",[r.sender,r.receiver,r.time],()=>openCase(c,i));
      });
    }
    return items;
  }
  function lookup(){
    if(!flags.finder||presentation?.active)return;
    if(!directory)directory=indexEntries();
    const input=field("input","Найти дело, операцию или счёт");
    input.type="search";input.placeholder="Номер, счёт, сумма или причина";
    input.setAttribute("autocomplete","off");input.setAttribute("aria-controls","foundItems");
    const list=div("foundItems"),note=make("small","lookupHint");
    list.id="foundItems";note.setAttribute("role","status");
    let entries=[],active=0;
    function focusResult(next){
      if(!entries.length)return;
      active=(next+entries.length)%entries.length;
      entries.forEach((b,i)=>b.dataset.active=String(i===active));
      input.setAttribute("aria-activedescendant",entries[active].id);
    }
    function update(){
      const q=normalize(input.value),tokens=q.split(" ");
      const exact=[],prefix=[],related=[];
      for(const item of directory){
        if(!q){if(item.kind==="Дело"||item.detail.startsWith("Связной"))related.push(item);continue;}
        if(q===item.key)exact.push(item);
        else if(item.key.startsWith(q))prefix.push(item);
        else if(tokens.every(part=>item.words.includes(part)))related.push(item);
      }
      const matches=[...exact,...prefix,...related];
      const max=8;
      note.textContent=!q?"Быстрый переход · ↑ ↓ для выбора, Enter для открытия":
        !matches.length?"Нет совпадений. Проверьте номер или измените запрос.":
        "Найдено · "+matches.length+(matches.length>max?"   /   Показаны первые "+max:"");
      entries=matches.slice(0,max).map((entry,i)=>{
        const row=btn("caseRow resultRow",entry.action,span("roundel",icon(entry.iconName)),
          span("",entry.caption,make("small","",entry.detail)),span("resultKind",entry.kind),icon("right"));
        row.id="match-"+i;return row;
      });
      list.replaceChildren(...entries);input.removeAttribute("aria-activedescendant");
      focusResult(0);
    }
    input.oninput=update;
    input.onkeydown=e=>{
      if(e.isComposing||!entries.length)return;
      if(e.key==="Enter"){e.preventDefault();entries[active].click();return;}
      if(e.key==="ArrowDown"||e.key==="ArrowUp"){
        e.preventDefault();focusResult(active+(e.key==="ArrowDown"?1:-1));
        entries[active].scrollIntoView({block:"nearest"});
      }
    };
    update();
    modal("Поиск по выписке",div("lookupBar",icon("search"),input),note,list);
    input.focus({preventScroll:true});
  }
  for(const id of ["findRisk","findData","findCase"]){
    const trigger=$(id);
    trigger.hidden=!flags.finder;
    trigger.onclick=lookup;
    title(trigger,"Поиск по выписке (/)");
  }
