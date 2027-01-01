  // Показ доступен только в автономном файле. Используются обычные экранные
  // компоненты и их часы, поэтому остановка на любой сцене не ограничена по времени.
  function createPresentation(){
    if(boot.key || !flags.presentation)return null;
    const defaults=comparisonPair();
    const featured=jumpTo(txById.get(defaults[1])?.cases[0])||bankCases[0];
    const connector=linked.includes("ACC0188")?"ACC0188":linked[0];
    const scenes=[
      ["compare","Сравнение",flags.compare&&defaults.length===2],
      ["overview","Выписка",true],
      ["machine","Связной",flags.time_machine&&connector],
      ["route","Маршрут",featured],
      ["ribbon","Лента",featured&&isRibbon(featured)],
      ["quality","Качество",quality]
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
    put("cueKeys",make("kbd","","1–"+last)," Сцены ",make("kbd","","Пробел")," Пуск / пауза ",make("kbd","","Esc")," Выход");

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
        quality:"Отдельная выборка с разметкой"
      }[name];
      put("cueTitle",make("h1","",plain),span("cueMeta",context));
    }
    function highlight(i){
      selected=i;
      const name=scenes[i][0];
      document.body.dataset.cue=name;
      tabs.forEach((tab,j)=>pressed(tab,i===j));
      heading(name);
      $("cueSample").hidden=name!=="overview";
    }
    function switchTo(name){
      const i=scenes.findIndex(s=>s[0]===name);
      if(!previous||changing||i===-1)return;
      highlight(i);
    }
    function go(i){
      if(!previous||i<0||i>=last)return;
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
      for(const id of ["bench","dataTable","riskTable","caseActions"])unfold(id);      // на показе всё раскрыто
      $("cueNav").hidden=$("cueKeys").hidden=false;
      button.replaceChildren(icon("close"),span("","Выйти"));
      pressed(button,true);title(button,"Закрыть показ (Esc)");
      go(0);
    }
    function leave(){
      if(!previous)return;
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
    return {enter,key,switchTo,get active(){return !!previous;}};
  }
