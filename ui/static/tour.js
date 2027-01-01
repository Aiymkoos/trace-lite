  // «Расследование за минуту»: пять подсказок по одному делу. Подсказка ничего не считает,
  // только переключает экран и называет цифры дела.
  const tour=(()=>{
    const root=$("tour");
    // Знакомое дело D05, а в чужой выписке первая цепочка.
    const lesson=[jumpTo("D05"),...bankCases].find(c=>c?.title==="Цепочка"&&c.rows.length>2);
    let at=-1,moving=false;
    const minutes=()=>Math.ceil(Math.max(...lesson.rows.slice(1).map((r,i)=>(new Date(r.order)-new Date(lesson.rows[i].order))/6e4)));
    const steps=[
      {on:"risk",go(){openCase(lesson,0);},head:"Что случилось",
        text:()=>lesson.rows[0].amount+" ушли со счёта "+lesson.rows[0].sender+". Риск "+lesson.score+" из 100, поэтому это дело наверху списка."},
      {on:"face",go(){changeLens("route");changeMode(false,false);playback.seek(0);playback.play();},head:"Куда ушли деньги",
        text:()=>"Смотрите на карту: деньги бегут от счёта к счёту. Весь путь занял "+lesson.duration+"."},
      {on:"history",go(){sideTab("why");},head:"Почему это странно",
        text:()=>"Каждый счёт держал деньги не дольше "+minutes()+" минут и почти всё отправил дальше. Так работают счета-посредники."},
      {on:"links",go(){playback.pause();changeLens("links",lesson.rows[0].receiver);},head:"Кто ещё рядом",
        text:()=>"Это соседи счёта "+lesson.rows[0].receiver+". Красные тоже с высоким риском. Нажмите на любой, и он станет центром."},
      {on:"review",go(){changeLens("route");},head:"Решает человек",
        text:()=>"Программа никого не обвиняет. Кнопка «Принять решение» отправит дело в «Центр решений»."}
    ];
    const mark=on=>{for(const s of steps)$(s.on).classList.toggle("guided",s.on===on);};
    function show(i){
      at=i;moving=true;
      const s=steps[i],last=i===steps.length-1;
      s.go();moving=false;mark(s.on);
      const next=btn("btn primary",()=>last?end():show(i+1),last?"Готово":"Дальше",...(last?[]:[icon("arrow")]));
      root.hidden=false;
      put("tour",span("tourStep",(i+1)+" / "+steps.length),div("tourText",make("strong","",s.head),make("p","",s.text())),
        div("bar",...(last?[]:[btn("btn ghost",end,"Пропустить")]),next));
      next.focus({preventScroll:true});
      document.querySelector("#case .titleRow")?.scrollIntoView?.({block:"start",behavior:reduce.matches?"instant":"smooth"});
    }
    function end(){at=-1;root.hidden=true;mark(null);}
    const starts=["tourData","tourRisks"].map(id=>$(id));
    for(const b of starts){b.hidden=!lesson||!!presentation?.active;b.onclick=()=>show(0);}
    return {available:!!lesson,active:()=>at>=0,start:()=>show(0),end,
      // Человек сам ушёл в другое дело или раздел: подсказки больше не к месту.
      leave(){if(!moving&&at>=0)end();}};
  })();
