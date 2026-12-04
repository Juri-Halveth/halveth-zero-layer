"use strict";
(() => {
  const m=globalThis.ReleaseModel;
  const el=id=>document.getElementById(id);
  const camera=el("camera"), scenario=el("scenario"), slider=el("step");
  const cameraNames={vortex:"Schrägansicht",eye:"Vorderansicht",thrust:"Seitenansicht",corridor:"Tiefenperspektive"};
  const outlines=["#72ada9","#8acca9","#ff8954","#8dc9c6","#a5ccc5"];
  function drawing(view,state) {
    const scale=view==="corridor"?175:113;
    function screen(point) {
      const [x,y]=m.project(point,view);
      return [220+x*scale,193-y*scale];
    }
    const pair=p=>screen(p).map(n=>n.toFixed(2)).join(",");
    const path=(points,color,width=1,opacity=1)=>'<polyline points="'+points.map(pair).join(" ")+'" fill="none" stroke="'+color+'" stroke-width="'+width+'" opacity="'+opacity+'"/>';
    const face=(points,fill,stroke,width=1)=>'<polygon points="'+points.map(pair).join(" ")+'" fill="'+fill+'" stroke="'+stroke+'" stroke-width="'+width+'"/>';
    let markup="";
    // The grid and rails share the plates' coordinate system in every camera.
    for(let i=-6;i<=6;i++){
      const a=i/4;
      markup+=path([m.point(0,a,-1.5,-.18),m.point(0,a,1.5,-.18)],"#34525b",.7,.67);
      markup+=path([m.point(0,-1.5,a,-.18),m.point(0,1.5,a,-.18)],"#34525b",.7,.67);
    }
    for(const [x,z] of [[-.85,-.45],[.85,-.45],[-.85,.45],[.85,.45]])
      markup+=path([m.point(0,x,z,-.08),m.point(4,x,z,.12)],"#7aa6a5",.8,.65);
    for(let i=0;i<5;i++){
      const current=i===state.index, future=i>state.index;
      const stroke=current?(state.blocked?"#ff8b89":"#ff9569"):(future?"#6e9798":outlines[i]);
      const fill=current?(state.blocked?"#85434c":"#a74a28"):(future?"#233d47":"#28555a");
      const top=m.corners(i), bottom=m.corners(i,-.075);
      for(const [a,b] of [[2,3],[3,0],[1,2],[0,1]])
        markup+=face([bottom[a],bottom[b],top[b],top[a]],"#132b35",stroke,.8);
      markup+=face(top,fill,stroke,current?2.3:1.3);
      const line=current?"#ffbc99":"#94c2b9";
      for(let j=0;j<7;j++){
        const x=-.89+j*.28;
        const p=(a,b)=>m.point(i,a,b,.012);
        markup+=path([p(x,-.53),p(x,-.34),p(x+.09,-.25),p(x+.09,-.09)],line,.8,.8);
        markup+=path([p(x,.52),p(x,.32),p(x-.07,.25),p(x-.07,.12)],line,.8,.8);
      }
      for(const x of (i===2?[-.33,.33]:[0])){
        const w=i===2?.22:.35, d=.13;
        markup+=face([[x-w,-d],[x+w,-d],[x+w,d],[x-w,d]].map(([a,b])=>m.point(i,a,b,.02)),
          current?"#26363a":"#142931",line,1);
      }
      const [ax,ay]=screen(m.point(i,.91,.34,.02)), ly=328-i*66;
      markup+='<polyline points="'+ax+','+ay+' 390,'+ly+' 405,'+ly+'" fill="none" stroke="'+stroke+'" stroke-width="1"/>';
      markup+='<circle cx="'+ax+'" cy="'+ay+'" r="3" fill="'+stroke+'"/><text x="417" y="'+(ly+5)+'" fill="'+(current?"#ffb48e":"#d3e1dd")+'" font-size="17" font-weight="'+(current?700:500)+'" font-family="Segoe UI, sans-serif">'+m.layers[i]+'</text>';
    }
    return markup;
  }
  function draw(){
    const time=Number(slider.value), view=camera.value, status=m.state(scenario.value,time);
    const picture=drawing(view,status);
    el("scene").innerHTML='<title id="sceneTitle">Schichten der Paketfreigabe</title><desc id="sceneDesc">'+status.title+'. '+status.detail+'</desc>'+picture;
    el("labScene").innerHTML=picture;
    el("labScene").setAttribute("aria-label",cameraNames[view]+". "+status.title+". "+status.detail);
    el("cameraName").textContent=cameraNames[view].toLocaleUpperCase("de");
    el("model-caption").textContent=cameraNames[view]+" · "+status.title;
    el("stage").textContent=status.title;
    el("reason").textContent=status.detail;
    el("time").textContent="t = "+time;
    el("advance").textContent=time===4?"Von vorn":"Nächster Schritt";
  }
  slider.addEventListener("input",draw);
  scenario.addEventListener("change",()=>{slider.value=({good:4,tamper:1,noSlh:2,noMl:2,retry:4})[scenario.value];draw();});
  camera.addEventListener("change",draw);
  el("advance").addEventListener("click",()=>{slider.value=(Number(slider.value)+1)%5;draw();});
  draw();
})();
