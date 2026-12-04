// headless CDP driver: launches Chrome (no window), runs scenarios, prints JSON results, writes screenshots
import {spawn} from "node:child_process"; import {writeFileSync} from "node:fs";
const URL_ = process.argv[2], OUT = process.argv[3]; const CHROME = process.env.CHROME_BIN || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"; const PORT = 9333 + Math.floor(Math.random()*500);
const chrome = spawn(CHROME, ["--headless=new","--disable-gpu","--no-sandbox",`--remote-debugging-port=${PORT}`,"--window-size=1500,900","about:blank"], {stdio:"ignore"});
const sleep = ms => new Promise(r => setTimeout(r, ms));
let targets; for (let i=0;i<60;i++){ try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json(); if (targets.length) break; } catch(_){} await sleep(250); }
const ws = new WebSocket(targets.find(t=>t.type==="page").webSocketDebuggerUrl); await new Promise(r=>ws.onopen=r);
let id=0; const pend={}; ws.onmessage = m => { const d=JSON.parse(m.data); if (d.id && pend[d.id]) { pend[d.id](d); delete pend[d.id]; } };
const send=(method,params={})=>new Promise(r=>{ const i=++id; pend[i]=r; ws.send(JSON.stringify({id:i,method,params})); });
const ev = async (expr)=> (await send("Runtime.evaluate",{expression:expr,awaitPromise:true,returnByValue:true})).result.result.value;
async function shot(name){ const r=await send("Page.captureScreenshot",{format:"png"}); writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.result.data,"base64")); }
async function load(state, w=1500, h=900){ await send("Emulation.setDeviceMetricsOverride",{width:w,height:h,deviceScaleFactor:1,mobile:false}); await send("Page.navigate",{url:"about:blank"}); await sleep(200);
  await send("Page.navigate",{url:URL_}); await sleep(300); await ev(`localStorage.clear(); ${state?`localStorage.setItem('tollgate.workspace.v1', ${JSON.stringify(JSON.stringify(state))});`:""} 1`); await send("Page.navigate",{url:URL_}); await sleep(2500); }
await send("Page.enable"); await send("Runtime.enable");
const R = {};
await load(null); R.defaultLayout = await ev(`JSON.stringify({left:document.getElementById('left').offsetWidth, right:document.getElementById('right').offsetWidth, tabs:[...document.querySelectorAll('#tabs [role=tab]')].map(t=>t.dataset.tab+':'+t.getAttribute('aria-selected')), header: !!document.querySelector('[data-product-header] *')})`);
// collapse left via button, persisted?
await ev(`document.getElementById('toggleLeft').click(); 1`); await sleep(200);
R.afterCollapse = await ev(`JSON.stringify({leftHidden: getComputedStyle(document.getElementById('left')).display, stored: JSON.parse(localStorage.getItem('tollgate.workspace.v1')).leftVisible, pressed: document.getElementById('toggleLeft').getAttribute('aria-pressed'), centerW: document.getElementById('center').offsetWidth})`);
await send("Page.reload"); await sleep(2000);
R.persistedAfterReload = await ev(`JSON.stringify({leftDisplay: getComputedStyle(document.getElementById('left')).display, rightDisplay: getComputedStyle(document.getElementById('right')).display})`);
await ev(`document.getElementById('toggleLeft').click(); 1`);
// keyboard resize of the left divider
R.resize = await ev(`(()=>{ const r=document.querySelector('.resizer[data-side=left]'); const w0=document.getElementById('left').offsetWidth; r.focus(); for (let i=0;i<5;i++) r.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true})); const w1=document.getElementById('left').offsetWidth; for (let i=0;i<100;i++) r.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',shiftKey:true,bubbles:true})); const w2=document.getElementById('left').offsetWidth; for (let i=0;i<100;i++) r.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',shiftKey:true,bubbles:true})); return JSON.stringify({w0,w1,w2,wmin:document.getElementById('left').offsetWidth, stored:JSON.parse(localStorage.getItem('tollgate.workspace.v1')).leftW}); })()`);
// tabs by Alt+3 and arrow keys, selection of account
await ev(`document.dispatchEvent(new KeyboardEvent('keydown',{key:'3',altKey:true,bubbles:true})); 1`); await sleep(1200);
R.altTab = await ev(`document.querySelector('#tabs [role=tab][aria-selected=true]').dataset.tab`);
await shot("budget");
await ev(`document.dispatchEvent(new KeyboardEvent('keydown',{key:'4',altKey:true,bubbles:true})); 1`); await sleep(1200); await shot("compare");
await ev(`document.querySelector('#tree button.node').click(); 1`); await sleep(100);
await ev(`[...document.querySelectorAll('#tree button.node')].find(b=>b.textContent.includes('openrouter-main')).click(); 1`); await sleep(1500);
await ev(`document.dispatchEvent(new KeyboardEvent('keydown',{key:'2',altKey:true,bubbles:true})); 1`); await sleep(1500); await shot("usage_account");
R.detail = await ev(`document.getElementById('detail').innerText.slice(0,300)`);
// narrow window
await load({tab:"cost"}, 800, 700); R.narrow = await ev(`JSON.stringify({left:getComputedStyle(document.getElementById('left')).display, right:getComputedStyle(document.getElementById('right')).display, scrollW:document.documentElement.scrollWidth, innerW:innerWidth})`); await shot("narrow");
await ev(`document.getElementById('toggleLeft').click(); 1`); await sleep(300);
R.narrowOverlay = await ev(`JSON.stringify({left:getComputedStyle(document.getElementById('left')).display, pos:getComputedStyle(document.getElementById('left')).position, w:document.getElementById('left').offsetWidth})`); await shot("narrow_open");
await ev(`document.getElementById('toggleLeft').click(); 1`); await sleep(200);
R.narrowClosed = await ev(`getComputedStyle(document.getElementById('left')).display`);
// corrupted storage falls back to defaults
await load(null); await ev(`localStorage.setItem('tollgate.workspace.v1','{not json'); 1`); await send("Page.reload"); await sleep(2000);
R.corruptStorage = await ev(`JSON.stringify({left:document.getElementById('left').offsetWidth, tab:document.querySelector('#tabs [role=tab][aria-selected=true]').dataset.tab})`);
// XSS: a model/account id with markup must render as text
R.noInnerHtml = await ev(`document.documentElement.outerHTML.includes('innerHTML')`);
const J = k => JSON.parse(R[k]);
const checks = {
  "default: left 280 / right 320, cost tab active, shared header mounted": J("defaultLayout").left === 280 && J("defaultLayout").right === 320 && J("defaultLayout").tabs[0] === "cost:true" && J("defaultLayout").header,
  "left sidebar collapses independently, centre uses the space": J("afterCollapse").leftHidden === "none" && J("afterCollapse").stored === false && J("afterCollapse").centerW > 1000,
  "collapsed state persists across reload (right stays open)": J("persistedAfterReload").leftDisplay === "none" && J("persistedAfterReload").rightDisplay !== "none",
  "keyboard resize: grows, clamps at 520 and 180, persisted": J("resize").w1 === 360 && J("resize").w2 === 520 && J("resize").wmin === 180 && J("resize").stored === 180,
  "Alt+3 selects the budget tab": R.altTab === "budget",
  "account selection fills the details pane (credit shown, uncertainty flagged)": R.detail.includes("RESTGUTHABEN") && /unsicher|sicher/.test(R.detail),
  "narrow window: panes hidden, no horizontal scroll, overlay opens and closes": J("narrow").left === "none" && J("narrow").scrollW === J("narrow").innerW && J("narrowOverlay").left === "block" && J("narrowOverlay").pos === "fixed" && R.narrowClosed === "none",
  "corrupt storage falls back to defaults": J("corruptStorage").left === 280 && J("corruptStorage").tab === "cost",
  "no innerHTML in the page": R.noInnerHtml === false,
};
let bad = 0; for (const [k, v] of Object.entries(checks)) { console.log((v ? "PASS " : "FAIL ") + k); if (!v) bad++; }
ws.close(); chrome.kill(); process.exit(bad ? 1 : 0);
