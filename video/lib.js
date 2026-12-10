const W=1920,H=1080;
const cv=document.getElementById('c');cv.width=W;cv.height=H;
const g=cv.getContext('2d');
const C={bg0:'#060A16',ink:'#F3F6FF',mute:'#93A0C2',dim:'#56628A',blue:'#4DA3FF',cyan:'#38E1FF',tracked:'#7F9CC9',amber:'#FFB020',red:'#FF4466',green:'#3DDC97',violet:'#B48CFF',card:'#0F1833',card2:'#16224A',stroke:'rgba(255,255,255,0.11)'};
const clamp=(x,a=0,b=1)=>Math.min(b,Math.max(a,x));
const lerp=(a,b,t)=>a+(b-a)*t;
const eo=t=>1-Math.pow(1-clamp(t),3);
const eio=t=>{t=clamp(t);return t<.5?4*t*t*t:1-Math.pow(-2*t+2,3)/2};
const eob=t=>{t=clamp(t);const c1=1.4,c3=c1+1;return 1+c3*Math.pow(t-1,3)+c1*Math.pow(t-1,2)};
const seg=(t,a,b)=>clamp((t-a)/(b-a));
const MONO='DejaVu Sans Mono';
function T(s,x,y,o={}){const {size=32,w=500,col=C.ink,al='left',a=1,font='Inter',base='alphabetic',ls=0}=o;g.save();g.globalAlpha*=a;g.font=`${w} ${size}px ${font}`;g.fillStyle=col;g.textAlign=al;g.textBaseline=base;if(ls)g.letterSpacing=ls+'px';g.fillText(s,x,y);g.restore();}
function tw(s,size,w=500,font='Inter'){g.save();g.font=`${w} ${size}px ${font}`;const m=g.measureText(s).width;g.restore();return m;}
function rr(x,y,w,h,r){g.beginPath();g.roundRect(x,y,w,h,r);}
function panel(x,y,w,h,o={}){const {fill=C.card,stroke=C.stroke,r=22,a=1,glow=null}=o;g.save();g.globalAlpha*=a;if(glow){g.shadowColor=glow;g.shadowBlur=36;}rr(x,y,w,h,r);g.fillStyle=fill;g.fill();g.shadowBlur=0;g.lineWidth=2;g.strokeStyle=stroke;g.stroke();g.restore();}
function chip(x,y,s,col,o={}){const {size=26,a=1,w=600,fill=null}=o;const wd=tw(s,size,w)+72;g.save();g.globalAlpha*=a;rr(x,y,wd,50,25);g.fillStyle=fill||'rgba(255,255,255,0.05)';g.fill();g.lineWidth=2;g.strokeStyle=col;g.stroke();g.beginPath();g.arc(x+24,y+25,7,0,7);g.fillStyle=col;g.fill();g.restore();T(s,x+42,y+34,{size,w,a});return wd;}
const BG=document.createElement('canvas');BG.width=W;BG.height=H;
(function(){const b=BG.getContext('2d');let gr=b.createLinearGradient(0,0,W,H);gr.addColorStop(0,'#060A16');gr.addColorStop(1,'#0C1330');b.fillStyle=gr;b.fillRect(0,0,W,H);
let r1=b.createRadialGradient(W*.84,H*.1,0,W*.84,H*.1,950);r1.addColorStop(0,'rgba(77,163,255,.17)');r1.addColorStop(1,'rgba(77,163,255,0)');b.fillStyle=r1;b.fillRect(0,0,W,H);
let r2=b.createRadialGradient(W*.08,H*.98,0,W*.08,H*.98,950);r2.addColorStop(0,'rgba(180,140,255,.13)');r2.addColorStop(1,'rgba(180,140,255,0)');b.fillStyle=r2;b.fillRect(0,0,W,H);
b.fillStyle='rgba(255,255,255,.05)';for(let x=48;x<W;x+=48)for(let y=48;y<H;y+=48)b.fillRect(x,y,2,2);})();
function caps(t,list){for(const [a,b,s] of list){if(t>=a&&t<=b){const al=Math.min(seg(t,a,a+.4),1-seg(t,b-.4,b));let size=38;let wd=tw(s,size,600)+90;if(wd>1760){size=34;wd=tw(s,size,600)+90;}const x=W/2-wd/2,y=938;g.save();g.globalAlpha=al;g.translate(0,(1-eo(seg(t,a,a+.4)))*14);rr(x,y,wd,86,43);g.fillStyle='rgba(6,10,24,.86)';g.fill();g.lineWidth=2;g.strokeStyle=C.stroke;g.stroke();T(s,W/2,y+55,{size,w:600,al:'center'});g.restore();}}}
function kicker(n,s,t){const a=eo(seg(t,.2,.8));T(String(n).padStart(2,'0'),110,96,{size:26,w:700,col:C.cyan,a,ls:2});T(s.toUpperCase(),160,96,{size:26,w:700,col:C.mute,a,ls:4});g.save();g.globalAlpha=a;g.fillStyle=C.cyan;g.fillRect(110,112,eo(seg(t,.2,1.0))*52,3);g.restore();}
function footer(){T('ava-relate-graph',110,1040,{size:20,w:600,col:C.dim,ls:1});T('Relate by Neo4j hackathon',W-110,1040,{size:20,w:600,col:C.dim,al:'right',ls:1});}
// ---------- 3D grid ----------
const GRID=DATA.grid, GR=GRID.rows, NI=GRID.nights.length;
const HITK={};GRID.hits.forEach(h=>HITK[h[0]+'|'+h[1]]=h[2]);
function rgb(hex){const n=parseInt(hex.slice(1),16);return [(n>>16)&255,(n>>8)&255,n&255];}
function shade(hex,k){const [r,gg,b]=rgb(hex);return `rgb(${Math.min(255,r*k|0)},${Math.min(255,gg*k|0)},${Math.min(255,b*k|0)})`;}
function makeCam(o){const {yaw,pitch,dist,f,cx,cy}=o;const tg=[5.5,4.5,2.2];const cyw=Math.cos(yaw),syw=Math.sin(yaw),cp=Math.cos(pitch),sp=Math.sin(pitch);
const P=p=>{const x=p[0]-tg[0],y=p[1]-tg[1],z=p[2]-tg[2];const x1=x*cyw-y*syw,y1=x*syw+y*cyw;const y2=y1*cp-z*sp,z2=y1*sp+z*cp;const d=dist+y2;const s=f/d;return [cx+x1*s,cy-z2*s,d];};
const y1=-dist*cp;P.cam=[-y1*0+(-dist*cp)*syw*-1*-1+tg[0]*0,0,0];
// camera world position
const cxw=(y1)*syw+tg[0], cyw2=(y1)*cyw+tg[1], czw=dist*sp+tg[2];P.cam=[cxw,cyw2,czw];return P;}
function barColor(r,n){if(r.closed_night!=null&&n>r.closed_night)return C.red;return r.tracked?C.tracked:C.amber;}
function drawGrid3D(o){const P=makeCam(o);const al=o.alpha==null?1:o.alpha;const prog=o.prog||(()=>1);const ra=o.rowAlpha||(()=>1);
g.save();g.globalAlpha*=al;
// floor
const fl=[[-.6,-.6,0],[NI-.4,-.6,0],[NI-.4,9.6,0],[-.6,9.6,0]].map(P);g.beginPath();fl.forEach((p,i)=>i?g.lineTo(p[0],p[1]):g.moveTo(p[0],p[1]));g.closePath();g.fillStyle='rgba(120,160,255,.06)';g.fill();g.lineWidth=2;g.strokeStyle='rgba(140,170,255,.28)';g.stroke();
g.lineWidth=1.2;g.strokeStyle='rgba(255,255,255,.07)';for(let i=0;i<=NI;i++){const a=P([i-.5,-.5,0]),b=P([i-.5,9.5,0]);g.beginPath();g.moveTo(a[0],a[1]);g.lineTo(b[0],b[1]);g.stroke();}
for(let j=0;j<=10;j++){const a=P([-.5,j-.5,0]),b=P([NI-.5,j-.5,0]);g.beginPath();g.moveTo(a[0],a[1]);g.lineTo(b[0],b[1]);g.stroke();}
// labels
if(o.labels!==false){for(let j=0;j<NI;j++){const p=P([j,-1.25,0]);T(String(j+1),p[0],p[1]+8,{size:o.ls||22,w:600,col:C.mute,al:'center'});}
const nl=P([5.5,-2.35,0]);T('night',nl[0],nl[1]+8,{size:(o.ls||22)+2,w:700,col:C.dim,al:'center',ls:3});
GR.forEach((r,i)=>{const p=P([-1.3,i,0]);const a=ra(i);const col=(o.hi&&o.hi(i))||C.ink;T(r.m,p[0],p[1]+8,{size:(o.ls||22)+2,w:700,col,al:'right',font:MONO,a:Math.max(.35,a)});});}
const bars=[];for(let i=0;i<GR.length;i++)for(let j=0;j<NI;j++){const k=HITK[GR[i].id+'|'+(j+1)];if(!k)continue;const pr=prog(i,j);if(pr<=0.01)continue;bars.push({i,j,h:k*0.52*pr,d:P([j,i,0])[2],k});}
bars.sort((a,b)=>b.d-a.d);
const L=[-.35,-.55,.76];
for(const b of bars){const r=GR[b.i];const col=barColor(r,b.j+1);const x0=b.j-.38,x1=b.j+.38,y0=b.i-.38,y1=b.i+.38,z=b.h;
const c=[[x0,y0,0],[x1,y0,0],[x1,y1,0],[x0,y1,0],[x0,y0,z],[x1,y0,z],[x1,y1,z],[x0,y1,z]];const pp=c.map(P);
const F=[[[4,5,6,7],[0,0,1]],[[0,1,5,4],[0,-1,0]],[[1,2,6,5],[1,0,0]],[[3,2,6,7],[0,1,0]],[[0,3,7,4],[-1,0,0]]];
const a=ra(b.i);g.save();g.globalAlpha*=a;
for(const [idx,n] of F){const fc=idx.reduce((s,q)=>[s[0]+c[q][0]/4,s[1]+c[q][1]/4,s[2]+c[q][2]/4],[0,0,0]);const v=[P.cam[0]-fc[0],P.cam[1]-fc[1],P.cam[2]-fc[2]];if(n[0]*v[0]+n[1]*v[1]+n[2]*v[2]<=0)continue;
const k=.46+.72*Math.max(0,n[0]*L[0]+n[1]*L[1]+n[2]*L[2]);g.beginPath();idx.forEach((q,m)=>m?g.lineTo(pp[q][0],pp[q][1]):g.moveTo(pp[q][0],pp[q][1]));g.closePath();g.fillStyle=shade(col,k);g.fill();g.lineWidth=1.3;g.strokeStyle='rgba(255,255,255,.2)';g.stroke();}
g.restore();}
g.restore();}
