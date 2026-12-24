'use strict';
const $ = id => document.getElementById(id);
const keys = ['blue','blue_bg','violet','violet_bg'];
const names = ['Green','Violet','Blue'];
const colors = ['#65e1ae','#c1a5ff','#81c6ff'];
const fields = ['lane','cells','entry','travel','note'];
const cache = new Map();
let info, events, eventData, original, focusXY, page, background=false, undo=[], dirty=false;
let graphVersion=0, routeVersion=0, measureVersion=0, busy=false;

function message(s, error=false) {
  $('msg').textContent=s;
  $('msg').className=error?'error':'';
}
async function api(path,data) {
  const response=await fetch('/'+path,data===undefined?{}:{
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)
  });
  const value=await response.json();
  if(!response.ok) throw Error(value.error);
  return value;
}
function frame(n) {
  if(!cache.has(n)) {
    const img=new Image();
    img.src='/frame/'+n+'?source='+info.sha256;
    cache.set(n,img.decode().then(()=>img));
    if(cache.size>36) cache.delete(cache.keys().next().value);
  }
  return cache.get(n);
}
function point(e) {
  const c=e.currentTarget, r=c.getBoundingClientRect();
  return [c.left+(e.clientX-r.left)*c.span/r.width,
          c.topY+(e.clientY-r.top)*c.span*c.height/c.width/r.height];
}
function draw(canvas,img,x,y,span) {
  canvas.left=x;canvas.topY=y;canvas.span=span;
  const ctx=canvas.getContext('2d'), scale=canvas.width/span;
  ctx.setTransform(scale,0,0,scale,-x*scale,-y*scale);
  ctx.clearRect(x,y,span,canvas.height/scale);
  ctx.imageSmoothingEnabled=false;
  ctx.filter='brightness('+$('gain').value+')';
  ctx.drawImage(img,0,0);
  ctx.filter='none';
  return ctx;
}
function roiOverlay(ctx,roi,bg) {
  const [x,y,w,h]=roi;
  ctx.beginPath();
  ctx.ellipse(x+w/2,y+h/2,w/2,h/2,0,0,2*Math.PI);
  ctx.strokeStyle=bg?'#ffbe51':'#57ffcd';
  ctx.lineWidth=0.43;
  ctx.stroke();
}
async function crops() {
  const version=++graphVersion, b=eventData.page, width=+$('zoom').value;
  const [x,y]=focusXY;
  await Promise.all(names.map(async (name,i)=>{
    const n=b-2+i,c=$('crop'+i);
    $('label'+i).textContent=name+'  ·  '+n;
    const img=await frame(n);
    if(version!==graphVersion)return;
    const ctx=draw(c,img,x-width/2,y-width/3,width);
    for(const [k,roi] of Object.entries(eventData.rois))
      if(k.startsWith(name.toLowerCase()))roiOverlay(ctx,roi,k.endsWith('_bg'));
    c.dataset.ready=n;
  }));
}
function cycle(n) {return info.pairs.find(b=>n<=b && n>b-3)}
function trackOverlay(ctx,zoom) {
  const path=eventData.track;
  if(!path || !$('overlay').checked)return;
  ctx.save();
  for(let i=0;i<path.length;i++){
    const [p,x,y,width]=path[i];
    const [prev,px,py]=path[i-1]||path[i];
    ctx.beginPath();
    ctx.moveTo(px,py);ctx.lineTo(x,y);
    ctx.lineWidth=2.5/zoom;
    ctx.shadowColor='#002233';ctx.shadowBlur=2;
    ctx.setLineDash(p-prev>3?[6/zoom,5/zoom]:[]);
    ctx.strokeStyle=p-prev>3?'#ff9e53':'#40cef8';
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.arc(x,y,p===page?Math.max(10,width/2+3):3/zoom,0,Math.PI*2);
    if(p===page){ctx.strokeStyle='#fff';ctx.stroke()}
    else {ctx.fillStyle='#95eaff';ctx.fill()}
  }
  ctx.restore();
}
function seekSpot(direction){
  const path=eventData.track;
  const point=direction>0?path.find(s=>s[0]>page):path.findLast(s=>s[0]<page);
  if(point)route(point[0]);
}
// Route navigation is independent of the pinned photometry center.
function routePosition(n) {
  const track=eventData.track;
  if(!track?.length)return {xy:focusXY,label:'Manual center'};
  const i=track.findIndex(s=>s[0]>=n);
  if(i>=0 && track[i][0]===n)return {xy:track[i].slice(1,3),label:'Detected'};
  if(i<=0){
    const edge=i===0?track[0]:track.at(-1);
    return {xy:edge.slice(1,3),label:'Outside track · held at '+edge[0],estimated:true};
  }
  const [p,x,y]=track[i-1], [q,u,v]=track[i];
  const t=(n-p)/(q-p);
  return {xy:[x+t*(u-x),y+t*(v-y)],label:q-p>3?'Estimated · gap':'Estimated',estimated:true};
}
function closeup(ctx,img,position,zoom) {
  const [x,y]=position.xy;
  const w=eventData.track?72:+$('zoom').value;
  const color=position.estimated?'#ffc372':'#60ffd1';
  const detail=$('detail');
  draw(detail,img,x-w/2,y-w/3,w);
  detail.style.borderColor=color;
  $('position').textContent=position.label;
  $('position').style.color=color;
  $('hint').textContent=Math.round(x)+', '+Math.round(y)+' px · '+w+' × '+w*2/3;
  ctx.save();
  ctx.strokeStyle=color;
  ctx.lineWidth=3/zoom;
  if(position.estimated)ctx.setLineDash([6/zoom,4/zoom]);
  ctx.strokeRect(x-w/2,y-w/3,w,w*2/3);
  ctx.restore();
}
async function route(n) {
  const version=++routeVersion;
  page=Math.max(1,Math.min(info.pages,Math.round(n)||1));
  $('jump').value=$('scrub').value=page;
  const b=cycle(page), anchor=page;
  $('pin').disabled=!b || b===eventData.page;
  const img=await frame(page);
  if(version!==routeVersion)return;
  $('frame').textContent=(b?names[page-b+2]:'Unpaired')+' · '+page;
  const zoom=+$('routeZoom').value;
  const width=info.width/zoom,height=info.height/zoom;
  const position=routePosition(page);
  const center=position.xy;
  const left=Math.max(0,Math.min(info.width-width,center[0]-width/2));
  const top=Math.max(0,Math.min(info.height-height,center[1]-height/2));
  const ctx=draw($('overview'),img,left,top,width);
  if(eventData.evidence?.[0]===anchor) {
    ctx.strokeStyle='#ffbd49';ctx.beginPath();
    ctx.arc(...eventData.evidence.slice(1),14,0,2*Math.PI);ctx.stroke();
  }
  trackOverlay(ctx,zoom);
  closeup(ctx,img,position,zoom);
  if(eventData.track){
    $('beforePoint').disabled=page<=eventData.track[0][0];
    $('afterPoint').disabled=page>=eventData.track.at(-1)[0];
  }
  $('overview').dataset.ready=page;
  await Promise.all([-6,-3,0,3,6].map(async (d,i)=>{
    const button=$('thumb'+i), p=anchor+d;
    button.style.visibility=p>=1&&p<=info.pages?'visible':'hidden';
    if(p<1||p>info.pages)return;
    button.className=d===0?'active':'';
    const pic=await frame(p);
    if(version!==routeVersion)return;
    const [x,y]=routePosition(p).xy;
    draw(button.firstChild,pic,Math.max(0,x-150),y-80,480);
    button.lastChild.textContent=p;
    button.onclick=()=>route(p);
  }));
}
const fmt=(n,places=3)=>n==null?'—':n.toFixed(places);
async function metrics() {
  const version=++measureVersion;
  let result;
  try { result=await api('measure',eventData) }
  catch(e) {if(version===measureVersion){$('flags').textContent=e.message;$('metrics').replaceChildren();$('values').replaceChildren()}return}
  if(version!==measureVersion)return;
  $('values').innerHTML=keys.map((k,i)=>{
    const r=result.regions[k];
    return '<tr><td>'+['Blue fluid','Blue background','Violet fluid','Violet background'][i]+'</td><td>'+fmt(r?.mean)+'</td><td>'+fmt(r?.sd,2)+'</td><td>'+(r?.count??'—')+'</td></tr>';
  }).join('');
  $('metrics').innerHTML=['B','V','ratio','pH'].map((k,i)=>'<div><small>'+['Blue − BG','Violet − BG','B / V','pH'][i]+'</small><b>'+fmt(result[k],i===2?5:3)+'</b></div>').join('');
  $('flags').textContent=result.flags.join(' · ');
}
function refresh() {
  fields.forEach(k=>$(k).value=eventData[k]);
  $('title').textContent=(eventData.id?.startsWith('row-')?'Workbook '+eventData.id:'Manual event')+' · '+eventData.status;
  $('warning').textContent=eventData.warning?'Original workbook comparison: '+eventData.warning:'';
  $('trackTools').hidden=!eventData.track;
  if(eventData.track){
    $('title').textContent=eventData.lane+' · '+eventData.id+' · '+eventData.status;
    $('warning').textContent=eventData.warning||'';
    $('prediction').textContent='Detected path · '+eventData.route;
  }
  $('undo').disabled=!undo.length;
  $('evidence').textContent=eventData.evidence?'Marker · '+eventData.evidence[0]:'No route marker';
  $('evidence').disabled=$('clear').disabled=!eventData.evidence;
  crops();route(page);metrics();
}
function change(edit) {
  if(busy)return;
  undo.push(structuredClone(eventData));
  edit(eventData);
  dirty=true;
  message('Unsaved changes');
  refresh();
}
function queue() {
  $('progress').textContent=events.filter(e=>e.status==='Reviewed').length+' of '+events.length+' reviewed';
  $('queue').replaceChildren();
  for(const e of filtered()) {
    const button=document.createElement('button');
    button.textContent=(e.warning?'⚠ ':'')+'Page '+e.page;
    const label=document.createElement('small');
    label.textContent=e.track?e.lane+' · '+e.travel+' · '+e.status:(e.id.startsWith('row-')?e.id:e.lane)+' · '+e.status;
    button.append(label);
    if(e.id===eventData.id)button.className='active';
    button.onclick=()=>load(e);
    $('queue').append(button);
  }
  const active=$('queue').querySelector('.active');
  if(active)$('queue').scrollTop=Math.max(0,active.offsetTop-$('queue').offsetTop-$('queue').clientHeight/2);
}
function filtered() {
  const f=$('filter').value;
  return events.filter(e=>f==='All events'||e.status===f||e.lane===f||(e.track&&f==='Travel '+e.travel)||(f==='Discrepancies'&&e.warning));
}
function load(e) {
  if(busy || (dirty && !confirm('Discard unsaved changes?')))return;
  original=structuredClone(e);
  eventData=structuredClone(e);
  dirty=false;undo=[];
  page=e.page-2;
  const r=e.rois.blue;
  focusXY=r?[r[0]+r[2]/2,r[1]+r[3]/2]:[Math.min(240,info.width/2),Math.min(e.lane==='Top'?382:510,info.height/2+120)];
  selectTool(false);queue();refresh();message('');
}
function blank() {
  const b=cycle(page)||eventData?.page||info.pairs[0];
  const pos=focusXY;
  load({page:b,lane:eventData?.lane||'Top',entry:'U',travel:'U',cells:'?',status:'Pending',rois:{},note:'',evidence:null});
  if(pos){focusXY=pos;crops();route(page)}
}
async function save(status) {
  if(busy)return;
  if(status==='Rejected'&&!eventData.note.trim())return message('Add a rejection reason in review notes.',true);
  busy=true;
  try {
    const saved=await api('save',{event:{...eventData,status},reason:eventData.note.trim()||status});
    const i=events.findIndex(e=>e.id===saved.id);
    if(i<0)events.push(saved);else events[i]=saved;
    events.sort((a,b)=>a.page-b.page||a.id.localeCompare(b.id));
    dirty=false;busy=false;
    const next=filtered().filter(e=>e.status==='Pending' && e.id!==saved.id);
    load(status==='Pending'?saved:next.find(e=>events.indexOf(e)>events.indexOf(saved))||next[0]||saved);
    message('Saved page '+saved.page+' · '+status);
  } catch(e) {message(e.message,true)} finally {busy=false}
}
function selectTool(bg) {
  background=bg;
  $('fluid').className=bg?'':'active';
  $('bg').className=bg?'active':'';
}
function repin(b) {
  if(!b || b===eventData.page)return;
  if(Object.keys(eventData.rois).length && !confirm('Change the measurement cycle and clear the four regions?'))return;
  page=b-2;
  change(e=>{e.page=b;e.rois={}});
}
async function start() {
  const state=await api('state');
  info=state.info;events=state.events;
  if(state.comparison){
    const link=document.createElement('a');
    link.href='/validation';link.target='_blank';link.rel='noopener';
    link.textContent='Compare workbook ↗';link.style.color='#9ce1d7';
    $('file').after(link);
  }
  $('file').textContent=info.file+' · '+info.pages+' pages · '+(state.calibration?'pH = '+state.calibration.slope+' × ratio + '+state.calibration.intercept:'pH off');
  $('overview').width=info.width;$('overview').height=info.height;
  $('scrub').max=$('jump').max=info.pages;
  for(const k of ['entry','travel'])$(k).innerHTML='<option value="U">Unknown</option><option value="Y">Yes</option><option value="N">No</option>';
  names.forEach((name,i)=>{
    const fig=document.createElement('figure');
    fig.innerHTML='<figcaption id="label'+i+'" style="color:'+colors[i]+'"></figcaption><canvas width="600" height="400" id="crop'+i+'"></canvas>';
    $('crops').append(fig);
    $('crop'+i).onclick=ev=>{
      if(+ev.currentTarget.dataset.ready!==eventData.page-2+i)return;
      const [x,y]=point(ev);
      if(!i){focusXY=[x,y];crops();route(page);return}
      const size=+$('size').value;
      if(!Number.isInteger(size)||size<2||size>20)return message('Choose 2–20 pixels.',true);
      const k=name.toLowerCase()+(background?'_bg':'');
      change(e=>{e.rois[k]=[Math.round(x-size/2),Math.round(y-size/2),size,size]});
    };
  });
  for(let i=0;i<5;i++)$('strip').insertAdjacentHTML('beforeend','<button id="thumb'+i+'"><canvas width="300" height="100"></canvas><span></span></button>');
  $('overview').onclick=ev=>{
    if(+$('overview').dataset.ready!==page)return;
    const xy=point(ev);
    if(ev.shiftKey)change(e=>e.evidence=[page,...xy]);
    else {focusXY=xy;crops();route(page)}
  };
  $('evidence').onclick=()=>route(eventData.evidence[0]);
  $('clear').onclick=()=>change(e=>e.evidence=null);
  for(const k of ['note','cells']) $(k).oninput=()=>{dirty=true};
  if(events.some(e=>e.track)){
    $('filter').options[2].textContent='Flagged';
    $('filter').options[2].value='Discrepancies';
    for(const key of ['Top','Bottom','Travel Y','Travel N','Travel U'])$('filter').add(new Option(key,key));
  }
  $('beforePoint').onclick=()=>seekSpot(-1);
  $('afterPoint').onclick=()=>seekSpot(1);
  $('fork').onclick=()=>route(eventData.track.reduce((a,b)=>Math.abs(a[1]-565)<Math.abs(b[1]-565)?a:b)[0]);
  $('overlay').onchange=()=>route(page);
  $('new').onclick=blank;
  $('filter').onchange=queue;
  $('undo').onclick=()=>{if(undo.length){eventData=undo.pop();dirty=true;refresh()}};
  $('reset').onclick=()=>change(e=>Object.assign(e,structuredClone(original)));
  $('fluid').onclick=()=>selectTool(false);
  $('bg').onclick=()=>selectTool(true);
  for(const k of fields)$(k).onchange=()=>change(e=>e[k]=$(k).value);
  for(const [id,d] of Object.entries({prev:-1,next:1,prev3:-3,next3:3}))$(id).onclick=()=>route(page+d);
  $('routeZoom').onchange=()=>route(page);
  $('home').onclick=()=>route(eventData.page-2);
  $('earlier').onclick=()=>repin(info.pairs[info.pairs.indexOf(eventData.page)-1]);
  $('later').onclick=()=>repin(info.pairs[info.pairs.indexOf(eventData.page)+1]);
  $('pin').onclick=()=>repin(cycle(page));
  $('jump').onchange=()=>route(+$('jump').value);
  $('scrub').oninput=()=>route(+$('scrub').value);
  $('zoom').onchange=$('gain').oninput=()=>{crops();route(page)};
  for(const [id,status] of Object.entries({save:'Reviewed',skip:'Skipped',draft:'Pending',reject:'Rejected'}))$(id).onclick=()=>save(status);
  $('export').onclick=async()=>{try{message('Saved records exported to '+(await api('export',{})).path)}catch(e){message(e.message,true)}};
  window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=''}};
  window.onkeydown=e=>{
    const routeControl=e.target===$('scrub')||e.target===$('overlay');
    if(!routeControl && ['INPUT','TEXTAREA','SELECT'].includes(e.target.tagName))return;
    if(e.key==='ArrowLeft'||e.key==='ArrowRight'){
      e.preventDefault();route(page+(e.key==='ArrowLeft'?-1:1)*(e.shiftKey?1:3));
    }
    if(!routeControl&&e.key==='Enter'&&!e.repeat&&(e.target.tagName!=='BUTTON'||e.shiftKey)){e.preventDefault();save('Reviewed')}
  };
  const requested=new URLSearchParams(location.search).get('track');
  const first=events.find(e=>e.id===requested)||events.find(e=>e.status==='Pending'&&e.lane==='Top')||events.find(e=>e.status==='Pending')||events[0];
  if(first)load(first);else blank();
}
window.onunhandledrejection=e=>message(e.reason.message,true);
start();
