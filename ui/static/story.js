  // Схемы простыми словами: что это значит и какой у неё значок. Здесь только слова,
  // суммы берём из переводов дела, оценки не считаем.
  const SCHEMES={
    "Цепочка":{icon:"chain",means:"Деньги быстро прогнали через чужие счета, чтобы запутать след."},
    "Сборщик":{icon:"gather",means:"Много счетов скинули деньги на один, и их сразу вывели."},
    "Круг":{icon:"loop",means:"Деньги обошли чужие счета и вернулись к отправителю."},
    "Ночная серия":{icon:"moon",means:"Ночью один счёт подряд отправил деньги разным людям."},
    "Под порог":{icon:"steps",means:"Несколько переводов подряд чуть ниже круглой суммы."},
    "Необычная сумма":{icon:"spike",means:"Перевод намного больше, чем обычно."},
    "Два города":{icon:"pins",means:"Один счёт за минуты сработал в двух далёких городах."}
  };
  Object.setPrototypeOf(SCHEMES,null);
  const schemeOf=c=>SCHEMES[c.title]||{icon:"chain",means:""};
  const badge=c=>span("kindIcon",icon(schemeOf(c).icon));
  const many=(n,one,few,rest)=>n+" "+(n%10===1&&n%100!==11?one:n%10>1&&n%10<5&&(n%100<12||n%100>14)?few:rest);
  const tenge=n=>String(Math.round(n)).replace(/\B(?=(\d{3})+$)/g," ")+" ₸";
  // Три шага истории: откуда, что произошло, чем кончилось. Если дело устроено иначе, шагов нет.
  function storySteps(c){
    const list=c.rows.filter(r=>txById.has(r.id)),first=list[0],last=list.at(-1);
    if(!first)return [];
    const sum=test=>tenge(list.filter(test).reduce((s,r)=>s+txById.get(r.id).value,0));
    const who=role=>Object.keys(c.roles).filter(id=>c.roles[id]===role);
    const time=/\d/.test(c.duration)?"за\u00a0"+c.duration.replaceAll(" ","\u00a0"):"";
    const people=new Set(list.map(r=>r.receiver)).size;
    if(c.title==="Цепочка"){
      const [from]=who("источник"),[to]=who("получатель"),between=who("посредник").length;
      if(!from||!to||!between)return [];
      return [["Ушло",sum(r=>r.sender===from),"со счёта "+from],["Прошло через",many(between,"чужой счёт","чужих счёта","чужих счетов"),time],
        ["Дошло",sum(r=>r.receiver===to),"на счёт "+to]];
    }
    if(c.title==="Сборщик"){
      const [hub]=who("сборщик"),from=who("источник").length;
      if(!hub||!from)return [];
      return [["Скинули деньги",many(from,"счёт","счета","счетов"),"всего "+sum(r=>r.receiver===hub)],["Собрал один счёт",hub,time],
        ["Сразу вывел",sum(r=>r.sender===hub),"на счёт "+last.receiver]];
    }
    if(c.title==="Круг"&&last.receiver===first.sender)
      return [["Ушло",first.amount,"со счёта "+first.sender],["Обошло",many(c.accounts-1,"чужой счёт","чужих счёта","чужих счетов"),time],
        ["Вернулось",last.amount,"на тот же "+first.sender]];
    if(c.title==="Ночная серия")
      return [["Ночью отправил",first.sender,"один счёт"],["Подряд",many(list.length,"перевод","перевода","переводов"),time],
        ["Всего ушло",c.total,many(people,"получателю","получателям","получателям")]];
    const limit=/чуть ниже ([\d\s]+₸)/.exec(c.name),usual=/(в [\d,]+ раза?) выше обычной (.+)$/.exec(c.name),
      cities=/: (.+ и .+) за (.+), перевод/.exec(c.name);
    if(limit)return [["Отправил",first.sender,"на счёт "+first.receiver],["Подряд",many(list.length,"перевод","перевода","переводов"),time],
      ["Каждый чуть ниже",limit[1],"всего "+c.total]];
    if(usual)return [["Отправил",first.sender,"на счёт "+first.receiver],["Одним переводом",c.total,""],["Больше обычного",usual[1],usual[2]]];
    if(cities)return [["Один счёт",first.sender,"отправитель"],["Два города",cities[1],"за "+cities[2]],["Перевод",c.total,"на счёт "+first.receiver]];
    return [];
  }
  // Одна фраза для карточки: у каждого дела свои числа, поэтому шесть цепочек не выглядят одинаково.
  function cardWords(c){
    const [a,b,z]=storySteps(c),time=b?.[2]?" "+b[2]:"";
    if(!a)return schemeOf(c).means;
    return {"Цепочка":()=>"Деньги прошли через "+b[1]+time+".","Сборщик":()=>a[1]+" скинули деньги на один, и их сразу вывели.",
      "Круг":()=>"Деньги обошли "+b[1]+" и вернулись к отправителю.","Ночная серия":()=>"Ночью один счёт отправил "+b[1]+time+".",
      "Под порог":()=>b[1]+" подряд, каждый чуть ниже "+z[1]+".","Необычная сумма":()=>"Сумма "+z[1]+" выше обычной "+z[2]+".",
      "Два города":()=>"Один счёт сработал в двух городах: "+b[1]+" "+b[2]+"."}[c.title]?.()||schemeOf(c).means;
  }
  function printStory(c){
    const steps=storySteps(c),text=schemeOf(c).means;
    $("story").hidden=!text&&!steps.length;
    const cells=[];
    steps.forEach(([label,value,note],i)=>{
      if(i)cells.push(span("storyWire",make("i","","₸")));
      const cell=div("storyStep",make("small","",label),make("strong","",value),make("span","",note));
      cell.style.setProperty("--i",String(i));cells.push(cell);
      if(/₸$/.test(value))countUp(cell.children[1]);
    });
    put("story",div("storyLead",badge(c),div("",make("small","","Что случилось"),make("p","",text))),div("storyLine",...cells));
  }
  // Кнопки-фильтры по схемам: значок, название, сколько дел.
  let kind="";
  function renderKinds(){
    const counts=new Map();
    for(const c of bankCases)counts.set(c.title,(counts.get(c.title)||0)+1);
    if(!counts.has(kind))kind="";
    $("kinds").hidden=counts.size<2;
    const chip=(name,count)=>{
      const b=btn("chip",()=>{kind=name;renderKinds();renderCards();},...(name?[icon(SCHEMES[name]?.icon||"chain")]:[]),
        span("",name||"Все"),make("b","",String(count)));
      if(name)b.title=SCHEMES[name]?.means||name;
      pressed(b,kind===name);return b;
    };
    put("kinds",chip("",bankCases.length),...[...counts].map(([name,count])=>chip(name,count)));
    put("kindHint",kind?make("b","",kind+": "):"",kind?SCHEMES[kind]?.means||"":"");
    $("kindHint").hidden=!kind;
  }
  // Дело открыли в первый раз: путь денег показываем сразу, без нажатия «Пуск».
  const watched=new Set();
  function autoplay(){
    if(!boot.key||reduce.matches||!current||screen!=="case"||watched.has(current.id)||tour.active())return;
    watched.add(current.id);
    const item=current;
    setTimeout(()=>{
      if(current===item&&screen==="case"&&playback&&!playback.playing&&playback.drawn===0&&rows.length>1&&!tour.active()&&!document.hidden)playback.play();
    },1300);
  }
  // Карточка дела наклоняется за мышью. На телефоне и при «меньше анимации» стоит ровно.
  $("cards").onpointermove=e=>{
    const card=e.pointerType==="mouse"&&!reduce.matches?e.target.closest(".caseCard"):null;
    if(!card)return;
    const r=card.getBoundingClientRect(),x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height,k=Math.min(1,320/r.width);
    card.style.setProperty("--ry",((x-.5)*16*k).toFixed(1)+"deg");card.style.setProperty("--rx",((.5-y)*12*k).toFixed(1)+"deg");
    card.style.setProperty("--mx",(x*100).toFixed(0)+"%");card.style.setProperty("--my",(y*100).toFixed(0)+"%");
  };
