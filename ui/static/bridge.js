// Данные сессии не записываются в каталог статических файлов.
(() => {
  let sync, revision, sequence=0;
  const snapshot=JSON.parse(document.getElementById("transfers").textContent);
  function post(type,fields){
    window.parent.postMessage({isStreamlitMessage:true,type:"streamlit:"+type,...fields},"*");
  }
  function start(d,options,send){
    try{
      sync=window.startRehearsal(d,options,send);
    }catch(error){
      const status=document.getElementById("status");
      status.hidden=false;
      status.textContent="Не удалось показать выписку. Откройте файл ещё раз.";
      console.error(error);
    }
  }
  if(snapshot){start(snapshot);return;}
  document.body.classList.add("embedded");
  let height=0;
  function fit(){
    const h=Math.ceil(document.body.getBoundingClientRect().height)+4;
    if(h!==height){height=h;post("setFrameHeight",{height:h});}
  }
  const observer=new ResizeObserver(fit);
  observer.observe(document.body);
  window.addEventListener("message",event=>{
    if(event.source!==parent || event.data?.type!=="streamlit:render")return;
    const args=event.data.args;
    if(sync && revision!==args.key){window.location.reload();return;}
    revision=args.key;
    if(sync)sync(args.view,args.jump);
    else start(JSON.parse(args.payload),args,value=>post("setComponentValue",{dataType:"json",value:{...value,sequence:++sequence}}));
    fit();
  });
  post("componentReady",{apiVersion:1});
})();
