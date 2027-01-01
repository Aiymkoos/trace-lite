  // Показ доступен только в автономном файле. Используются обычные экранные
  // компоненты и их часы, поэтому остановка на любой сцене не ограничена по времени.
  function createPresentation(){
    if(boot.key || !flags.presentation)return null;
    const defaults=comparisonPair();
    const featured=jumpTo(txById.get(defaults[1])?.cases[0])||bankCases[0];
    const connector=linked.includes("ACC0188")?"ACC0188":linked[0];
    const scenes=[
      // Последнее число: сколько секунд сцена стоит на автопоказе. Вместе около минуты.
      ["compare","Сравнение",flags.compare&&defaults.length===2,10],
      ["overview","Выписка",true,7],
      ["machine","Связной",flags.time_machine&&connector,14],
      ["route","Маршрут",featured,11],
      ["ribbon","Лента",featured&&isRibbon(featured),11],
      ["quality","Качество",quality,8]
    ].filter(item=>item[2]);
    const button=$("showButton");
    let previous=null,selected=-1,changing=false;
    const tabs=scenes.map(([name,label],i)=>{
      const b=btn("cueTab",()=>go(i),span("",String(i+1)),label);
      b.dataset.cue=name;title(b,label+" ("+(i+1)+")");
      return b;
    });
    put("cueNav",...tabs);
    button.hidden=false;
    button.onclick=()=>previous?leave():enter();
    const last=scenes.length;
    put("cueKeys",make("kbd","","1–"+last)," Сцены ",make("kbd","","A")," Автопоказ ",make("kbd","","Пробел")," Пуск / пауза ",make("kbd","","Esc")," Выход");

    // Автопоказ: сцены идут сами, но граф и машина времени всегда доигрывают до конца.
    const auto=$("autoCue"),rail=$("cueProgress"),meters=scenes.map(()=>make("i",""));
    rail.replaceChildren(...meters.map(m=>span("",m)));
    let phase="manual",elapsed=0,lastTime=null,frame=null,started=false;
    function drawProgress(){
      const part=phase==="done"?1:Math.min(1,elapsed/(scenes[selected][3]*1000));
      meters[selected].style.transform="scaleX("+part+")";
    }
    function setPhase(next){
      phase=next;
      const [symbol,word,hint]={manual:["play","Автопоказ","Показать все сцены подряд, около минуты"],running:["pause","Пауза","Остановить автопоказ"],
        paused:["play","Продолжить","Продолжить автопоказ"],done:["again","Ещё раз","Повторить автопоказ"]}[next];
      rail.hidden=phase==="manual"||!previous;
      auto.dataset.phase=phase;
      pressed(auto,phase==="running");
      auto.replaceChildren(icon(symbol),span("",word));
      title(auto,hint+" (A)");
    }
    function stopTicks(){
      if(frame!==null)cancelAnimationFrame(frame);
      frame=null;lastTime=null;
    }
    // Ведущий сам выбрал сцену или кнопку: дальше показ идёт вручную.
    function manual(){
      stopTicks();
      if(phase!=="manual")setPhase("manual");
    }
    function suspend(){
      if(phase!=="running")return;
      stopTicks();setPhase("paused");
      playback?.pause();machine?.pause();
    }
    function player(){
      const name=scenes[selected][0];
      return name==="machine"?machine:name==="route"||name==="ribbon"?playback:null;
    }
    function atEnd(p){return p===machine?p.position>=p.size:!p.busy&&p.drawn===p.size-1;}
    function advance(now){
      frame=null;
      if(!previous||phase!=="running"||!Number.isFinite(now))return;
      if(document.hidden||$("detail").open)return suspend();
      const p=player(),length=scenes[selected][3]*1000;
      if(lastTime!==null)elapsed+=Math.max(0,Math.min(now-lastTime,350));
      lastTime=now;
      if(p&&!started&&elapsed>=950){
        started=true;
        if(!atEnd(p))p.play();
      }
      if(p&&started){
        if(!p.playing&&!p.busy&&!atEnd(p))return suspend();
        if(p.playing||!atEnd(p))elapsed=Math.min(elapsed,length-1450);      // время прочитать последний перевод
      }
      if(elapsed>=length){
        if(selected+1===last){setPhase("done");drawProgress();return;}
        go(selected+1,true);
      }
      drawProgress();frame=requestAnimationFrame(advance);
    }
    function toggleAuto(){
      if(!previous)return;
      if(phase==="running")return suspend();
      if(phase==="paused"){
        const p=player();
        if(started&&p&&!atEnd(p))p.play();
      }else{
        $("speed").value="1";
        go(0,true);
      }
      setPhase("running");lastTime=null;
      frame=requestAnimationFrame(advance);
    }
    auto.onclick=toggleAuto;
    const takeOver=e=>{
      const control=phase!=="manual"&&e.target.closest?.("button, input, select, summary, [role=button]");
      if(control&&control!==auto&&control!==$("theme"))manual();
    };
    document.addEventListener("pointerdown",takeOver,true);
    document.addEventListener("input",takeOver,true);

    function heading(name){
      const plain={
        compare:"Почему система так решила?",
        overview:"От выписки к делам",
        machine:"Машина времени",
        quality:"Качество проверки"
      }[name];
      $("cueTitle").hidden=!plain;
      if(!plain)return;
      const context={
        compare:pair.join("   /   "),
        overview:demo.name,
        machine:focusAccount,
        quality:"Учебная выборка с разметкой"
      }[name];
      put("cueTitle",make("h1","",plain),span("cueMeta",context));
    }
    function highlight(i){
      selected=i;
      elapsed=0;started=false;lastTime=null;
      meters.forEach((m,k)=>m.style.transform="scaleX("+(k<i?1:0)+")");
      const name=scenes[i][0];
      document.body.dataset.cue=name;
      tabs.forEach((tab,j)=>pressed(tab,i===j));
      heading(name);
      $("cueSample").hidden=name!=="overview";
    }
    function switchTo(name){
      const i=scenes.findIndex(s=>s[0]===name);
      if(!previous||changing||i===-1)return;
      if(i!==selected)manual();
      highlight(i);
    }
    function go(i,automatic=false){
      if(!previous||i<0||i>=last)return;
      if(!automatic)manual();
      if($("detail").open)$("detail").close();
      if(document.body.classList.contains("focus"))focusMode(false);
      const name=scenes[i][0];
      changing=true;
      try{
        playback?.pause();machine?.pause();
        if(name==="compare")pair.splice(0,pair.length,...defaults);
        if(name==="machine"){focusAccount=connector;dateIndex=0;}
        highlight(i);
        if(name==="compare"||name==="machine"){
          panel=name;
          changeScreen("risks");
        }else if(name==="route"||name==="ribbon"){
          openCase(featured,0);
          if(name==="ribbon")changeMode("ribbon",false);
        }else if(name==="overview"){
          changeScreen("data");
          const summary=div("cueCases",div("",make("strong","",String(bankCases.length)),
            make("p","","Дел для разбора")));
          for(const c of bankCases.slice(0,3)){
            summary.append(btn("cueCase",()=>openCase(c),span("",c.id+"   ·   "+c.title),
              make("strong","",c.total),riskTag(c)));
          }
          put("cueSample",summary);
        }else changeScreen("quality");
        if(!reduce.matches)document.querySelector("main").animate?.(
          [{opacity:.7,transform:"translateY(5px)"},{opacity:1,transform:"none"}],
          {duration:250,easing:"ease-out"});
      }finally{changing=false;}
    }
    function enter(){
      if(previous)return;
      previous={screen,current,step:playback?.drawn||0,mode:compare,panel,
        focusAccount,dateIndex,moment:machine?.position,pair:pair.slice(),page,rate:$("speed").value};
      document.body.classList.toggle("showing",true);
      for(const id of ["bench","dataTable","riskTable","caseActions","qualityFold"])unfold(id);      // на показе всё раскрыто
      $("cueNav").hidden=$("cueKeys").hidden=auto.hidden=false;setPhase("manual");
      button.replaceChildren(icon("close"),span("","Выйти"));
      pressed(button,true);title(button,"Закрыть показ (Esc)");
      go(0);
    }
    function leave(){
      if(!previous)return;
      manual();auto.hidden=rail.hidden=true;
      const saved=previous;
      previous=null;selected=-1;
      playback?.pause();machine?.pause();
      document.body.classList.toggle("showing",false);
      if(document.body.classList.contains("focus"))focusMode(false);
      delete document.body.dataset.cue;
      for(const id of ["cueNav","cueTitle","cueKeys","cueSample"])$(id).hidden=true;
      button.textContent="Показ";pressed(button,false);title(button,"Режим показа (P)");
      panel=saved.panel;focusAccount=saved.focusAccount;dateIndex=saved.dateIndex;
      pair.splice(0,pair.length,...saved.pair);
      $("speed").value=saved.rate;
      if(saved.current){openCase(saved.current,saved.step,saved.screen!=="case");changeMode(saved.mode,false);}
      changeScreen(saved.screen);
      if(saved.screen==="risks"&&saved.panel==="machine"&&saved.moment!=null)machine?.seek(saved.moment);
      if(saved.page&&["risks","data"].includes(saved.screen)){page=saved.page;renderLedger();}
      button.focus({preventScroll:true});
    }
    function key(e){
      if(e.code==="KeyP"&&!e.repeat){button.click();return true;}
      if(!previous)return false;
      if(e.code==="Escape"){
        if(document.body.classList.contains("focus"))focusMode(false);else leave();
        return true;
      }
      if(e.code==="KeyA"){if(!e.repeat)toggleAuto();return true;}
      if(e.code==="Space"&&(phase==="running"||phase==="paused")){if(!e.repeat)toggleAuto();return true;}
      if(["ArrowLeft","ArrowRight","Home","End","KeyM","KeyF"].includes(e.code))manual();
      if(e.code==="PageDown"||e.code==="PageUp"){go(selected+(e.code==="PageDown"?1:-1));return true;}
      const n=/^(?:Digit|Numpad)([1-9])$/.exec(e.code);
      if(n&&!e.repeat&&+n[1]<=last){go(Number(n[1])-1);return true;}
      if(e.code==="Space"&&(screen==="case"||panel==="machine"&&screen==="risks")){
        if(!e.repeat){
          if(screen==="case")togglePlayback();else machine.playing?machine.pause():machine.play();
        }
        return true;
      }
      return false;
    }
    return {enter,key,switchTo,suspend,get active(){return !!previous;}};
  }
