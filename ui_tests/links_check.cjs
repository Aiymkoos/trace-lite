"use strict";
// Сравнивает граф на сайте (ui/static/links.js) с графом из Python. Запускает его test_links.py.
const fs=require("node:fs"),path=require("node:path");
const Links=require(path.join(__dirname,"../ui/static/links.js"));
const data=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
const model=Links.model(data.operations,data.accounts,data.shops,data.limit);
const wrong=[];
for(const want of data.expect){
  const got=Links.network(model,want.account,want.depth);
  const edges=got.edges.map(e=>[e.source,e.target,e.count].join()).sort().join(";");
  let far=0;
  for(const [id,[x,y]] of Object.entries(want.places)){
    const p=got.places.get(id)||[99,99];
    far=Math.max(far,Math.abs(p[0]-x),Math.abs(p[1]-y));
  }
  if(got.ids.slice().sort().join()!==want.nodes.join()||edges!==want.edges.join(";")||got.hidden!==want.hidden||far>.002)
    wrong.push(want.account+", переходов "+want.depth);
}
for(const [number,ids] of Object.entries(data.groups)){
  const got=Links.group(model,ids[0]);
  if(got.ids.slice().sort().join()!==ids.join()||[...got.places.values()].some(p=>!p.every(Number.isFinite)))wrong.push("группа "+number);
}
process.stdout.write(JSON.stringify(wrong));
