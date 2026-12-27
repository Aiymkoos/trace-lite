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
  for(const file of ["playback.js","trail.js","engraving.js","bridge.js","tools.js","features.css","design.css"])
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
function session({blocked=false,flags=true,reduced=false}={}){
  const list=Array.from(html.split("<script")[0].matchAll(/<([a-z0-9]+)\b([^>]*)>/g),m=>{
    const n=new Element(m[1]);
    n.id=m[2].match(/\bid="([^"]+)"/)?.[1];
    n.hidden=/\bhidden\b/.test(m[2]);
    for(const [,k,v] of m[2].matchAll(/data-(\w+)="([^"]+)"/g))n.dataset[k]=v;
    return n;
  });
  const els=Object.fromEntries(list.filter(n=>n.id).map(n=>[n.id,n]));
  const data=structuredClone(snapshot);
  if(!flags){
    data.cases=data.cases.filter(c=>!c.wallets);data.quality=null;data.linkers={};data.normal=[];data.review=false;Object.keys(data.flags).forEach(k=>data.flags[k]=false);
    Object.values(data.accounts).forEach(a=>{a.group=null;a.explanation=null;});
  }
  els.dataTable.children=[new Element("div")];
  const idList=list.filter(n=>n.id);
  assert.equal(idList.length,Object.keys(els).length);
  els.transfers=new Element("script");els.transfers.textContent=JSON.stringify(data);
  els.nav.children=list.filter(n=>n.dataset.screen);
  els.speed.value="1";
  const events={},errors=[],paints=[];
  const doc={
    documentElement:new Element("html"),body:new Element("body"),
    getElementById:id=>els[id],
    createElement:tag=>new Element(tag),
    createElementNS:(_,tag)=>new Element(tag),
    querySelectorAll:q=>list.filter(n=>q==="[data-icon]"?n.dataset.icon:n.dataset.screen||n.dataset.jump),
    querySelector:q=>q.includes("quality")?els.nav.children.at(-1):q===".viewer"?list.find(n=>n.tagName==="ARTICLE"):new Element("meta"),
    addEventListener:(key,fn)=>events[key]=fn
  };
  doc.documentElement.dataset.theme="night";
  const context={
    window:{scrollTo(){},addEventListener(){}},document:doc,console:{error:err=>errors.push(err)},
    getComputedStyle:()=>({getPropertyValue:()=>"#ffffff"}),matchMedia:()=>({matches:reduced}),
    setTimeout:()=>1,clearTimeout(){},
    requestAnimationFrame:fn=>fn(),
    Plotly:{
      newPlot:async()=>{if(blocked)throw Error("Включить резервный режим");},
      addFrames:async()=>{},purge(){},animate:async(_,frame)=>paints.push(frame[0])
    }
  };
  vm.runInNewContext(scripts.at(-1),context);
  if(errors.length)throw errors[0];
  return {e:els,events,paints,tab:i=>els.nav.children[i].click()};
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
  find(e.lab,"Открыть дело").click();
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
    tab(1); e.cards.children[i].click();await later();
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
