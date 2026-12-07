(function(){
"use strict";
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
const audio=$("#audioEl"), playBtn=$("#playBtn"), seek=$("#seek"), timeLabel=$("#timeLabel"), volume=$("#volume"), ytWrap=$("#ytWrap");
let queue=[], index=-1, playing=false, position=0, mode="synth";
let ctx=null, master=null, timer=null, schedTimer=null, nextStepTime=0, step=0, startCtxTime=0;
let ytPlayer=null, ytReady=false, ytPending=null, playSeq=0;
let stallMs=0, lastProgressPos=-1;
const scales={major:[0,2,4,5,7,9,11,12],minor:[0,2,3,5,7,8,10,12]};
const fmt=s=>{s=Math.max(0,Math.floor(s));return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")};
const csrf=()=>{const m=document.cookie.match(/csrftoken=([^;]+)/);return m?m[1]:""};
function songFrom(el){const raw=el.dataset.songId||"";return{id:raw,localId:/^\d+$/.test(raw)?+raw:null,title:el.dataset.title,artist:el.dataset.artist,duration:+el.dataset.duration||210,bpm:+el.dataset.bpm||100,root:+el.dataset.root||57,scale:el.dataset.scale||"major",cover:el.dataset.cover||"c-violet",initials:el.dataset.initials||"W",audio:el.dataset.audio||"",youtube:el.dataset.youtube||"",thumb:el.dataset.thumb||""}}
function collect(container){const seen=new Set(),out=[];$$("[data-song-id]",container).forEach(el=>{const s=songFrom(el);if(!seen.has(s.id)){seen.add(s.id);out.push(s)}});return out}
function current(){return queue[index]}
/* ---------- YouTube embed player ---------- */
function loadYT(){if(window.YT&&window.YT.Player){createYT();return}if(document.getElementById("ytApi"))return;const sc=document.createElement("script");sc.id="ytApi";sc.src="https://www.youtube.com/iframe_api";document.head.appendChild(sc);window.onYouTubeIframeAPIReady=createYT}
function createYT(){if(ytPlayer)return;ytPlayer=new YT.Player("ytPlayer",{height:"200",width:"356",playerVars:{playsinline:1,rel:0},events:{onReady:()=>{ytReady=true;ytPlayer.setVolume(+volume.value);if(ytPending&&ytPending.seq===playSeq){const v=ytPending;ytPending=null;ytPlayer.loadVideoById({videoId:v.videoId,startSeconds:v.fromPos||0})}else{ytPending=null}},onStateChange:e=>{if(mode!=="yt")return;if(e.data===0)trackEnded();if(e.data===1){playing=true;updateUI()}if(e.data===2){playing=false;updateUI()}}}})}
function playYT(s,fromPos,seq){ytWrap.hidden=false;loadYT();if(ytReady&&ytPlayer){ytPlayer.loadVideoById({videoId:s.youtube,startSeconds:fromPos||0})}else{ytPending={videoId:s.youtube,fromPos:fromPos||0,seq:seq}}stopTimers();timer=setInterval(tick,500)}
/* ---------- Synth preview ---------- */
let graph=null;
const EQ_FREQS=[60,250,1000,4000,12000];
const audioSettings=(()=>{try{return JSON.parse(localStorage.getItem("waveAudio"))||{}}catch(e){return{}}})();
audioSettings.eq=audioSettings.eq||[0,0,0,0,0];
function saveAudioSettings(){try{localStorage.setItem("waveAudio",JSON.stringify(audioSettings))}catch(e){}}
function ensureCtx(){if(!ctx){ctx=new (window.AudioContext||window.webkitAudioContext)();master=ctx.createGain();const f=ctx.createBiquadFilter();f.type="lowpass";f.frequency.value=3200;master.connect(f);master.gain.value=(+volume.value/100)*0.45;try{const source=ctx.createMediaElementSource(audio);const analyser=ctx.createAnalyser();analyser.fftSize=2048;const filters=EQ_FREQS.map(fr=>{const b=ctx.createBiquadFilter();b.type="peaking";b.frequency.value=fr;b.Q.value=1;return b});const comp=ctx.createDynamicsCompressor();const out=ctx.createGain();let node=source;node.connect(analyser);node=analyser;filters.forEach(fl=>{node.connect(fl);node=fl});node.connect(comp);comp.connect(out);out.connect(ctx.destination);f.connect(filters[0]);graph={source,analyser,filters,comp,out};applyAudioSettings()}catch(e){f.connect(ctx.destination);graph=null}}if(ctx.state==="suspended")return ctx.resume();return Promise.resolve()}
function applyAudioSettings(){if(!graph)return;graph.filters.forEach((fl,i)=>fl.gain.value=audioSettings.eq[i]||0);if(audioSettings.normalize){graph.comp.threshold.value=-24;graph.comp.ratio.value=8;graph.comp.attack.value=0.003;graph.comp.release.value=0.25;graph.out.gain.value=1.35}else{graph.comp.threshold.value=0;graph.comp.ratio.value=1;graph.out.gain.value=1}}
let silenceMs=0;
function skipSilenceCheck(){if(!audioSettings.skipSilence||!graph||!playing||(mode!=="audio"&&mode!=="stream")||audio.readyState<3){silenceMs=0;return}const buf=new Uint8Array(graph.analyser.fftSize);graph.analyser.getByteTimeDomainData(buf);let sum=0;for(let i=0;i<buf.length;i++){const v=(buf[i]-128)/128;sum+=v*v}const rms=Math.sqrt(sum/buf.length);if(rms<0.006&&position>1){silenceMs+=250;if(silenceMs>=1500){audio.currentTime=Math.min(audio.currentTime+2,(audio.duration||position+2)-0.3);silenceMs=0}}else silenceMs=0}
function freq(midi){return 440*Math.pow(2,(midi-69)/12)}
function tone(midi,time,dur,type,gain){const o=ctx.createOscillator(),g=ctx.createGain();o.type=type;o.frequency.value=freq(midi);g.gain.setValueAtTime(0.0001,time);g.gain.exponentialRampToValueAtTime(gain,time+0.02);g.gain.exponentialRampToValueAtTime(0.0001,time+dur);o.connect(g);g.connect(master);o.start(time);o.stop(time+dur+0.05)}
function scheduleStep(st,time){const s=current();if(!s)return;const scale=scales[s.scale]||scales.major;const pat=[0,2,4,7,4,2,1,2];const deg=pat[st%8]+(Math.floor(st/16)%2?1:0);const note=s.root+12+scale[Math.min(deg,7)];const stepDur=60/s.bpm/2;tone(note,time,stepDur*0.92,"triangle",0.10);if(st%4===0)tone(s.root-12,time,stepDur*3.4,"sine",0.16);if(st%16===0){[0,2,4].forEach(d=>tone(s.root+scale[d],time,stepDur*14,"sine",0.028))}}
function startSynth(fromPos){ensureCtx();stopTimers();const s=current();step=0;nextStepTime=ctx.currentTime+0.06;startCtxTime=ctx.currentTime-fromPos;position=fromPos;const stepDur=60/s.bpm/2;schedTimer=setInterval(()=>{while(nextStepTime<ctx.currentTime+0.32){scheduleStep(step,nextStepTime);nextStepTime+=stepDur;step++}},90);timer=setInterval(tick,250)}
function stopTimers(){if(timer)clearInterval(timer);if(schedTimer)clearInterval(schedTimer);timer=schedTimer=null}
function stopOthers(except){if(except!=="audio")audio.pause();if(except!=="yt"){ytPending=null;if(ytPlayer&&ytReady)ytPlayer.pauseVideo()}if(except==="yt"&&ctx&&ctx.state==="running")ctx.suspend();if(except!=="yt")ytWrap.hidden=true}
function tick(){const s=current();if(!s)return;if(mode==="yt"&&ytReady&&ytPlayer){position=ytPlayer.getCurrentTime()||0;const d=ytPlayer.getDuration();if(d>0)s.duration=Math.floor(d)}else if(mode==="audio"||mode==="stream"){position=audio.currentTime;if(isFinite(audio.duration)&&audio.duration>0)s.duration=Math.floor(audio.duration)}else{position=ctx?ctx.currentTime-startCtxTime:position}if(mode==="synth"&&position>=s.duration){trackEnded();return}if(s.duration>0)position=Math.min(position,s.duration);seek.value=Math.max(0,Math.min(100,position/s.duration*100));timeLabel.textContent=fmt(position)+" / "+fmt(s.duration);lyricsSync();skipSilenceCheck();if(mode==="stream"&&playing){if(audio.currentTime!==lastProgressPos){lastProgressPos=audio.currentTime;stallMs=0}else if(audio.readyState<3){stallMs+=250;if(stallMs>=12000){stallMs=0;fallbackEmbed(s,position,playSeq)}}}save()}
function updateUI(){const s=current();if(!s)return;$("#playerTitle").textContent=s.title;$("#playerArtist").textContent=s.artist+(mode==="stream"?" · YouTube Music":mode==="yt"?" · YouTube (embed)":mode==="audio"?" · MP3":"");const cover=$("#playerCover");cover.className="player-cover "+s.cover;cover.style.backgroundImage=s.thumb?`url("${s.thumb}")`:"";$("#playerInitials").textContent=s.thumb?"":s.initials;playBtn.innerHTML=playing?"&#10073;&#10073;":"&#9654;";document.body.classList.toggle("playing",playing);$$("[data-song-id]").forEach(el=>el.classList.toggle("playing",el.dataset.songId===String(s.id)&&playing));timeLabel.textContent=fmt(position)+" / "+fmt(s.duration);const likeBtn=$("#playerLike");const rowLike=document.querySelector('[data-like="'+s.id+'"]')||document.querySelector('[data-like-yt="'+s.youtube+'"]');const liked=rowLike&&rowLike.classList.contains("liked");likeBtn.classList.toggle("liked",!!liked);likeBtn.innerHTML=liked?"&#9829;":"&#9825;";if(!$("#queuePanel").hidden)renderQueue();if(!$("#lyricsPanel").hidden)maybeLoadLyrics()}
function playStream(s,fromPos,seq){mode="stream";stopOthers("audio");audio.dataset.seq=seq;audio.preload="auto";audio.src="/api/stream/"+s.youtube+"/";audio.volume=+volume.value/100;stallMs=0;lastProgressPos=-1;audio.addEventListener("canplay",async()=>{if(seq!==playSeq||!playing)return;if(fromPos){try{audio.currentTime=fromPos}catch(e){}}if(ctx&&ctx.state==="suspended"){try{await ctx.resume()}catch(e){}}audio.play().catch(err=>{if(seq!==playSeq||!playing)return;if(err&&err.name==="AbortError"){setTimeout(()=>{if(seq===playSeq&&playing)audio.play().catch(()=>{if(seq===playSeq)fallbackEmbed(s,fromPos,seq)})},250)}else fallbackEmbed(s,fromPos,seq)})},{once:true});timer=setInterval(tick,250)}
function fallbackEmbed(s,fromPos,seq){if(mode==="yt"||seq!==playSeq)return;mode="yt";stopOthers("yt");playYT(s,fromPos||0,seq);updateUI()}
let sleepTimer=null,sleepAtEnd=false,playbackRate=+(audioSettings.speed||1);
function trackEnded(){if(sleepAtEnd){sleepAtEnd=false;const sel=$("#sleepSelect");if(sel)sel.value="0";pause();return}next()}
function applyRate(){try{audio.playbackRate=playbackRate;audio.preservesPitch=true}catch(e){}if(ytPlayer&&ytReady){try{ytPlayer.setPlaybackRate(playbackRate)}catch(e){}}}
function playSong(i,fromPos=0){index=i;const s=current();if(!s)return;const seq=++playSeq;position=fromPos;playing=true;stopTimers();ensureCtx();if(s.audio){mode="audio";stopOthers("audio");audio.dataset.seq=seq;audio.preload="auto";audio.src=s.audio;audio.volume=+volume.value/100;audio.addEventListener("canplay",async()=>{if(seq!==playSeq||!playing)return;if(fromPos){try{audio.currentTime=fromPos}catch(e){}}if(ctx&&ctx.state==="suspended"){try{await ctx.resume()}catch(e){}}audio.play().catch(err=>{if(err&&err.name==="AbortError"&&seq===playSeq&&playing)setTimeout(()=>{if(seq===playSeq&&playing)audio.play().catch(()=>{})},250)})},{once:true});timer=setInterval(tick,250)}else if(s.youtube){playStream(s,fromPos,seq)}else{mode="synth";stopOthers("synth");startSynth(fromPos)}applyRate();updateUI();save()}
function pause(){playing=false;if(mode==="audio"||mode==="stream")audio.pause();else if(mode==="yt"&&ytPlayer&&ytReady)ytPlayer.pauseVideo();else if(ctx)ctx.suspend();stopTimers();updateUI();save()}
async function resume(){if(!current()){const first=$("[data-song-id]");if(first){queue=collect(document);index=0}else return}playing=true;ensureCtx();stallMs=0;lastProgressPos=-1;if(mode==="audio"||mode==="stream"){const s=current();if(!audio.src&&s){audio.src=s.audio||("/api/stream/"+s.youtube+"/");audio.preload="auto";const pos=position;audio.addEventListener("loadedmetadata",()=>{if(pos){try{audio.currentTime=pos}catch(e){}}},{once:true})}if(ctx&&ctx.state==="suspended"){try{await ctx.resume()}catch(e){}}const doPlay=()=>{audio.play().catch(err=>{if(err&&err.name==="AbortError"&&playing)setTimeout(()=>{if(playing)audio.play().catch(()=>{})},250)})};if(audio.readyState>=2)doPlay();else audio.addEventListener("canplay",()=>{if(playing)doPlay()},{once:true});timer=setInterval(tick,250)}else if(mode==="yt"){playYT(current(),position,playSeq)}else{ensureCtx();startSynth(position)}updateUI()}
let radioLoading=false;
async function next(){if(index<queue.length-1){playSong(index+1);return}const s=current();if(s&&s.youtube&&!radioLoading){radioLoading=true;try{const res=await fetch("/api/radio/"+s.youtube+"/");const d=await res.json();const have=new Set(queue.map(q=>q.youtube));(d.tracks||[]).forEach(t=>{if(!have.has(t.video_id))queue.push({id:"yt-"+t.video_id,localId:null,title:t.title,artist:t.artist,duration:t.duration_seconds||210,bpm:100,root:57,scale:"major",cover:"c-violet",initials:(t.title||"W")[0],audio:"",youtube:t.video_id,thumb:t.thumbnail||""})})}catch(e){}radioLoading=false;if(index<queue.length-1){playSong(index+1);return}}pause()}
function prev(){if(position>4){playSong(index,0)}else if(index>0)playSong(index-1);else playSong(index,0)}
function save(){try{localStorage.setItem("wavePlayer",JSON.stringify({queue,index,position}))}catch(e){}}
function restore(){try{const d=JSON.parse(localStorage.getItem("wavePlayer"));if(d&&d.queue&&d.queue.length){queue=d.queue;index=d.index;position=d.position||0;const s=current();mode=s&&s.audio?"audio":s&&s.youtube?"stream":"synth";updateUI()}}catch(e){}}
document.addEventListener("click",e=>{
  const playEl=e.target.closest("[data-play]");
  if(playEl){const holder=playEl.closest("[data-song-id]");const container=playEl.closest("[data-queue]")||document;queue=collect(container);const id=holder.dataset.songId;const i=queue.findIndex(s=>String(s.id)===id);if(current()&&String(current().id)===id&&playing){pause()}else if(current()&&String(current().id)===id){resume()}else playSong(i);return}
  const all=e.target.closest("[data-play-all]");
  if(all){const c=document.getElementById(all.dataset.target);queue=collect(c||document);if(queue.length)playSong(0);return}
  const sh=e.target.closest("[data-shuffle]");
  if(sh){const c=document.getElementById(sh.dataset.target);queue=collect(c||document);for(let i=queue.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[queue[i],queue[j]]=[queue[j],queue[i]]}if(queue.length)playSong(0);return}
  const qNext=e.target.closest("[data-queue-next]");
  if(qNext){const holder=qNext.closest("[data-song-id]");if(holder){const s=songFrom(holder);if(index<0){queue=[s];index=0}else queue.splice(index+1,0,s);warm(s.youtube);save();if(!$("#queuePanel").hidden)renderQueue();qNext.textContent="Queued next ✓";const det=qNext.closest("details");setTimeout(()=>{qNext.textContent="Play next";if(det)det.removeAttribute("open")},700)}return}
  const qAdd=e.target.closest("[data-queue-add]");
  if(qAdd){const holder=qAdd.closest("[data-song-id]");if(holder){const s=songFrom(holder);queue.push(s);if(index<0)index=0;warm(s.youtube);save();if(!$("#queuePanel").hidden)renderQueue();qAdd.textContent="Added ✓";const det=qAdd.closest("details");setTimeout(()=>{qAdd.textContent="Add to queue";if(det)det.removeAttribute("open")},700)}return}
  const like=e.target.closest("[data-like]");
  if(like){toggleLike(+like.dataset.like);return}
  const likeYt=e.target.closest("[data-like-yt]");
  if(likeYt){toggleLikeYt({video_id:likeYt.dataset.likeYt,title:likeYt.dataset.title,artist:likeYt.dataset.artist,duration_text:likeYt.dataset.durationText,thumbnail:likeYt.dataset.thumb});return}
});
async function toggleLikeYt(data){const res=await fetch("/api/like/yt/",{method:"POST",headers:{"X-CSRFToken":csrf(),"Content-Type":"application/json","X-Requested-With":"fetch"},body:JSON.stringify(data)});if(!res.ok||!(res.headers.get("content-type")||"").includes("json")){location.href="/login/?next="+encodeURIComponent(location.pathname);return}const d=await res.json();$$('[data-like-yt="'+data.video_id+'"]').forEach(b=>{b.classList.toggle("liked",d.liked);b.innerHTML=d.liked?"&#9829;":"&#9825;"});updateUI()}
async function toggleLike(id){const res=await fetch("/like/"+id+"/",{method:"POST",headers:{"X-CSRFToken":csrf(),"X-Requested-With":"fetch"}});if(!res.ok||!(res.headers.get("content-type")||"").includes("json")){location.href="/login/?next="+encodeURIComponent(location.pathname);return}const d=await res.json();$$('[data-like="'+id+'"]').forEach(b=>{b.classList.toggle("liked",d.liked);b.innerHTML=d.liked?"&#9829;":"&#9825;"});updateUI()}
playBtn.addEventListener("click",()=>playing?pause():resume());
$("#nextBtn").addEventListener("click",next);
$("#prevBtn").addEventListener("click",prev);
$("#playerLike").addEventListener("click",()=>{const s=current();if(!s)return;if(s.localId)toggleLike(s.localId);else if(s.youtube)toggleLikeYt({video_id:s.youtube,title:s.title,artist:s.artist,duration_text:fmt(s.duration),thumbnail:s.thumb})});
$("#ytClose").addEventListener("click",()=>{ytWrap.hidden=true});
seek.addEventListener("input",()=>{const s=current();if(!s)return;position=+seek.value/100*s.duration;if(mode==="audio"||mode==="stream")audio.currentTime=position;else if(mode==="yt"&&ytPlayer&&ytReady)ytPlayer.seekTo(position,true);else if(ctx&&playing)startCtxTime=ctx.currentTime-position;timeLabel.textContent=fmt(position)+" / "+fmt(s.duration)});
volume.addEventListener("input",()=>{audio.volume=+volume.value/100;if(master)master.gain.value=(+volume.value/100)*0.45;if(ytPlayer&&ytReady)ytPlayer.setVolume(+volume.value)});
audio.addEventListener("ended",trackEnded);
audio.addEventListener("error",()=>{const s=current();if(mode==="stream"&&s&&s.youtube&&+audio.dataset.seq===playSeq)fallbackEmbed(s,position,playSeq)});
/* ---------- Panels: lyrics, queue, options, audio (Metrolist-style) ---------- */
const PANELS=["lyricsPanel","queuePanel","morePanel","audioPanel"];
function togglePanel(id){PANELS.forEach(pid=>{const el=document.getElementById(pid);el.hidden=pid!==id?!el.hidden||true:el.hidden});const el=document.getElementById(id);const open=el.hidden;PANELS.forEach(pid=>document.getElementById(pid).hidden=true);el.hidden=!open;$("#lyricsBtn").classList.toggle("active",!$("#lyricsPanel").hidden);$("#queueBtn").classList.toggle("active",!$("#queuePanel").hidden);if(id==="lyricsPanel"&&!el.hidden)maybeLoadLyrics();if(id==="queuePanel"&&!el.hidden)renderQueue()}
$("#lyricsBtn").addEventListener("click",()=>togglePanel("lyricsPanel"));
$("#queueBtn").addEventListener("click",()=>togglePanel("queuePanel"));
$("#moreBtn").addEventListener("click",()=>togglePanel("morePanel"));
$("#audioBtn").addEventListener("click",()=>togglePanel("audioPanel"));
$$("[data-close-panel]").forEach(b=>b.addEventListener("click",()=>togglePanel(b.dataset.closePanel)));
/* Queue */
function renderQueue(){const list=$("#queueList");$("#queueCount").textContent=queue.length?queue.length+" tracks":"";if(!queue.length){list.innerHTML='<p class="muted">Nothing queued yet. Press play on any track.</p>';return}list.innerHTML=queue.map((s,i)=>'<div class="queue-row'+(i===index?" current":"")+'" draggable="true" data-qindex="'+i+'">'+(s.thumb?'<img src="'+s.thumb+'" alt="">':'<span class="q-cover '+s.cover+'">'+s.initials+"</span>")+'<div class="q-meta"><span class="q-title">'+s.title+"</span><span>"+s.artist+" · "+fmt(s.duration)+'</span></div><button class="q-remove" data-qremove="'+i+'" aria-label="Remove from queue">&times;</button></div>').join("")}
$("#queueList").addEventListener("click",e=>{const rm=e.target.closest("[data-qremove]");if(rm){const i=+rm.dataset.qremove;queue.splice(i,1);if(i<index)index--;if(i===index){if(queue.length)playSong(Math.min(index,queue.length-1));else{index=-1;pause()}}save();renderQueue();return}const row=e.target.closest("[data-qindex]");if(row)playSong(+row.dataset.qindex)});
let dragFrom=null;
$("#queueList").addEventListener("dragstart",e=>{const row=e.target.closest("[data-qindex]");if(row)dragFrom=+row.dataset.qindex});
$("#queueList").addEventListener("dragover",e=>{e.preventDefault();const row=e.target.closest("[data-qindex]");$$(".queue-row").forEach(r=>r.classList.remove("drag-over"));if(row)row.classList.add("drag-over")});
$("#queueList").addEventListener("drop",e=>{e.preventDefault();const row=e.target.closest("[data-qindex]");if(!row||dragFrom===null)return;const to=+row.dataset.qindex;const cur=current();const moved=queue.splice(dragFrom,1)[0];queue.splice(to,0,moved);index=queue.indexOf(cur);dragFrom=null;save();renderQueue()});
/* Lyrics */
let lyricsFor=null,lyricsLines=[],lyricsActive=-1;
async function maybeLoadLyrics(){const s=current();const body=$("#lyricsBody");if(!s){body.innerHTML='<p class="muted">Play a song to see its lyrics.</p>';return}if(lyricsFor===String(s.id))return;lyricsFor=String(s.id);lyricsLines=[];lyricsActive=-1;$("#lyricsTitle").textContent=s.title;$("#lyricsSource").textContent="";body.innerHTML='<p class="muted">Loading lyrics…</p>';try{const url="/api/lyrics/"+encodeURIComponent(s.youtube||"local")+"/?title="+encodeURIComponent(s.title)+"&artist="+encodeURIComponent(s.artist)+"&duration="+Math.round(s.duration||0);const res=await fetch(url);const d=await res.json();if(lyricsFor!==String(s.id))return;$("#lyricsSource").textContent=d.source?("via "+d.source):"";if(d.synced&&d.synced.length){lyricsLines=d.synced;body.innerHTML=d.synced.map((l,i)=>'<p class="lyr-line" data-t="'+l.t+'" data-li="'+i+'">'+(l.text||"♪")+"</p>").join("")}else if(d.plain){body.innerHTML='<div class="lyr-plain"></div>';body.querySelector(".lyr-plain").textContent=d.plain}else{body.innerHTML='<p class="muted">No lyrics found for this track.</p>'}}catch(e){body.innerHTML='<p class="muted">Lyrics unavailable right now.</p>'}}
function lyricsSync(){if($("#lyricsPanel").hidden||!lyricsLines.length)return;let lo=0,hi=lyricsLines.length-1,ans=-1;while(lo<=hi){const mid=(lo+hi)>>1;if(lyricsLines[mid].t<=position){ans=mid;lo=mid+1}else hi=mid-1}if(ans!==lyricsActive){lyricsActive=ans;$$(".lyr-line").forEach((el,i)=>el.classList.toggle("active",i===ans));const el=$('.lyr-line[data-li="'+ans+'"]');if(el)el.scrollIntoView({block:"center",behavior:"smooth"})}}
$("#lyricsBody").addEventListener("click",e=>{const line=e.target.closest(".lyr-line");if(!line)return;const t=+line.dataset.t;position=t;if(mode==="audio"||mode==="stream")audio.currentTime=t;else if(mode==="yt"&&ytPlayer&&ytReady)ytPlayer.seekTo(t,true);else if(ctx&&playing)startCtxTime=ctx.currentTime-t;lyricsSync()});
/* Sleep + speed + download + watch */
$("#sleepSelect").addEventListener("change",e=>{const v=e.target.value;if(sleepTimer)clearTimeout(sleepTimer);sleepTimer=null;sleepAtEnd=false;if(v==="end"){sleepAtEnd=true}else if(+v>0){sleepTimer=setTimeout(()=>{pause();e.target.value="0"},+v*60000)}});
$("#speedSelect").value=String(playbackRate);
$("#speedSelect").addEventListener("change",e=>{playbackRate=+e.target.value;audioSettings.speed=playbackRate;saveAudioSettings();applyRate()});
$("#downloadBtn").addEventListener("click",()=>{const s=current();if(!s)return;if(s.audio){const a=document.createElement("a");a.href=s.audio;a.download="";a.click()}else if(s.youtube){window.open("/api/download/"+s.youtube+"/?title="+encodeURIComponent(s.title),"_blank")}});
$("#watchBtn").addEventListener("click",()=>{const s=current();if(!s||!s.youtube)return;if(mode==="yt"){playSong(index,position)}else{fallbackEmbed(s,position,playSeq)}});
/* Theme + accent */
function applyTheme(){const th=document.documentElement.dataset.theme||"dark";$("#themeSelect").value=th;const ac=getComputedStyle(document.documentElement).getPropertyValue("--accent").trim();$$(".accent-dot").forEach(d=>d.classList.toggle("active",d.dataset.accent.toLowerCase()===ac.toLowerCase()))}
$("#themeSelect").addEventListener("change",e=>{document.documentElement.dataset.theme=e.target.value;try{localStorage.setItem("waveTheme",e.target.value)}catch(err){}});
$$(".accent-dot").forEach(d=>d.addEventListener("click",()=>{document.documentElement.style.setProperty("--accent",d.dataset.accent);try{localStorage.setItem("waveAccent",d.dataset.accent)}catch(err){}applyTheme()}));
/* EQ + effects */
const EQ_PRESETS={flat:[0,0,0,0,0],bass:[7,5,0,-1,-2],treble:[-2,-1,0,4,7],vocal:[-3,-1,4,3,-1],electronic:[6,3,-1,3,5]};
$("#eqSliders").innerHTML=EQ_FREQS.map((f,i)=>'<div class="eq-band"><label>'+(f>=1000?(f/1000)+"k":f)+" Hz</label><input type=\"range\" min=\"-12\" max=\"12\" step=\"1\" value=\""+(audioSettings.eq[i]||0)+'" data-eq="'+i+'"><output>'+(audioSettings.eq[i]||0)+' dB</output></div>').join("");
$$("[data-eq]").forEach(sl=>sl.addEventListener("input",()=>{audioSettings.eq[+sl.dataset.eq]=+sl.value;sl.nextElementSibling.textContent=sl.value+" dB";saveAudioSettings();ensureCtx();applyAudioSettings()}));
$$(".eq-preset").forEach(b=>b.addEventListener("click",()=>{audioSettings.eq=[...EQ_PRESETS[b.dataset.preset]];saveAudioSettings();$$("[data-eq]").forEach((sl,i)=>{sl.value=audioSettings.eq[i];sl.nextElementSibling.textContent=audioSettings.eq[i]+" dB"});ensureCtx();applyAudioSettings()}));
$("#normalizeToggle").checked=!!audioSettings.normalize;
$("#normalizeToggle").addEventListener("change",e=>{audioSettings.normalize=e.target.checked;saveAudioSettings();ensureCtx();applyAudioSettings()});
$("#skipSilenceToggle").checked=!!audioSettings.skipSilence;
$("#skipSilenceToggle").addEventListener("change",e=>{audioSettings.skipSilence=e.target.checked;saveAudioSettings();ensureCtx()});
applyTheme();
restore();
window.__waveReady=true;
(window.__wavePending||[]).forEach(el=>{el.classList.remove("pending-play");el.click()});
const warmed=new Set();
function warm(vid){if(!vid||warmed.has(vid))return;warmed.add(vid);fetch("/api/stream/"+vid+"/?warm=1").catch(()=>{})}
$$("[data-youtube]").slice(0,3).forEach(el=>warm(el.dataset.youtube));
document.addEventListener("pointerover",e=>{const row=e.target.closest("[data-song-id]");if(row&&row.dataset.youtube)warm(row.dataset.youtube)});
const _playSong=playSong;
playSong=function(i,fromPos=0){_playSong(i,fromPos);const nxt=queue[index+1];if(nxt&&nxt.youtube)warm(nxt.youtube)};
})();
