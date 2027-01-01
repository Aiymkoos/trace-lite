// Сначала python -m ui.render TRACE-Site.html. Проверяем именно поставляемый файл.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const Trail=require("../ui/static/trail.js");
const html=fs.readFileSync(process.env.TRACE_HTML||"TRACE-Site.html","utf8");
const scripts=Array.from(html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g),m=>m[1]);
const snapshot=JSON.parse(scripts[0]);
const later=()=>new Promise(resolve=>setImmediate(resolve));

test("Самодостаточный файл без внешних скриптов и дублирования библиотек",()=>{
  assert.equal(scripts.length,3);
  assert.doesNotMatch(html,/<script\s+src=|<link\b[^>]+href="https?:|__TRACE_/);
  for(const code of scripts.slice(1))new vm.Script(code);
  for(const file of ["finder.js","finder.css","presentation.js","presentation.css","time_machine.js","time_machine.css","playback.js","trail.js","engraving.js","bridge.js","tools.js","features.css","design.css","neon.css","cyber.css"])
    assert.ok(html.includes(fs.readFileSync("ui/static/"+file,"utf8").replaceAll("\r\n","\n").trim()),"Пересоберите "+file);
});

test("Кадры Plotly следуют контракту и не теряют прошлые стрелки",()=>{
  for(const c of snapshot.cases){
    const layout=Trail.plan(c,900,420);
    const fig=Trail.plot(c,layout,{accent:"green",past:"blue",violet:"purple"});
    assert.equal(fig.frames.length,Trail.rowsOf(c).length);
    fig.frames.forEach((f,i)=>{
      assert.equal(String(i),f.name);
      assert.deepEqual(f.traces,[0,1,2,3]);
      assert.equal(f.data.slice(0,2).flatMap(t=>t.x).filter(x=>x===null).length,i);
      const t=f.data[Trail.rowsOf(c)[i].wallet?3:2];
      assert.deepEqual(t.x.slice(0,-1),layout.edges[i].line.map(p=>p[0]));
      assert.equal(t.line.dash,Trail.rowsOf(c)[i].wallet?"dot":"solid");
    });
  }
});

// Маленькая модель событий, без браузера или сети. Проверяем обработчики из сборки.
class Element {
  constructor(tag){
    this.tagName=tag.toUpperCase();this.dataset={};this.children=[];this.attributes={};
    this.style={setProperty(k,v){this[k]=v;}};
    this.clientWidth=960;this.clientHeight=380;this.value="";
    const cls=new Set();
    this.classList={contains:s=>cls.has(s),toggle:(s,on)=>on?cls.add(s):cls.delete(s)};
  }
  setAttribute(k,v){this.attributes[k]=v;}
  removeAttribute(k){delete this.attributes[k];}
  append(...children){this.children.push(...children);}
  prepend(child){this.children.unshift(child);}
  replaceChildren(...children){this.children=children;}
  get childNodes(){return this.children;}
  get textContent(){return this.children.map(x=>x?.textContent??x).join("");}
  set textContent(t){this.replaceChildren(t);}
  click(){if(!this.disabled)return this.onclick?.({target:this});}
  showModal(){this.open=true;}
  close(){this.open=false;}
  remove(){}
  focus(){}
  scrollIntoView(){}
  animate(){this.animations=(this.animations||0)+1;return {cancel(){}};}
}
function session({blocked=false,flags=true,reduced=false,embedded=false,empty=false,custom=null,manualTime=false,timed=false,animateEntry=false,show=false,boot={}}={}){
  const list=Array.from(html.split("<script")[0].matchAll(/<([a-z0-9]+)\b([^>]*)>/g),m=>{
    const n=new Element(m[1]);
    n.id=m[2].match(/\bid="([^"]+)"/)?.[1];
    n.hidden=/\bhidden\b/.test(m[2]);
    for(const [,k,v] of m[2].matchAll(/data-(\w+)="([^"]+)"/g))n.dataset[k]=v;
    return n;
  });
  const els=Object.fromEntries(list.filter(n=>n.id).map(n=>[n.id,n]));
  const data=structuredClone(snapshot);
  if(custom)custom(data);
  if(empty){data.cases=[];data.operations=[data.operations[0]];data.linkers={};data.normal=[];}
  if(!flags){
    data.cases=data.cases.filter(c=>!c.wallets);data.quality=null;data.linkers={};data.normal=[];data.review=false;Object.keys(data.flags).forEach(k=>data.flags[k]=false);
    Object.values(data.accounts).forEach(a=>{a.group=null;a.explanation=null;});
  }
  els.dataTable.children=[new Element("div")];
  const idList=list.filter(n=>n.id);
  assert.equal(idList.length,Object.keys(els).length);
  els.transfers=new Element("script");els.transfers.textContent=JSON.stringify(embedded?null:data);
  els.nav.children=list.filter(n=>n.dataset.screen);
  els.speed.value="1";
  const events={},errors=[],paints=[],plots=[],purges=[];
  // Как в браузере: на одно событие можно подписаться несколько раз.
  const listen=(key,fn)=>{const earlier=events[key];events[key]=earlier?e=>{earlier(e);fn(e);}:fn;};
  const doc={
    documentElement:new Element("html"),body:new Element("body"),
    getElementById:id=>els[id],
    createElement:tag=>new Element(tag),
    createElementNS:(_,tag)=>new Element(tag),
    querySelectorAll:q=>list.filter(n=>q==="[data-icon]"?n.dataset.icon:n.dataset.screen||n.dataset.jump),
    querySelector:q=>q.includes("quality")?els.nav.children.at(-1):q===".viewer"?list.find(n=>n.tagName==="ARTICLE"):new Element("meta"),
    addEventListener:listen
  };
  doc.documentElement.dataset.theme="night";
  if(show)doc.body.dataset.start="show";
  const messages=[],parent={postMessage:msg=>messages.push(msg)};
  doc.body.classList.add=()=>{};doc.body.getBoundingClientRect=()=>({height:700});
  const queue=new Map();
  let ticks=0,clock=0;
  const timers=new Map();
  const frame=now=>{
    clock=now;
    for(const [key,job] of [...timers])if(job.when<=now&&timers.delete(key))job.fn();
    const callbacks=[...queue.values()];queue.clear();
    for(const fn of callbacks)fn(now);
  };
  const context={parent,ResizeObserver:class{observe(){}},
    window:{parent,scrollTo(){},addEventListener:listen},document:doc,console:{error:err=>errors.push(err)},
    getComputedStyle:()=>({getPropertyValue:()=>"#ffffff"}),matchMedia:()=>({matches:reduced}),
    setTimeout:(fn,delay)=>{if(!timed)return 1;timers.set(++ticks,{fn,when:clock+delay});return ticks;},
    clearTimeout:key=>timers.delete(key),
    requestAnimationFrame:fn=>{
      if(!manualTime)return fn();
      queue.set(++ticks,fn);return ticks;
    },cancelAnimationFrame:key=>queue.delete(key),
    Plotly:{
      newPlot:async(plot,data)=>{if(blocked)throw Error("Включить резервный режим");plot.data=data;plots.push(plot);},
      addFrames:async()=>{},purge(plot){purges.push(plot);},animate:async(_,frame)=>paints.push(frame[0])
    }
  };
  const arrivals=new Set();
  let intersect;
  if(animateEntry){
    context.queueMicrotask=queueMicrotask;
    context.IntersectionObserver=class{
      constructor(fn){intersect=fn;}
      observe(node){node.isConnected=true;arrivals.add(node);}
      unobserve(node){arrivals.delete(node);}
    };
  }
  const enter=()=>intersect([...arrivals].map(target=>({target,isIntersecting:!target.hidden})));
  vm.runInNewContext(scripts.at(-1),context);
  const render=view=>events.message({source:parent,data:{type:"streamlit:render",args:{view,key:"demo",payload:JSON.stringify(data),...boot}}});
  if(embedded)render("data");
  if(errors.length)throw errors[0];
  return {e:els,doc,timers,events,paints,plots,purges,messages,render,frame,queue,enter,tab:i=>els.nav.children[i].click()};
}

function walk(n){
  return n?.children?[n,...n.children.flatMap(walk)]:[];
}
function find(n,label){
  const item=walk(n).find(i=>i.tagName==="BUTTON" && i.textContent.includes(label));
  assert.ok(item,"Кнопка "+label);return item;
}
test("Решения, сравнение, машина времени, шаги, лента",async()=>{
  const {e,tab,paints}=session();
  await later();
  assert.match(e.lab.textContent,/4 200 000/);
  assert.match(e.lab.textContent,/476 000/);
  find(e.lab,"Открыть дело").click();await later();
  assert.match(e.context.textContent,/D05/);
  assert.equal(e.sequence.children.length,5);
  e.play.click();assert.equal(e.play.textContent,"Пауза");e.play.click();
  e.next.click();await later(); assert.equal(paints.at(-1),"1");
  e.ribbonMode.click();assert.equal(e.stream.hidden,false);
  e.sequence.children.at(-1).click();await later();assert.match(e.amount.textContent,/405 600/);
  e.review.click();find(e.detailBody,"Сохранить").click();
  assert.match(e.review.textContent,/На рассмотрении/);
  tab(1);find(e.bench,"Центр решений").click();assert.match(e.lab.textContent,/D05/);
  find(e.bench,"Машина времени").click();
  assert.match(e.lab.textContent,/ACC0188/);
  find(e.lab,"отправитель").click();await later();
  find(e.lab,"В дело").click(); assert.match(e.context.textContent,/D11/);
  e.machineCase.click();find(e.lab,"участник круга").click();await later();
  find(e.lab,"В дело").click(); assert.match(e.context.textContent,/D10/);
  e.nodes.children[0].click();find(e.detailBody,"Отпечаток").click();
  assert.match(e.detailTitle.textContent,/Отпечаток/);
});
test("Доска, поиск, резервный режим, отключение бонусов",()=>{
  const {e,tab}=session({blocked:true});
  const pins=walk(e.lab).filter(i=>i.tagName==="BUTTON"&&i.textContent==="На доску");
  pins.forEach(b=>b.click());find(e.bench,"Доска").click();
  assert.match(e.lab.textContent,/T000743/);assert.match(e.lab.textContent,/T000277/);
  tab(0);e.query.value="ACC0188";e.query.oninput();assert.match(e.ledger.textContent,/ACC0188/);
  tab(3);assert.match(e.results.textContent,/68 из 80/);
  const no=session({flags:false});assert.equal(no.e.bench.children.length,0);
});
test("Каждое дело и кошельки",async()=>{
  const {e,tab}=session();
  for(const [i,c] of snapshot.cases.filter(c=>!c.wallets).entries()){
    tab(1);
    while(e.cards.children[i].hidden)find(e.moreCases,"Показать ещё").click();
    e.cards.children[i].click();await later();
    assert.ok(e.context.textContent.includes(c.id));
    if(!e.wallet.hidden){e.wallet.click();assert.match(e.kind.textContent,/Вероятная связь/);}
    assert.doesNotMatch(e.time.style["--pct"],/NaN/);
  }
  for(const c of snapshot.cases)for(const w of [310,625,900,1500]){
    const p=Trail.plan(c,w,340);
    assert.equal(Object.keys(p.nodes).length,Object.keys(c.roles).length);
    for(const edge of p.edges)assert.ok(edge.line.every(([x,y])=>x>=0&&x<=p.w&&y>=0&&y<=p.h));
  }
});

test("Компонент согласует экран со Streamlit, воспроизведение не шлёт события",async()=>{
  const {e,render,messages}=session({embedded:true});
  assert.equal(messages[0].type,"streamlit:componentReady");
  render("risks");find(e.lab,"Открыть дело").click();
  const values=()=>messages.filter(m=>m.type==="streamlit:setComponentValue");
  assert.equal(values().at(-1).value.view,"case");assert.equal(values().at(-1).value.caseId,"D05");
  render("case");
  const length=values().length;
  e.play.click();e.play.click();e.next.click();await later();
  assert.equal(values().length,length);
  assert.equal(e.counter.textContent,"Шаг 2 из 5");
});
test("«Операции по риску» показывает операции, даже если были открыты счета",()=>{
  const {e,tab}=session();tab(1);
  e.accounts.click();let shown=0;e.riskTable.scrollIntoView=()=>{shown++;};
  e.byRisk.click();
  const rows=walk(e.ledger).filter(n=>n.dataset.kind==="operations");
  assert.equal(shown,1);assert.equal(rows.length,10);assert.match(rows[0].textContent,/100/);
});
test("Счёт из пропущенной строки помечен в таблице и в карточке",()=>{
  const gap="Пропущена строка 749 с переводом этого счёта. Оценка может быть неточной.";
  const {e,tab}=session({custom:d=>{Object.values(d.accounts).forEach(a=>{a.gap="";});d.accounts.ACC0162.gap=gap;}});
  tab(1);e.accounts.click();e.query.value="ACC0162";e.query.oninput();
  const rows=walk(e.ledger).filter(n=>n.dataset.kind==="accounts");
  const mine=rows.filter(n=>n.textContent.includes(gap));
  assert.equal(mine.length,1);assert.match(mine[0].textContent,/ACC0162/);
  find(mine[0],"ACC0162").click();
  assert.match(e.detailBody.textContent,/Не все данные/);assert.ok(e.detailBody.textContent.includes(gap));
});
test("Прошлый раздел от Streamlit не закрывает подсказки и не уводит с дела",()=>{
  const {e,render}=session({embedded:true});
  render("risks");e.tourRisks.click();
  assert.equal(e.tour.hidden,false);assert.match(e.tour.textContent,/1 \/ 5.*476 000/);
  render("risks");render("risks");                       // ответ Streamlit ещё не догнал клик
  assert.equal(e.tour.hidden,false);assert.equal(e.case.hidden,false);
  render("case");assert.equal(e.tour.hidden,false);
  render("risks");                                       // теперь человек сам ушёл в другой раздел
  assert.equal(e.risks.hidden,false);assert.equal(e.tour.hidden,true);
});
test("Расследование за минуту: пять шагов, можно пропустить",()=>{
  const {e}=session();
  e.tourData.click();
  const seen=[];
  for(let i=0;i<5;i++){seen.push(e.tour.textContent);find(e.tour,i<4?"Дальше":"Готово").click();}
  assert.equal(e.tour.hidden,true);
  for(const [i,word] of ["Что случилось","1 ч 21 мин","27 минут","ACC0148","Решает человек"].entries())
    assert.ok(seen[i].startsWith((i+1)+" / 5")&&seen[i].includes(word),seen[i]);
  e.tourData.click();find(e.tour,"Пропустить").click();assert.equal(e.tour.hidden,true);
});
test("«Наш признак» есть только у «Круга» и «Двух городов»",()=>{
  const {e,tab}=session();tab(1);
  const cards=walk(e.cards).filter(n=>n.className?.includes("caseCard"));
  assert.equal(cards.length,27);
  for(const card of cards)
    assert.equal(card.textContent.includes("Наш признак"),/Круг|Два города/.test(card.textContent),card.textContent);
  cards.find(c=>c.textContent.includes("Круг")).click();
  assert.equal(e.ownMark.hidden,false);assert.match(e.ownNote.textContent,/вернулись к отправителю/);
  tab(1);walk(e.cards).find(n=>n.className?.includes("caseCard")&&n.textContent.includes("Цепочка")).click();
  assert.equal(e.ownMark.hidden,true);assert.equal(e.ownNote.hidden,true);
});
test("Выписка без дел сохраняет рабочую таблицу",()=>{
  const {e,tab}=session({empty:true});
  tab(2);assert.equal(e.empty.hidden,false);
  tab(0);assert.match(e.ledger.textContent,/T000001/);
});
test("Контраст кнопки, выбор пары и разный порядок на двух экранах",()=>{
  assert.ok(html.includes(".actions .btn:not(.primary){background:transparent}"));
  const {e,tab}=session({custom:d=>{
    const tx=d.operations[0];
    d.operations=[["A",0,50],["B",0,100],["C",96,600],["D",5,800],["E",84,9000]].map(([id,score,value])=>
      ({...tx,id,score,value,level:score>70?"высокий":"низкий",cases:score>70?["D01"]:[]}));
  }});
  assert.deepEqual(walk(e.lab).filter(n=>n.tagName==="INPUT").map(n=>n.value),["D","C"]);
  const ids=()=>walk(e.ledger).filter(n=>n.dataset.kind==="operations").map(n=>n.children[0].textContent);
  assert.deepEqual(ids(),["C","E","D","A","B"]);
  tab(0);assert.deepEqual(ids(),["A","B","C","D","E"]);
  tab(1);assert.deepEqual(ids(),["C","E","D","A","B"]);
});

test("Машина времени сохраняет позицию на паузе и убирает будущие дела при перемотке",()=>{
  const {e,frame,queue,messages}=session({manualTime:true,embedded:true});
  e.nav.children[1].click();
  find(e.bench,"Машина времени").click();
  const objects=walk(e.lab);
  const visible=cls=>objects.filter(n=>n.attributes.class?.split(" ").includes(cls)&&n.attributes.visibility==="visible");
  const slider=objects.find(n=>n.type==="range");
  const hub=visible("tmHub")[0],place=hub.attributes.transform;
  assert.equal(hub.attributes["data-account"],"ACC0188");
  // На старте виден перевод самого счёта, а не чужой перевод из того же дела.
  assert.match(objects.find(n=>n.className==="tmEnds").textContent,/ACC0188/);
  assert.equal(visible("tmPoint").length,1);
  assert.equal(visible("tmEdge").length,0);
  const count=messages.length;
  find(e.lab,"Пуск").click();frame(0);frame(530);
  assert.equal(visible("tmEdge").length,1);
  const dot=visible("tmPulse")[0],before=dot.attributes.transform;
  find(e.lab,"Пауза").click();frame(3000);
  assert.equal(queue.size,0);
  assert.equal(dot.attributes.transform,before);
  find(e.lab,"Дальше").click();frame(3010);frame(3170);
  assert.notEqual(dot.attributes.transform,before);
  frame(9000);assert.equal(visible("tmEdge").length,6);
  frame(23000);assert.equal(queue.size,0);
  assert.equal(visible("tmEdge").length,14);
  assert.equal(visible("tmPoint").length,14);
  assert.equal(visible("tmPulse").length,0);
  assert.deepEqual([...new Set(visible("tmEdge").map(n=>n.attributes["data-case"]))],["D13","D11","D10"]);
  assert.equal(visible("tmHub")[0].attributes.transform,place);
  slider.value=5;slider.oninput();
  assert.equal(visible("tmPoint").length,6);assert.equal(visible("tmEdge").length,5);
  assert.equal(messages.length,count);
  find(e.lab,"Дальше").click();frame(24500);frame(25400);
  find(e.lab,"В дело").click();frame(25500);assert.equal(queue.size,0);
  assert.match(e.context.textContent,/D11/);assert.match(e.counter.textContent,/Шаг 1 /);
});
test("Раскладка всех связных на широком и узком экране",()=>{
  const tm=require("../ui/static/time_machine.js");
  for(const [id,ids] of Object.entries(snapshot.linkers)){
    const cases=ids.map(key=>snapshot.cases.find(c=>c.id===key)).sort((a,b)=>a.start.localeCompare(b.start));
    for(const narrow of [true,false]){
      const {points,width,height}=tm.layout(id,cases,narrow);
      assert.deepEqual(points.get(id),[width/2,height/2]);
      for(const [name,[x,y]] of points){
        assert.ok(x>56&&x<width-56&&y>19&&y<height-19);
        for(const [other,[u,v]] of points){
          if(other!==name)assert.ok(Math.abs(x-u)>112||Math.abs(y-v)>38,id+" · "+name+" / "+other);
        }
      }
      for(const {row} of tm.sequence(cases)){
        const p=tm.path(points,id,row);
        assert.ok(!p.d.includes("NaN"));
        const [x,y]=p.at(0),[u,v]=p.at(1);
        const [ax,ay]=points.get(row.sender),[bx,by]=points.get(row.receiver);
        assert.ok((u-x)*(bx-ax)+(v-y)*(by-ay)>0);
      }
    }
  }
});

test("Кольцо и число синхронны, итоговые суммы сохранены, лента дел раскрывается",()=>{
  const {e,enter,frame}=session({manualTime:true,animateEntry:true});
  const rings=walk(e.lab).filter(n=>n.className==="grade");
  assert.equal(rings.length,2);
  enter();frame(0);frame(320);
  const half=Number(rings[1].children[0].textContent);
  assert.ok(half>0&&half<100);
  assert.ok(Math.abs(parseFloat(rings[1].style["--rate"])-half)<1);
  frame(900);
  assert.equal(rings[0].children[0].textContent,"45");
  assert.equal(rings[1].style["--rate"],"100%");
  assert.ok(e.totals.textContent.includes(snapshot.total));
  const list=snapshot.cases.filter(c=>!c.wallets);
  assert.equal(e.cards.children.filter(n=>!n.hidden).length,6);
  assert.equal(e.cards.children[0].animations,undefined);   // тексты и таблицы не двигаем
  assert.ok(e.cards.children.every((n,i)=>n.textContent.includes(list[i].total)));
  find(e.moreCases,"Показать ещё").click();
  assert.equal(e.cards.children.filter(n=>!n.hidden).length,12);
  const calm=session({manualTime:true,animateEntry:true,reduced:true});
  calm.enter();
  assert.match(calm.e.lab.textContent,/4 200 000/);
});

test("Показ повторяет реальные операции и переключается вручную",async()=>{
  const {e,events,frame,queue}=session({show:true,manualTime:true});
  const key=code=>events.keydown({code,target:{tagName:"BODY"},preventDefault(){}});
  assert.equal(e.cueNav.children.length,6);
  assert.equal(e.cueNav.hidden,false);assert.match(e.cueTitle.textContent,/T000277.*T000743/);
  key("Digit2");assert.match(e.cueSample.textContent,/27/);
  key("PageDown");assert.match(e.cueTitle.textContent,/ACC0188/);
  key("Space");frame(0);frame(520);
  assert.ok(find(e.lab,"Пауза"));key("Space");assert.equal(queue.size,0);
  key("Digit4");assert.match(e.context.textContent,/D05/);assert.ok(e.stream.hidden);
  key("Digit5");assert.equal(e.stream.hidden,false);
  e.sequence.children.at(-1).click();await later();assert.match(e.amount.textContent,/405 600/);
  key("Digit6");assert.equal(e.quality.hidden,false);assert.match(e.results.textContent,/68 из 80/);
  assert.match(e.results.textContent,/895 из 1 062 переводов.*Без повторов66 из 80167 переводов, ложных тревог 3, точность 95,7\u00a0%/);
  key("Escape");assert.equal(e.cueNav.hidden,true);
  assert.equal(e.risks.hidden,false);assert.equal(e.showButton.textContent,"Показ");
});
test("Шесть сцен автопоказа дожидаются всех переводов, затем останавливаются",async()=>{
  const {e,frame,doc,queue,timers}=session({manualTime:true,timed:true});
  e.showButton.click();
  assert.ok(!e.autoCue.hidden);assert.equal(e.autoCue.dataset.phase,"manual");
  e.autoCue.click();
  const seen=[],states={};
  const chapters=snapshot.cases.filter(c=>!c.wallets&&snapshot.linkers.ACC0188.includes(c.id));
  const n=chapters.reduce((sum,c)=>sum+c.rows.length,0);
  let ms=0;
  for(;ms<85000;ms+=100){
    frame(ms);await later();
    const cue=doc.body.dataset.cue;
    if(seen.at(-1)!==cue)seen.push(cue);
    if(cue==="route"||cue==="ribbon"){
      (states[cue]??=new Set()).add(e.kind.textContent);
    }
    if(cue==="machine"&&e.lab.textContent.includes(n+" / "+n))states.end=true;
    if(e.autoCue.dataset.phase==="done")break;
  }
  assert.deepEqual(seen,["compare","overview","machine","route","ribbon","quality"]);
  const c=snapshot.cases.find(c=>c.id==="D05"&&!c.wallets);
  assert.deepEqual([...states.route],c.rows.map(t=>"Перевод · "+t.id));
  assert.deepEqual([...states.ribbon],[...states.route]);
  assert.ok(states.end,"Машина времени дошла до конца");
  assert.equal(e.autoCue.dataset.phase,"done");
  assert.ok(ms>=61000&&ms<71000);
  assert.equal(queue.size,0);assert.equal(timers.size,0);
  e.autoCue.click();assert.equal(doc.body.dataset.cue,"compare");
  e.showButton.click();assert.equal(queue.size,0);
  assert.ok(e.autoCue.hidden&&e.cueProgress.hidden&&!e.risks.hidden);
});

test("Автопоказ замораживается в скрытой вкладке и при паузе, ручной переход отменяет таймер",async()=>{
  const {e,frame,doc,events,queue}=session({manualTime:true,timed:true});
  const key=code=>events.keydown({code,target:{tagName:"BODY"},preventDefault(){}});
  key("KeyP");key("KeyA");
  for(let t=0;t<=20500;t+=100)frame(t);
  assert.equal(doc.body.dataset.cue,"machine");
  doc.hidden=true;events.visibilitychange();
  const label=e.lab.textContent;
  frame(69000);assert.equal(e.lab.textContent,label);
  assert.equal(e.autoCue.dataset.phase,"paused");
  doc.hidden=false;events.visibilitychange();frame(70000);
  assert.equal(e.autoCue.dataset.phase,"paused");key("Space");
  frame(71000);frame(71200);assert.equal(e.autoCue.dataset.phase,"running");
  key("Space");assert.equal(e.autoCue.dataset.phase,"paused");
  key("Digit4");assert.equal(e.autoCue.dataset.phase,"manual");
  frame(99900);await later();assert.equal(doc.body.dataset.cue,"route");
  assert.equal(queue.size,0);assert.equal(e.play.textContent,"Пуск");
  key("Escape");assert.equal(e.cueNav.hidden,true);
});

test("Медленный граф не пропускает последний перевод при автоматическом показе",async()=>{
  const {e,frame,doc,timers}=session({show:true,manualTime:true,timed:true});
  e.autoCue.click();
  let ms=0;
  while(ms<36000 && !(doc.body.dataset.cue==="route" && e.play.textContent==="Пауза" && timers.size)){
    frame(ms);await later();ms+=100;
  }
  assert.equal(doc.body.dataset.cue,"route");
  assert.ok(timers.size);
  for(const job of timers.values())job.when+=9000;
  const delayed=ms;
  for(;ms<=delayed+12000;ms+=100){frame(ms);await later();}
  assert.equal(doc.body.dataset.cue,"route");
  assert.equal(e.autoCue.dataset.phase,"running");
  for(;ms<=delayed+20800;ms+=100){frame(ms);await later();}
  assert.equal(doc.body.dataset.cue,"ribbon");
  e.showButton.click();
});

test("Выход из показа возвращает исходное дело, шаг и вид",async()=>{
  const {e,tab}=session();
  tab(2);e.ribbonMode.click();e.sequence.children[2].click();await later();
  e.showButton.click();find(e.cueNav,"Качество").click();e.showButton.click();
  assert.equal(e.case.hidden,false);assert.equal(e.stream.hidden,false);
  assert.match(e.counter.textContent,/Шаг 3 из 5/);
  assert.match(e.amount.textContent,/444 100/);
  assert.equal(session({embedded:true}).e.showButton.hidden,true);
  assert.equal(session({flags:false}).e.showButton.hidden,true);
});

test("Быстрый переход на точный перевод сохраняется при пересоздании компонента",()=>{
  const {e,events,messages}=session({embedded:true});
  events.keydown({code:"Slash",key:"/",target:{tagName:"BODY"},preventDefault(){}});
  const input=walk(e.detailBody).find(n=>n.tagName==="INPUT");
  input.value="t000748";input.oninput();
  input.onkeydown({key:"Enter",preventDefault(){}});
  assert.match(e.counter.textContent,/Шаг 3 из 5/);
  const value=messages.filter(m=>m.type==="streamlit:setComponentValue").at(-1).value;
  assert.equal(value.txId,"T000748");assert.equal(value.caseId,"D05");
  const again=session({embedded:true,boot:value});
  assert.match(again.e.counter.textContent,/Шаг 3 из 5/);
  assert.match(again.e.amount.textContent,/444 100/);
});
test("Поиск отличает счёт, сумму, дело и вероятную связь",()=>{
  const {e}=session();
  function lookup(key){
    e.findRisk.click();
    const input=walk(e.detailBody).find(n=>n.tagName==="INPUT");
    input.value=key;input.oninput();
    return input;
  }
  lookup("4 200 000");assert.match(e.detailBody.textContent,/T000277/);
  lookup("acc0188");find(e.detailBody,"ACC0188").click();
  assert.equal(e.detailTitle.textContent,"Счёт ACC0188");
  e.close.click();lookup("D05");find(e.detailBody,"D05").click();assert.match(e.context.textContent,/D05/);
  const c=snapshot.cases.find(c=>c.wallets);
  const link=c.rows.find(r=>r.wallet);
  lookup(link.receiver);find(e.detailBody,link.receiver).click();
  assert.match(e.kind.textContent,/Вероятная связь/);
  lookup("ZZZ-no-result");assert.match(e.detailBody.textContent,/Нет совпадений/);
});
test("Фильтры и заметка переживают демонстрацию",()=>{
  const {e,tab}=session();
  tab(2);e.review.click();
  const area=walk(e.detailBody).find(n=>n.tagName==="TEXTAREA");
  area.value="Сверить платёж по счету";find(e.detailBody,"Сохранить").click();
  tab(1);e.query.value="ACC0188";e.query.oninput();
  find(e.bench,"Центр решений").click();
  e.showButton.click();find(e.cueNav,"Выписка").click();e.showButton.click();
  assert.equal(e.query.value,"ACC0188");
  assert.match(e.lab.textContent,/Сверить платёж/);
  assert.match(e.ledger.textContent,/ACC0188/);
});

test("Лента сохраняет кнопки и масштаб при перемотке в обе стороны",async()=>{
  const {e,tab}=session();
  tab(2);e.ribbonMode.click();await later();
  const strip=e.stream.children[0],area=strip.children[0];
  const [band,...buttons]=area.children;
  assert.equal(band.children.length,4);
  assert.equal(buttons.length,5);
  assert.ok(parseFloat(strip.style.minWidth)>=5*148);
  for(const step of [1,3,4,0,2]){
    buttons[step].click();await later();
    assert.equal(e.stream.children[0],strip);
    assert.equal(area.children[step+1],buttons[step]);
    assert.equal(buttons[step].attributes["aria-current"],"step");
    assert.equal(buttons.filter(b=>b.attributes["aria-current"]).length,1);
    assert.equal(band.children.filter(g=>g.attributes["data-state"]!=="future").length,step);
    assert.match(e.counter.textContent,new RegExp("Шаг "+(step+1)+" из 5"));
  }
});
test("Скрытый граф не запускается, старые слои освобождаются после смены темы и дела",async()=>{
  const {e,tab,plots,purges}=session();
  await later();assert.equal(plots.length,0);
  tab(2);e.theme.click();e.theme.click();
  await later();assert.equal(plots.length,3);
  assert.deepEqual(purges,plots.slice(0,2));
  e.next.click();e.theme.click();
  await later();assert.deepEqual(purges,plots.slice(0,3));
  assert.match(e.counter.textContent,/Шаг 2 из 5/);
  tab(1);e.cards.children[0].click();await later();
  assert.equal(purges.length,plots.length-1);
  assert.equal(new Set(purges).size,purges.length);
  const alt=session({blocked:true});
  alt.tab(2);await later();
  assert.match(alt.e.toast.textContent,/резервная/);
  alt.e.next.click();await later();assert.match(alt.e.counter.textContent,/Шаг 2/);
});
test("Клавиши показа работают после выбора скорости и не мешают вводу текста",()=>{
  const {e,events}=session({show:true});
  const key=(code,target)=>events.keydown({code,target,preventDefault(){}});
  key("Digit4",walk(e.lab).find(n=>n.readOnly));
  assert.equal(e.case.hidden,false);
  key("Digit5",e.speed);assert.equal(e.stream.hidden,false);
  key("Escape",e.speed);assert.equal(e.cueNav.hidden,true);
  key("KeyP",e.query);assert.equal(e.cueNav.hidden,true);
});
