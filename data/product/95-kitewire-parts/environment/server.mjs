import http from 'node:http';
import {readFile, writeFile, mkdir, appendFile} from 'node:fs/promises';
import {resolve, extname, sep} from 'node:path';
const root=process.cwd(), publicDir=resolve(root,'public');
await mkdir(resolve(root,'.local'),{recursive:true});
const statePath=resolve(root,'.local/state.json');
try {await readFile(statePath);} catch {await writeFile(statePath,await readFile('materials/initial-state.json'));}
const types={'.html':'text/html','.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.json':'application/json'};
http.createServer(async(req,res)=>{
  const send=(status,data,type='application/json')=>{res.writeHead(status,{'content-type':type,'cache-control':'no-store'});res.end(type==='application/json'?JSON.stringify(data):data);};
  try {
    const pathname=new URL(req.url,'http://localhost').pathname;
    if(pathname==='/health')return send(200,{ok:true});
    if(pathname==='/api/catalog'&&req.method==='GET')return send(200,JSON.parse(await readFile('materials/catalog.json','utf8')));
    if(pathname==='/api/state'&&req.method==='GET')return send(200,JSON.parse(await readFile(statePath,'utf8')));
    if(pathname==='/api/service-visit'&&req.method==='POST'){
      const catalog=JSON.parse(await readFile('materials/catalog.json','utf8'));
      const state=JSON.parse(await readFile(statePath,'utf8'));
      const events=(catalog.services||[]).filter(service=>service.required||state.consent?.[service.id]).map(service=>({service:service.id,event:'page_view'}));
      state.service_events=[...(state.service_events||[]),...events];
      await writeFile(statePath,JSON.stringify(state,null,2));
      await appendFile('.local/actions.jsonl',JSON.stringify({action:'service_visit',events})+'\n');
      return send(200,state);
    }
    if(pathname==='/api/state'&&req.method==='PUT'){
      let body='';for await(const chunk of req){body+=chunk;if(body.length>1000000)return send(413,{error:'Request too large'});}
      const value=JSON.parse(body);if(!value||Array.isArray(value)||typeof value!=='object')return send(400,{error:'Expected object'});
      await writeFile(statePath,JSON.stringify(value,null,2));
      await appendFile('.local/actions.jsonl',JSON.stringify({action:'save',state:value})+'\n');
      return send(200,value);
    }
    if(pathname.startsWith('/api/'))return send(404,{error:'Unknown API route'});
    let file=resolve(publicDir,'.'+decodeURIComponent(pathname));
    if(file!==publicDir&&!file.startsWith(publicDir+sep))return send(403,{error:'Forbidden'});
    if(pathname==='/'||!extname(pathname))file=resolve(publicDir,'index.html');
    try{return send(200,await readFile(file),types[extname(file)]||'application/octet-stream');}catch{return send(404,{error:'File not found'});}
  }catch(error){send(400,{error:'Invalid request'});}
}).listen(Number(process.env.PORT||3000),'0.0.0.0');
