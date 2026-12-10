const SC={};
const up=(t,a,d=24)=>{const e=eo(seg(t,a,a+.6));g.globalAlpha*=e;g.translate(0,(1-e)*d);};
const typed=(s,t,t0,cps)=>s.slice(0,Math.max(0,Math.min(s.length,Math.floor((t-t0)*cps))));
function win(x,y,w,h,title,t){panel(x,y,w,h,{fill:'#0A1126',r:24,stroke:'rgba(255,255,255,.14)'});g.save();rr(x,y,w,64,24);g.clip();g.fillStyle='rgba(255,255,255,.04)';g.fillRect(x,y,w,64);g.restore();[['#FF5F57',0],['#FEBC2E',1],['#28C840',2]].forEach(([c,i])=>{g.beginPath();g.arc(x+38+i*30,y+32,9,0,7);g.fillStyle=c;g.fill();});T(title,x+w/2,y+41,{size:22,w:600,col:C.mute,al:'center',font:MONO});}
function glowLine(a,b,col,p,lw=4){const x=lerp(a[0],b[0],p),y=lerp(a[1],b[1],p);g.save();g.shadowColor=col;g.shadowBlur=18;g.strokeStyle=col;g.lineWidth=lw;g.lineCap='round';g.beginPath();g.moveTo(a[0],a[1]);g.lineTo(x,y);g.stroke();g.restore();return [x,y];}
function arrowHead(a,b,col,s=16){const ang=Math.atan2(b[1]-a[1],b[0]-a[0]);g.save();g.fillStyle=col;g.translate(b[0],b[1]);g.rotate(ang);g.beginPath();g.moveTo(0,0);g.lineTo(-s,-s*.55);g.lineTo(-s,s*.55);g.closePath();g.fill();g.restore();}
function check(x,y,col,a){g.save();g.globalAlpha*=a;g.strokeStyle=col;g.lineWidth=4;g.lineCap='round';g.lineJoin='round';g.beginPath();g.moveTo(x-9,y);g.lineTo(x-2,y+8);g.lineTo(x+11,y-9);g.stroke();g.restore();}
const grad=(x0,x1,c0,c1)=>{const q=g.createLinearGradient(x0,0,x1,0);q.addColorStop(0,c0);q.addColorStop(1,c1);return q;};

// 1 TITLE
SC.title={dur:4.4,draw(t){
 drawGrid3D({yaw:-.66+t*.04,pitch:.56,dist:30,f:2150,cx:1500,cy:600,alpha:.7*eo(seg(t,0,1.2)),labels:false,prog:(i,j)=>eo(seg(t,.2+.05*j+.025*i,1.5+.05*j))});
 const v=g.createLinearGradient(0,0,1300,0);v.addColorStop(0,'rgba(6,10,22,.96)');v.addColorStop(.75,'rgba(6,10,22,.8)');v.addColorStop(1,'rgba(6,10,22,0)');g.fillStyle=v;g.fillRect(0,0,1300,H);
 g.save();up(t,.3);T('ava-relate-graph',106,470,{size:124,w:800,col:grad(106,1000,C.cyan,C.blue),ls:-2});g.restore();
 g.save();up(t,.8);T('A Relate graph of RISC-V verification runs',110,560,{size:44,w:500,col:C.ink});g.restore();
 g.save();up(t,1.1);T('so a coding agent can ask “is this the same bug?”',110,624,{size:44,w:500,col:C.mute});g.restore();
 g.save();up(t,1.6);const w1=chip(110,716,'Relate by Neo4j hackathon',C.cyan);chip(110+w1+20,716,'Context, Connected',C.violet);g.restore();
}};

// 2 AVA
SC.ava={dur:13,kick:[1,'What AVA does'],draw(t){
 g.save();up(t,.3);T('Same program. Two machines. One referee.',110,196,{size:60,w:800});g.restore();
 const cy=270,ch=430,PX=[110,710,1250],PW=[560,500,560];
 PX.forEach((x,i)=>{g.save();up(t,.6+.15*i,30);panel(x,cy,PW[i],ch,{fill:i==1?'#0C1430':C.card});T(['THE DESIGN','THE PROGRAM','THE REFERENCE'][i],x+34,cy+46,{size:22,w:700,col:C.mute,ls:3});T(['RTL core (Ibex)','one instruction at a time','Spike simulator'][i],x+34,cy+84,{size:28,w:700,col:i==1?C.cyan:C.ink});g.restore();});
 const prog=['addi x5, x0, 7','addi x6, x0, 3','add  x7, x5, x6','mul  x8, x7, x5','mulh x9, x8, x6','sw   x9, 0(x2)'];
 const ts=[2.2,3.1,4.0,4.9,6.0];const cur=ts.filter(q=>t>=q).length;const bad=t>=7.0;
 const rtl=['0x00000007','0x00000003','0x0000000A','0x00000046','0x80000000'],iss=['0x00000007','0x00000003','0x0000000A','0x00000046','0x00000000'];
 const regs=['x5','x6','x7','x8','x9'];
 const rowY=i=>cy+138+i*52;
 if(cur>0&&cur<=5&&!bad){const y=rowY(cur-1);g.save();g.shadowColor=C.cyan;g.shadowBlur=26;rr(PX[1]+16,y-34,PW[1]-32,48,14);g.fillStyle='rgba(56,225,255,.14)';g.fill();g.restore();}
 if(bad){const y=rowY(4);g.save();g.shadowColor=C.red;g.shadowBlur=30*(.6+.4*Math.sin(t*9));rr(PX[1]+16,y-34,PW[1]-32,48,14);g.fillStyle='rgba(255,68,102,.2)';g.fill();g.restore();}
 prog.forEach((s,i)=>{const a=eo(seg(t,1.3+.12*i,1.8+.12*i));const dim=bad&&i>4?.35:1;T(s,PX[1]+40,rowY(i),{size:27,w:500,font:MONO,col:(bad&&i==4)?C.red:C.ink,a:a*dim});});
 for(let i=0;i<5;i++){const reached=t>=ts[i];if(!reached)continue;const a=eo(seg(t,ts[i],ts[i]+.35));const last=i==4;
  T(regs[i]+' = '+rtl[i],PX[0]+34,rowY(i),{size:27,font:MONO,col:last?C.red:C.ink,a});T(regs[i]+' = '+iss[i],PX[2]+34,rowY(i),{size:27,font:MONO,col:last?C.green:C.ink,a});
  if(!last){check(PX[1]+PW[1]-44,rowY(i)-9,C.green,a);} }
 if(bad){const a=eo(seg(t,7.0,7.4));g.save();g.globalAlpha*=a;g.translate(0,(1-a)*10);panel(1330,64,480,60,{fill:'rgba(255,68,102,.16)',stroke:C.red,r:30});T('FIRST DIFFERENCE',1570,103,{size:25,w:800,col:C.red,al:'center',ls:3});g.restore();}
 if(t>=8.1){g.save();up(t,8.1,16);const s='RTL  xor  ISS  =  0x80000000';const w=tw(s,28,700,MONO)+64;chip(W/2-w/2,cy+ch+22,s,C.violet,{size:28,w:700,fill:'rgba(180,140,255,.1)'});g.restore();}
 if(t>=9.3){g.save();up(t,9.3,26);panel(470,cy+ch+92,980,128,{fill:'#0A1126',stroke:'rgba(255,255,255,.16)',r:20});T('bug_report.json',500,cy+ch+126,{size:19,w:700,col:C.mute,ls:2});T('"type": "REGMISMATCH",  "field": "rd_val",  "instr": "mulh",',500,cy+ch+164,{size:24,font:MONO,col:C.ink});T('"rtl": "0x80000000",  "iss": "0x00000000"',500,cy+ch+198,{size:24,font:MONO,col:C.ink});g.restore();}
 caps(t,[[.9,4.9,'A chip is designed in code long before it is built.'],[5.0,8.0,'AVA runs one program on the design and a trusted reference, step by step.'],[8.2,12.9,'It stops at the first difference and writes a bug report.']]);
}};

// 3 PILE
SC.pile={dur:8,kick:[2,'Then it runs every night'],draw(t){
 g.save();up(t,.3);T('Nightly runs pile up.',110,196,{size:60,w:800});g.restore();
 const gx=190,gy=250,pt=30;
 for(let n=0;n<12;n++){const a0=.5+n*.22;T(String(n+1),gx-26,gy+n*pt+20,{size:18,w:600,col:C.dim,al:'right',a:eo(seg(t,a0,a0+.3))});
  for(let r=0;r<32;r++){const s0=a0+r*.006;const e=eob(seg(t,s0,s0+.45));if(e<=0)continue;const x=gx+r*pt,y=gy+n*pt;g.save();g.globalAlpha*=clamp(e);g.translate(x+11,y+11);g.scale(e,e);rr(-11,-11,22,22,6);g.fillStyle=`rgba(77,163,255,${(.5+.3*Math.sin(r*.35-n*.25-t*2.2)).toFixed(3)})`;g.fill();g.restore();}}
 T('night',gx-26,gy-14,{size:18,w:700,col:C.dim,al:'right',ls:2,a:eo(seg(t,.6,1))});T('one square = one run, compared by AVA’s own comparator',gx,gy+12*pt+34,{size:22,w:500,col:C.mute,a:eo(seg(t,3.4,4))});
 const S=[[384,'nightly runs',C.blue,1.0],[312,'mismatches',C.red,1.7],[10,'distinct bugs',C.amber,2.4]];
 S.forEach(([n,l,c,t0],i)=>{const x=1290,y=330+i*185;g.save();up(t,t0);const v=Math.round(n*eo(seg(t,t0,t0+1.4)));T(String(v),x,y,{size:128,w:800,col:c});T(l,x+tw(String(n),128,800)+26,y-10,{size:36,w:600,col:C.mute});g.restore();});
 const Q=['Same bug as Monday?','Does it have an issue?','Did last night’s fix work?','Which instructions never ran?'];
 Q.forEach((q,i)=>{g.save();up(t,4.2+i*.5,18);chip(110+(i%2)*520,706+Math.floor(i/2)*72,q,C.violet,{size:28});g.restore();});
 g.save();up(t,6.3);T('No single report can answer these.',110,880,{size:40,w:700,col:C.ink});g.restore();
}};

// 4 GRAPH
SC.graph={dur:15,kick:[2,'What the graph holds'],draw(t){
 const NW=220,NH=92;
 g.save();up(t,.3);T('One bug, everything connected.',110,196,{size:60,w:800});g.restore();
 const N={run:{x:190,y:380,t:.4,c:C.blue,a:'Run',b:'n12-muldiv-c6'},rep:{x:580,y:380,t:1.2,c:C.blue,a:'Report',b:'bug_report.json'},mis:{x:970,y:380,t:2.0,c:C.blue,a:'Mismatch',b:'rd_val differs'},sig:{x:1360,y:380,t:2.8,c:C.cyan,a:'Signature',b:'144eab4d956a'},ins:{x:1750,y:380,t:3.6,c:C.tracked,a:'Instruction',b:'mulh'},fp:{x:970,y:610,t:4.4,c:C.violet,a:'Fingerprint',b:'0x80000000'},iss:{x:1360,y:820,t:6.2,c:C.green,a:'Issue',b:'core#6 · closed'},pr:{x:1750,y:820,t:7.2,c:C.green,a:'PR',b:'core#106 · merged'},com:{x:970,y:820,t:7.8,c:C.green,a:'Commit',b:'1 commit'}};
 const E=[['run','rep','HAS_REPORT',1.2],['rep','mis','FOUND',2.0],['mis','sig','INSTANCE_OF',2.8],['sig','ins','ON',3.6],['mis','fp','HAS_FINGERPRINT',4.4],['fp','sig','REFINES',5.0],['sig','iss','TRACKED_BY',6.2],['pr','iss','CLOSES',7.2],['com','iss','REFERENCES',7.8]];
 const cut=(c,d,w,h)=>{const k=Math.min(Math.abs(d[0])>1e-6?(w/2)/Math.abs(d[0]):1e9,Math.abs(d[1])>1e-6?(h/2)/Math.abs(d[1]):1e9);return [c.x+d[0]*k,c.y+d[1]*k];};
 const pts={};
 E.forEach(([a,b,l,t0])=>{const A=N[a],B=N[b];const d=[B.x-A.x,B.y-A.y];const L=Math.hypot(d[0],d[1]);const u=[d[0]/L,d[1]/L];const p0=cut(A,u,NW+14,NH+14),p1=cut(B,[-u[0],-u[1]],NW+14,NH+14);pts[a+b]=[p0,p1];});
 const hiA=seg(t,9.4,10)-seg(t,12.1,12.6),hiB=seg(t,12.6,13.2);
 E.forEach(([a,b,l,t0],i)=>{const [p0,p1]=pts[a+b];const p=eio(seg(t,t0,t0+.7));if(p<=0)return;let col='rgba(147,160,194,.75)';let lw=3;if(a=='mis'&&b=='sig'&&hiA>0){col=C.cyan;lw=5;}if(['sig','iss','pr'].includes(a)&&(b=='iss')&&hiB>0&&(a!='pr')){col=C.red;lw=5;}
  if(col.startsWith('#')){glowLine(p0,p1,col,p,lw);}else{g.save();g.strokeStyle=col;g.lineWidth=lw;g.lineCap='round';g.beginPath();g.moveTo(p0[0],p0[1]);g.lineTo(lerp(p0[0],p1[0],p),lerp(p0[1],p1[1],p));g.stroke();g.restore();}
  if(p>=1){arrowHead(p0,p1,col.startsWith('#')?col:'rgba(147,160,194,.95)');const mx=(p0[0]+p1[0])/2,my=(p0[1]+p1[1])/2;const a2=eo(seg(t,t0+.7,t0+1.1));const w=tw(l,17,700,MONO)+20;g.save();g.globalAlpha*=a2;rr(mx-w/2,my-16,w,32,16);g.fillStyle='#0B1230';g.fill();g.strokeStyle=C.stroke;g.lineWidth=1.5;g.stroke();T(l,mx,my+6,{size:17,w:700,font:MONO,col:C.mute,al:'center'});g.restore();}});
 for(const k in N){const n=N[k];const e=eob(seg(t,n.t,n.t+.55));if(e<=0)continue;g.save();g.globalAlpha*=clamp(e);g.translate(n.x,n.y);g.scale(.85+.15*e,.85+.15*e);panel(-NW/2,-NH/2,NW,NH,{fill:'#0F1833',stroke:n.c,r:22,glow:k=='sig'?n.c:null});T(n.a,0,-6,{size:28,w:800,al:'center',col:C.ink});T(n.b,0,26,{size:19,font:MONO,col:n.c,al:'center'});g.restore();}
 const dot=(a,b,ph,col)=>{const [p0,p1]=pts[a+b];const x=lerp(p0[0],p1[0],ph),y=lerp(p0[1],p1[1],ph);g.save();g.shadowColor=col;g.shadowBlur=26;g.fillStyle=col;g.beginPath();g.arc(x,y,9,0,7);g.fill();g.restore();};
 if(hiA>0){g.save();g.globalAlpha*=hiA;dot('mis','sig',(t*1.1)%1,C.cyan);g.restore();g.save();up(t,9.5,14);g.globalAlpha*=hiA;T('same signature = same bug',1165,288,{size:30,w:800,col:C.cyan,al:'center'});g.restore();}
 if(hiB>0){g.save();g.globalAlpha*=hiB;dot('sig','iss',(t*.9)%1,C.red);g.restore();g.save();up(t,12.7,16);panel(1420,560,410,140,{fill:'rgba(255,68,102,.1)',stroke:C.red,r:22});T('issue closed after night 5',1448,618,{size:28,w:700,col:C.ink});T('bug seen again on night 10',1448,666,{size:28,w:800,col:C.red});g.restore();}
 caps(t,[[.7,5.1,'Every run, report, mismatch, issue, PR and commit is a node in one Relate graph.'],[5.2,9.3,'Mismatches with one root cause share a signature, so “same bug?” is one hop.'],[9.6,15,'The signature also links to its issue and the PR that closed it.']]);
}};

// 5 GRID
SC.grid={dur:17,kick:[3,'The whole campaign'],draw(t){
 const wB=seg(t,6.4,7.2)-seg(t,10.6,11.3),wC=seg(t,11.0,11.8)-seg(t,14.6,15.3);
 const ra=i=>{const r=GR[i];const d1=wB*(r.tracked?1:0),d2=wC*(r.reopened?0:1);return 1-.8*Math.max(d1,d2);};
 const hi=i=>{const r=GR[i];if(wB>.5&&!r.tracked)return C.amber;if(wC>.5&&r.reopened)return C.red;return C.ink;};
 const yaw=-.5+.26*Math.sin(t*.32)+.10*eio(seg(t,5,17));
 drawGrid3D({yaw,pitch:.5,dist:30,f:2200,cx:1300,cy:455,rowAlpha:ra,hi,ls:21,prog:(i,j)=>eo(seg(t,.7+.3*j+.03*i,1.7+.3*j+.03*i))});
 g.save();up(t,.3);T('12 nights. 10 bugs. One picture.',110,196,{size:54,w:800});g.restore();
 const stat=(a,b,num,lab,col,sub)=>{const al=Math.min(seg(t,a,a+.5),1-seg(t,b-.5,b));if(al<=0)return;g.save();g.globalAlpha*=al;g.translate(0,(1-al)*16);T(num,110,430,{size:190,w:800,col});T(lab,110,500,{size:38,w:700});T(sub,110,552,{size:28,w:500,col:C.mute});g.restore();};
 stat(7,11,'4','bugs with no issue',C.amber,'They keep failing and nobody has filed one.');
 stat(11.4,15.2,'2','bugs that came back',C.red,'after their issue was closed.');
 const la=eo(seg(t,2,3))*(1-Math.max(wB,wC));if(la>0){g.save();g.globalAlpha*=la;T('Height is how many mismatches',110,420,{size:30,w:500,col:C.mute});T('a bug caused that night.',110,462,{size:30,w:500,col:C.mute});g.restore();}
 const leg=[['has an issue',C.tracked],['no issue yet',C.amber],['failing after its issue was closed',C.red]];
 g.save();g.globalAlpha*=eo(seg(t,3,4));leg.forEach(([s,c],i)=>{g.fillStyle=c;rr(110,600+i*54,26,26,7);g.fill();T(s,152,622+i*54,{size:27,w:600,col:C.ink});});g.restore();
 caps(t,[[15.4,16.9,'avag ask untracked   ·   avag ask unverified']]);
}};

// 6 BRIEF
SC.brief={dur:10,kick:[4,'The morning brief'],draw(t){
 win(190,150,1540,770,'avag brief   (output condensed)',t);
 const L=[['# Verification brief',C.cyan,800],['384 runs, 312 mismatches, 10 distinct bugs; latest run 2026-12-01',C.mute,500],['',0,0],['## New in the latest run (1)',C.blue,700],['   sra    REGMISMATCH   865851cdf3b3',C.ink,500],['## Closed, but still failing (2)',C.red,700],['   core#4   sb    2 runs   closed by core#104',C.ink,500],['   core#6   mulh  4 runs   closed by core#106',C.ink,500],['## Came back after its issue was closed (1)',C.red,700],['   core#6   mulh  absent for 4 nights',C.ink,500],['## Recurring, with no issue (4)',C.amber,700],['   csrrs 22 hits    addi 8    sh 7    sra 5',C.ink,500],['## Never compared (3)',C.mute,700],['   csrs     privilege     trap',C.ink,500]];
 const cmd='avag --store store/campaign.rl brief';const ct=typed(cmd,t,.6,26);T('$',240,254,{size:27,font:MONO,col:C.green,w:700});T(ct,274,254,{size:27,font:MONO,col:C.ink});if(t<2&&Math.floor(t*2.5)%2==0){g.fillStyle=C.ink;g.fillRect(274+tw(ct,27,500,MONO)+3,232,14,28);}
 L.forEach(([s,c,w],i)=>{const t0=2.0+i*.36;const a=eo(seg(t,t0,t0+.25));T(s,240,312+i*40,{size:27,font:MONO,col:c,w:w==800?700:w,a});
  if(s.startsWith('## ')&&a>0){g.save();g.globalAlpha*=a;g.fillStyle=c;rr(212,312+i*40-22,6,28,3);g.fill();g.restore();}});
 caps(t,[[3.2,9.6,'One page every morning: what changed, what is broken, what nobody has filed.']]);
}};

// 6 BLAST RADIUS
SC.blast={dur:18,kick:[5,'Blast radius: what a fix can touch'],draw(t){
 const BW=280,BH=56;
 const N={tr:[700,236,'ibex_top_tracing',0],top:[700,322,'ibex_top',1],core:[700,408,'ibex_core',2],ex:[380,530,'ibex_ex_block',3],lsu:[850,530,'ibex_load_store_unit',3],cs:[1140,530,'ibex_cs_registers',3],alu:[215,650,'ibex_alu',4],md:[545,650,'ibex_multdiv_fast',4]};
 const E=[['tr','top'],['top','core'],['core','ex'],['core','lsu'],['core','cs'],['ex','alu'],['ex','md']];
 const BUG={md:[['mulh','r'],['mul','t'],['divu','t']],alu:[['addi','a'],['sra','a'],['add','t']],lsu:[['sb','r'],['sh','a'],['lw','t']],cs:[['csrrs','a']]};
 const SCOPE={ex:1,alu:1,md:1},BCOL={r:C.red,a:C.amber,t:C.tracked};
 const sc=eo(seg(t,8.0,9.0)),far=1-eo(seg(t,13.6,14.4));
 const lv=l=>eo(seg(t,1.0+l*.4,1.6+l*.4));
 const dim=k=>SCOPE[k]?1:1-.74*sc;
 g.save();g.globalAlpha*=Math.max(.08,far);
 if(t<14.6){
 g.save();up(t,.2);T('What else does a fix touch?',110,170,{size:46,w:800});g.restore();
 // edges
 E.forEach(([a,b])=>{const A=N[a],B=N[b];const al=lv(B[3])*Math.min(dim(a),dim(b)+.0);const hot=sc>0&&SCOPE[b]&&(a==='core'||SCOPE[a]);
  g.save();g.globalAlpha*=Math.max(al,0);g.lineWidth=hot?4:2.5;g.strokeStyle=hot?C.cyan:'rgba(255,255,255,.26)';if(hot){g.shadowColor=C.cyan;g.shadowBlur=14;}
  const y0=A[1]+BH/2,y1=B[1]-BH/2,ym=(y0+y1)/2;g.beginPath();g.moveTo(A[0],y0);g.lineTo(A[0],ym);g.lineTo(B[0],ym);g.lineTo(B[0],y1);g.stroke();g.restore();});
 // nodes
 Object.keys(N).forEach(k=>{const [x,y,name,l]=N[k];const a=lv(l)*dim(k);if(a<=0)return;const inS=SCOPE[k]&&sc>0;
  g.save();g.globalAlpha*=a;g.translate(0,(1-lv(l))*14);panel(x-BW/2,y-BH/2,BW,BH,{fill:inS?'#12305A':C.card2,stroke:inS?C.cyan:'rgba(255,255,255,.16)',r:16,glow:inS?C.cyan:null});
  T(name,x,y+8,{size:21,w:600,font:MONO,al:'center',col:C.ink});g.restore();});
 // bug chips
 Object.keys(BUG).forEach(k=>{const [x,y]=N[k];BUG[k].forEach(([m,s],i)=>{const t0=3.0+(k==='md'?0:k==='alu'?.3:k==='lsu'?.6:.9)+i*.12;const a=eo(seg(t,t0,t0+.4))*dim(k);if(a<=0)return;
  const cy=y+BH/2+(k==='lsu'||k==='cs'?22:22)+i*52;g.save();g.globalAlpha*=a;rr(x-70,cy,140,42,21);g.fillStyle='rgba(255,255,255,.06)';g.fill();g.lineWidth=2.5;g.strokeStyle=BCOL[s];g.stroke();
  T(m,x,cy+29,{size:22,w:700,font:MONO,al:'center',col:C.ink});g.restore();});});
 // fix pulse on the multiplier block
 const pu=seg(t,4.6,5.8);if(pu>0&&pu<1){const [x,y]=N.md;g.save();g.globalAlpha*=1-pu;g.strokeStyle=C.cyan;g.lineWidth=4;rr(x-BW/2-pu*34,y-BH/2-pu*22,BW+pu*68,BH+pu*44,16+pu*20);g.stroke();g.restore();}
 if(t>4.4&&t<6.3){const a=eo(seg(t,4.4,4.9))*(1-seg(t,7.6,8.1));T('fix lands here',N.md[0],N.md[1]-BH/2-14,{size:22,w:700,col:C.cyan,al:'center',a:a*(1-seg(t,5.9,6.2))});}
 // reach up one level
 const rp=seg(t,6.0,7.4);if(rp>0&&sc<1){const A=[N.md[0],N.md[1]-BH/2],B=[N.ex[0],N.ex[1]+BH/2],ym=(A[1]+B[1])/2;
  const p1=glowLine(A,[A[0],ym],C.cyan,Math.min(1,rp*3));if(rp>.33)glowLine([A[0],ym],[B[0],ym],C.cyan,Math.min(1,(rp-.33)*3));if(rp>.66)glowLine([B[0],ym],B,C.cyan,Math.min(1,(rp-.66)*3));
  if(rp>.95)arrowHead([B[0],B[1]+20],B,C.cyan,14);T('its parent block',B[0]-14,B[1]+24,{size:22,w:700,col:C.cyan,al:'right',a:eo(seg(t,6.6,7.1))});}
 // scope outline
 if(sc>0){g.save();g.globalAlpha*=sc;g.setLineDash([14,10]);g.lineWidth=3;g.strokeStyle=C.cyan;rr(45,478,670,420,26);g.stroke();g.setLineDash([]);T('RE-CHECK THESE',70,466,{size:20,w:700,col:C.cyan,ls:3});g.restore();}
 // result card
 if(t>8.8){const a=eo(seg(t,8.8,9.5));g.save();g.globalAlpha*=a;panel(1310,200,500,660,{fill:'#0A1126',r:24,stroke:'rgba(255,255,255,.14)'});
  T('avag blast mulh',1344,262,{size:27,font:MONO,col:C.ink});T('$',1344,262,{size:27,font:MONO,col:C.green,w:700,a:0});
  const n=Math.round(6*eo(seg(t,9.6,10.8)));T(String(n),1344,420,{size:150,w:800,col:grad(1344,1500,C.cyan,C.blue)});T('/ 10 bugs',1448,420,{size:48,w:700,col:C.mute});T('to re-check, not all of them',1344,470,{size:30,w:500,col:C.ink});
  const L=[['same block','mulh  mul  divu',C.red,11.0],['same parent, 2 hops','addi  sra  add',C.amber,11.7],['outside, skip','sb  sh  lw  csrrs',C.dim,12.4]];
  L.forEach(([h,b,c,t0],i)=>{const e=eo(seg(t,t0,t0+.4));const y=560+i*92;g.save();g.globalAlpha*=e;g.fillStyle=c;rr(1344,y-30,6,70,3);g.fill();T(h,1370,y-4,{size:22,w:700,col:C.mute,ls:1});T(b,1370,y+32,{size:30,font:MONO,w:600,col:i==2?C.dim:C.ink});g.restore();});
  g.restore();}
 }
 g.restore();
 if(t>14.0){const a=eo(seg(t,14.2,14.9));g.save();g.globalAlpha*=a;panel(190,170,1540,640,{fill:'#0A1126',r:24,stroke:'rgba(255,255,255,.14)'});
  T('The same question, as a path query',240,246,{size:44,w:800});
  const Q=['MATCH p1=(a:Module)-[:INSTANTIATES*0..1]->(m:Module {name: $m})','MATCH p2=(a)-[:INSTANTIATES*0..8]->(c:Module)','MATCH (c)<-[:IMPLEMENTED_IN]-(:Instruction)<-[:ON]-(s:Signature)','RETURN s.id, c.name, a.name, length(p1) + length(p2) AS hops'];
  Q.forEach((l,i)=>{const e=eo(seg(t,14.8+i*.35,15.2+i*.35));T(l,240,340+i*56,{size:27,font:MONO,col:i==3?C.cyan:C.ink,a:e});});
  const e2=eo(seg(t,15.9,16.5));T('SQLite returns the same rows with two recursive CTEs; a test compares both.',240,630,{size:32,w:600,col:C.ink,a:e2});const e3=eo(seg(t,16.4,17.0));T('An agent on 6 tree questions: files 12/18, graph 18/18, SQLite 18/18.',240,690,{size:32,w:600,col:C.cyan,a:e3});
  T('A structural estimate from the module tree, not signal-level data flow.',240,758,{size:30,w:500,col:C.mute,a:e3});g.restore();}
 caps(t,[[1.2,4.4,'Ibex’s module tree is in the graph: 30 modules, four levels deep.'],[4.8,8.4,'A fix in ibex_multdiv_fast changes what its parent block sees.'],[9.4,13.4,'6 of 10 bugs to re-check. The load-store and CSR bugs sit outside that block.'],[15.0,17.6,'Where the tree is deep, the question is one path query.']]);
}};

// 7 AGENT
SC.agent={dur:12.2,kick:[6,'Through MCP, for coding agents'],draw(t){
 win(190,124,1540,782,'coding agent  ·  MCP server: ava-relate-graph',t);
 ['ask','show_signature','cypher','link_issue'].forEach((s,i)=>{const x=1000+[0,100,270,420][i]+0;});
 let bx=1180;[['ask',C.cyan],['show_signature',C.cyan],['cypher',C.cyan],['link_issue',C.amber]].forEach(([s,c],i)=>{});
 panel(230,200,1460,86,{fill:'rgba(255,255,255,.04)',r:18});const q='Which bugs have no issue? Link the worst one to HUNT-001/ava-relate-graph#1.';T('›',262,256,{size:34,w:700,col:C.cyan});T(typed(q,t,.6,30),300,255,{size:31,w:500});
 const blk=(t0,title,args,y)=>{const a=eo(seg(t,t0,t0+.35));g.save();g.globalAlpha*=a;g.beginPath();g.arc(252,y-9,8,0,7);g.fillStyle=C.green;g.fill();T(title,276,y,{size:29,w:700});T(args,276,y+38,{size:22,font:MONO,col:C.mute});g.restore();};
 blk(4.0,'ava-relate-graph · ask','{ "question": "untracked" }',350);
 const rows=[['signature','instr','hits'],['272387e9591b','csrrs','22'],['23fe01bec0d6','addi','8'],['525cfaedec9a','sh','7'],['865851cdf3b3','sra','5']];
 rows.forEach((r,i)=>{const a=eo(seg(t,4.7+i*.22,4.95+i*.22));const y=440+i*36;const col=i==0?C.dim:(i==1?C.amber:C.ink);T(r[0],300,y,{size:23,font:MONO,col,a});T(r[1],660,y,{size:23,font:MONO,col,a});T(r[2],800,y,{size:23,font:MONO,col,a});});
 const a1=eo(seg(t,7.0,7.4));g.save();g.globalAlpha*=a1;T('csrrs fires most: 22 times across 7 nights. Linking that one.',276,660,{size:31,w:500});g.restore();
 blk(8.0,'ava-relate-graph · link_issue','{ "signature": "272387e9591b", "ref": "HUNT-001/ava-relate-graph#1" }',730);
 const a2=eo(seg(t,9.3,9.6));g.save();g.globalAlpha*=a2;T('{ "linked": true }',300,812,{size:25,font:MONO,col:C.green});g.restore();
 const a3=eo(seg(t,10.4,10.8));g.save();g.globalAlpha*=a3;T('Done. 3 bugs still have no issue.',276,870,{size:31,w:700});g.restore();
 caps(t,[[2.2,7.8,'Read-only Cypher, plus one guarded writer. The agent asks instead of reading 384 files.'],[8.0,12.9,'Replay of the MCP calls against the committed store.']]);
}};

// 8 RESULTS
SC.results={dur:21,kick:[7,'What I measured'],draw(t){
 const pa=seg(t,.3,.9)-seg(t,3.9,4.4);
 if(pa>0){g.save();g.globalAlpha*=pa;T('Does the graph give the right answer?',110,196,{size:54,w:800});
  T('1.00',110,470,{size:200,w:800,col:grad(110,640,C.cyan,C.blue)});T('precision',116,534,{size:40,w:700,col:C.mute});
  T('1.00',770,470,{size:200,w:800,col:grad(770,1300,C.green,C.cyan)});T('recall',776,534,{size:40,w:700,col:C.mute});
  T('on five questions, against 11 faults I injected into real Ibex traces:',110,650,{size:32,w:500,col:C.ink});let cx0=110;['new','fixed','untracked','closed but failing','came back'].forEach((q,i)=>{g.save();g.globalAlpha*=eo(seg(t,1.4+i*.2,1.8+i*.2));const w=chip(cx0,692,q,C.cyan,{size:26});g.restore();cx0+=w+16;});g.restore();}
 const bars=(p,t0,title,sub,B,n)=>{if(p<=0)return;g.save();g.globalAlpha*=p;T(title,110,196,{size:54,w:800});T(sub,110,246,{size:28,w:500,col:C.mute});
  B.forEach(([l,v,c],i)=>{const y=340+i*140;const e=eo(seg(t,t0+.7+i*.35,t0+2.1+i*.35));T(l,110,y+56,{size:34,w:700});const x0=620,mx=1100;g.fillStyle='rgba(255,255,255,.06)';rr(x0,y+12,mx,64,32);g.fill();g.save();g.shadowColor=c;g.shadowBlur=22;rr(x0,y+12,Math.max(64,mx*v/18*e),64,32);g.fillStyle=c;g.fill();g.restore();T(Math.round(v*e)+' / 18',x0+mx+36,y+60,{size:42,w:800,col:c});});
  g.restore();};
 bars(seg(t,4.3,4.9)-seg(t,10.4,10.9),4.3,'Hard multi-hop questions: correct answers out of 18','Injected faults, 6 questions × 3 repeats, Claude Code, 8-turn budget',[['Files only',8,C.tracked],['Raw Cypher',15,C.blue],['Graph, named questions',17,C.cyan],['SQLite copy, same facts',18,C.violet]]);
 bars(seg(t,10.9,11.5)-seg(t,16.2,16.7),10.9,'AVA\u2019s real GitHub history: correct out of 18','No injected data, 6 questions × 3 repeats, 8-turn budget',[['Files only',14,C.tracked],['Raw Cypher',12,C.blue],['Graph, named questions',15,C.cyan]]);
 const pc=seg(t,16.9,17.5);
 if(pc>0){g.save();g.globalAlpha*=pc;T('What an agent has to read to answer \u201csame bug?\u201d',110,196,{size:54,w:800});T('384 runs',110,246,{size:28,w:500,col:C.mute});
  const e=eo(seg(t,17.6,18.6));g.fillStyle='rgba(255,255,255,.06)';rr(110,340,1700,90,45);g.fill();g.save();g.shadowColor=C.tracked;g.shadowBlur=20;rr(110,340,Math.max(90,1700*e),90,45);g.fillStyle=C.tracked;g.fill();g.restore();T('2.7 MB of JSON reports',140,398,{size:38,w:700,col:'#0A1126',a:e});
  const e2=eo(seg(t,18.4,19.1));g.save();g.shadowColor=C.cyan;g.shadowBlur=26;g.fillStyle=C.cyan;g.fillRect(110,520,Math.max(0,5*e2),90);g.restore();T('6.7 KB from the graph',140,578,{size:38,w:700,col:C.cyan,a:e2});T('bars drawn to scale',110,700,{size:26,w:500,col:C.dim,a:e2});g.restore();}
 caps(t,[[5.0,10.3,'Misses were runs that hit the 8-turn budget, not wrong answers. A SQLite copy scores as well.'],[11.6,16.1,'On real history the differences are not significant. I report it anyway.'],[17.7,20.4,'The same answer, with about 400 times less to read.']]);
}};

// 9 CLOSE
SC.close={dur:8,draw(t){
 drawGrid3D({yaw:-.62+t*.03,pitch:.55,dist:30,f:2200,cx:1450,cy:600,alpha:.5*eo(seg(t,0,1)),labels:false});const vv=g.createLinearGradient(0,0,1300,0);vv.addColorStop(0,'rgba(6,10,22,.95)');vv.addColorStop(.75,'rgba(6,10,22,.78)');vv.addColorStop(1,'rgba(6,10,22,0)');g.fillStyle=vv;g.fillRect(0,0,1300,H);
 const pl=seg(t,.2,.7)-seg(t,3.8,4.3);
 if(pl>0){g.save();g.globalAlpha*=pl;T('What I would not over-trust',110,200,{size:60,w:800});
  [['The bugs are injected faults.','Real Ibex runs came out clean.',C.amber],['One model, a few repeats.','Real-history differences were not significant.',C.amber],['Not better than SQLite','on joins or on the module tree.',C.amber]].forEach(([a,b,c],i)=>{const y=330+i*190;const e=eo(seg(t,.7+i*.4,1.2+i*.4));g.save();g.globalAlpha*=e;g.translate(0,(1-e)*16);g.fillStyle=c;rr(110,y-46,8,118,4);g.fill();T(a,150,y,{size:46,w:800});T(b,150,y+58,{size:34,w:500,col:C.mute});g.restore();});g.restore();}
 const pe=seg(t,4.4,5.2);
 if(pe>0){g.save();g.globalAlpha*=pe;
  T('ava-relate-graph',106,430,{size:112,w:800,col:grad(106,980,C.cyan,C.blue),ls:-2});T('github.com/HUNT-001/ava-relate-graph',110,520,{size:46,w:600});
  T('Built on Relate: an embedded graph in one file.',110,590,{size:34,w:500,col:C.mute});T('No server, no API key. 29 tests. MIT.',110,640,{size:34,w:500,col:C.mute});
  const wr=chip(110,716,'relate',C.cyan,{size:26});chip(110+wr+20,716,'relate-neo4j-hackathon',C.violet,{size:26});g.restore();}
}};
// ---------- frame ----------
window.frame=(name,t)=>{g.setTransform(1,0,0,1,0,0);g.globalAlpha=1;g.shadowBlur=0;g.clearRect(0,0,W,H);g.drawImage(BG,0,0);const s=SC[name];s.draw(t);
 g.save();if(s.kick){kicker(s.kick[0],s.kick[1],t);footer();}g.restore();
 const f=Math.max(1-eo(seg(t,0,.45)),seg(t,s.dur-.45,s.dur));if(f>0){g.fillStyle=`rgba(6,10,22,${f})`;g.fillRect(0,0,W,H);}
 return cv.toDataURL('image/jpeg',.93).split(',')[1];};
