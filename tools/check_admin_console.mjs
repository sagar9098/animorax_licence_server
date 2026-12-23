// Rendered synthetic Django views only; no production sign-in or customer data.
import fs from 'node:fs/promises';
import path from 'node:path';
import http from 'node:http';
import {createRequire} from 'node:module';

const workspace = path.resolve(import.meta.dirname,'../..');
const root = path.join(workspace,'tmp/licence-console-ui');
const require = createRequire(path.join(workspace,'qa/chromium/package.json'));
const {chromium} = require('playwright');
const pages = (await fs.readdir(root)).filter(file=>file.endsWith('.html'));
const routes = JSON.parse(await fs.readFile(path.join(root,'routes.json'),'utf8'));
const server = http.createServer(async(req,res)=>{
  const url = new URL(req.url,'http://localhost');
  let file;
  if(url.pathname.startsWith('/static/admin/')) file=path.join(workspace,'backend/.venv/Lib/site-packages/django/contrib/admin/static',url.pathname.slice('/static/'.length));
  else if(url.pathname.startsWith('/static/licensing/')) file=path.join(workspace,'license-server/apps/licensing/static',url.pathname.slice('/static/'.length));
  else if(url.pathname==='/admin/jsi18n/') file=path.join(root,'jsi18n.js');
  else if(url.pathname.endsWith('.html')) file=path.join(root,path.basename(url.pathname));
  else {const route=Object.entries(routes).find(([,route])=>route===url.pathname+url.search);if(route)file=path.join(root,route[0]+'.html');}
  if(!file){res.writeHead(404).end();return;}
  try{const bytes=await fs.readFile(file);const types={'.css':'text/css','.js':'text/javascript','.html':'text/html; charset=utf-8','.svg':'image/svg+xml','.png':'image/png'};res.writeHead(200,{'Content-Type':types[path.extname(file)]||'application/octet-stream'}).end(bytes);}catch{res.writeHead(404).end();}
});
await new Promise(resolve=>server.listen(8773,'127.0.0.1',resolve));
let browser;const checks=[],failures=[];
try{
 browser=await chromium.launch({headless:true});
 for(const mode of ['light','dark'])for(const width of [390,768,1440]){
  const context=await browser.newContext({viewport:{width,height:1000},colorScheme:mode});
  const page=await context.newPage();const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  for(const name of pages){
   const before=errors.length;
   await page.goto('http://127.0.0.1:8773/'+name,{waitUntil:'load'});
   const layout=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,heading:document.querySelector('h1,h2')?.textContent,theme:document.documentElement.dataset.consoleTheme,overflowItems:[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+2).slice(0,10).map(e=>({tag:e.tagName,id:e.id,classes:e.className,width:e.getBoundingClientRect().width,right:e.getBoundingClientRect().right,min:getComputedStyle(e).minWidth}))}));
   if(layout.overflow||errors.length>before)failures.push({name,width,mode,...layout,errors:errors.slice(before)});
   const options=page.locator('.console-save-options summary');
   if(await options.count()){
    await options.first().scrollIntoViewIfNeeded();
    await options.first().click();
    const menu=page.locator('.console-save-menu').first();
    const box=await menu.boundingBox();
    if(!box||box.x<0||box.x+box.width>width+1)failures.push({name,width,mode,error:'Save dropdown outside viewport',box});
    const visibleMenu=await menu.evaluate(el=>{const b=el.getBoundingClientRect();const target=document.elementFromPoint(b.x+b.width/2,b.y+b.height/2);return target&&el.contains(target)});
    if(!visibleMenu)failures.push({name,width,mode,error:'Save dropdown is clipped or covered'});
    const buttons=await page.locator('.submit-row').first().evaluate(el=>[...el.children].filter(e=>e.getBoundingClientRect().height>0).map(e=>({tag:e.tagName,x:e.getBoundingClientRect().x,y:e.getBoundingClientRect().y,h:e.getBoundingClientRect().height})));
    if(buttons.some(e=>e.h<40))failures.push({name,width,mode,error:'Action target too small',buttons});
    if(name==='platform-add.html')await page.screenshot({path:path.join(root,`save-menu-${mode}-${width}.png`),animations:'disabled'});
    await options.first().click();
   }
   if(width===390&&await page.locator('[data-console-open]').count()){
    await page.getByRole('button',{name:'Open navigation'}).click();
    await page.waitForFunction(()=>document.getElementById('nav-sidebar').getBoundingClientRect().x>=-0.01);
    if(await page.locator('[data-console-open]').getAttribute('aria-expanded')!=='true')failures.push({name,width,mode,error:'Menu did not open'});
    const bounds=await page.locator('#nav-sidebar').boundingBox();
    if(!bounds||bounds.x<-1||bounds.x>10)failures.push({name,width,mode,error:'Menu is outside viewport',bounds});
    await page.keyboard.press('Escape');
    if(await page.locator('[data-console-open]').getAttribute('aria-expanded')!=='false')failures.push({name,width,mode,error:'Menu did not close'});
   }
   if(width===1440&&await page.locator('#nav-sidebar').count()){
    const bounds=await page.locator('#nav-sidebar').boundingBox();
    if(!bounds||bounds.x!==0)failures.push({name,width,mode,error:'Desktop sidebar missing',bounds});
   }
   if(['dashboard.html','purchases.html','purchase-edit.html','platform-add.html','reminders.html','login.html'].includes(name))await page.screenshot({path:path.join(root,`${name.replace('.html','')}-${mode}-${width}.png`),animations:'disabled'});
   checks.push({name,width,mode,...layout});
  }
  await context.close();
 }
}finally{await browser?.close();await new Promise(resolve=>server.close(resolve));}
await fs.writeFile(path.join(root,'browser-report.json'),JSON.stringify({checks,failures},null,2));
console.log(JSON.stringify({checks:checks.length,failures}));
if(failures.length)process.exitCode=1;
