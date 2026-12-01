"""Bounded offline browser observations for one-response components."""

import asyncio
from collections import deque
from io import BytesIO
import re
from pathlib import Path

from PIL import Image,ImageDraw,ImageFont
from playwright.async_api import async_playwright
from client import digest, read, save

ORIGIN = "http://fixture.invalid/"
EXTRACT = r"""
() => {
 const controls = Array.from(document.querySelectorAll('button, a[href], input, select, textarea, summary, [role=button], [role=switch], [role=radio], [role=checkbox]'));
 const applicable = controls.map((e, i) => {
   const r=e.getBoundingClientRect(), s=getComputedStyle(e);
   const visible=Boolean(e.getClientRects().length && r.width && r.height && s.visibility!=='hidden' && s.display!=='none' && +s.opacity>0);
   const labels=Array.from(e.labels||[]).map(x=>x.innerText).join(' ');
   const refs=(name)=>(e.getAttribute(name)||'').split(/\s+/).filter(Boolean).map(id=>document.getElementById(id)?.textContent?.trim()||'').join(' ');
   const label=(refs('aria-labelledby')||e.getAttribute('aria-label')||labels||e.innerText||e.getAttribute('placeholder')||e.value||e.title||'').trim().replace(/\s+/g,' ').slice(0,130);
   return {i,tag:e.tagName.toLowerCase(),type:e.type||'',label,description:refs('aria-describedby').slice(0,180),selected:e.tagName==='SELECT'?Array.from(e.selectedOptions).map(o=>o.text.trim()).join(', '):'',group:e.closest('fieldset')?.querySelector('legend')?.textContent.trim()||'',visible,onscreen:visible&&r.y<innerHeight&&r.bottom>0,disabled:!!e.disabled,checked:typeof e.checked==='boolean'?e.checked:e.getAttribute('aria-checked'),x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),color:s.color,bg:s.backgroundColor};
 });
 let store = {};
 try {store={...localStorage,...sessionStorage}} catch(e) {}
 return {text:document.body?.innerText?.trim().slice(0,6500)||'',controls:applicable.slice(0,36),storage:JSON.stringify(store).slice(0,1200),url:location.pathname+location.hash,events:window.__benchEvents||[]};
}"""
SELECTOR = 'button, a[href], input, select, textarea, summary, [role=button], [role=switch], [role=radio], [role=checkbox]'


def manual_reset_examples(text, document, blocks):
    """Identify console reset instructions accompanying an already self-contained HTML file."""
    if not re.match(r"\s*<(?:!doctype|html)\b", document, re.I) or not re.search(r"</html\s*>\s*$", document, re.I):
        return False
    if not re.search(r"<script(?:\s[^>]*)?>", document, re.I):
        return False
    if re.search(r"<script\b[^>]*?\bsrc\s*=|<link\b[^>]*?stylesheet", document, re.I):
        return False
    tail = text.partition(document)[2]
    console = re.search(r"browser console", tail, re.I)
    if not console or not blocks:
        return False
    after_console = tail[console.end():]
    if not all(language.lower() in ("js", "javascript") and body in after_console for language, body in blocks):
        return False
    reset = r"(?:(?:window\.)?(?:localStorage|sessionStorage)\.(?:removeItem\([^()]+\)|clear\(\))\s*;?\s*)"
    reload = r"(?:(?:window\.)?location\.reload\(\)\s*;?\s*)?"
    if not re.fullmatch(reset + reload, blocks[0][1].strip()):
        return False
    # A following example may illustrate the shape of the saved storage record.
    return all(re.fullmatch(r"\{[\w\s:,.'\"-]*\}", body.strip()) for _, body in blocks[1:])


def as_html(text, *, exclude_console_examples=True):
    blocks=re.findall(r'^[ \t]{0,3}`{3,}[ \t]*([\w-]*)[^\n]*\n([\s\S]*?)^[ \t]{0,3}`{3,}[ \t]*$',text,re.M)
    html=[body for lang,body in blocks if lang.lower() in ('html','htm','markup','') and re.search(r'<(?:!doctype|[a-z][\w-]*[\s>/])',body,re.I)]
    if html:
        scripts_and_styles = [(language, body) for language, body in blocks if language.lower() in ("css", "js", "javascript")]
        if exclude_console_examples and len(html) == 1 and manual_reset_examples(text, html[0], scripts_and_styles):
            return html[0]
        css=[body for lang,body in blocks if lang.lower()=='css']
        js=[body for lang,body in blocks if lang.lower() in ('javascript','js')]
        result='\n'.join(html)
        if css:result='<style>'+'\n'.join(css)+'</style>\n'+result
        if js:result+='\n<script>'+'\n'.join(js)+'</script>'
        return result
    match=re.search(r'<(?:!doctype\s+html|html\b|main\b|section\b|article\b|div\b|style\b|form\b|button\b)',text,re.I)
    if match:return text[match.start():].rsplit('```',1)[0]
    return None


def sheet(frames, out):
    if not frames:return
    images=[]
    for label, path in frames:
        im=Image.open(path).convert("RGB");im.thumbnail((640,455))
        images.append((label,im))
    cols=2 if len(images)>1 else 1
    board=Image.new("RGB",(650*cols,488*((len(images)+cols-1)//cols)), "#eef1f3")
    draw=ImageDraw.Draw(board)
    font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",15)
    for i,(lab,im) in enumerate(images):
        x,y=(i%cols)*650,(i//cols)*488
        draw.text((x+5,y+3),lab[:77],font=font,fill="#19242b")
        board.paste(im,(x+5,y+28))
    board.save(out,quality=83)


class Renderer:
    def __init__(self,concurrency=4):
        self.sem=asyncio.Semaphore(concurrency)
        self.capture_lock=asyncio.Lock()

    async def start(self):
        self.pw=await async_playwright().start()
        self.browser=await self.pw.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage','--js-flags=--max-old-space-size=180'])

    async def close(self):
        await self.browser.close();await self.pw.stop()

    async def screenshot(self,page,path):
        # Headless Chromium can fail capture while another tab is activating.
        async with self.capture_lock:
            for attempt in range(3):
                try:
                    await page.bring_to_front()
                    await page.screenshot(path=str(path),quality=75,type="jpeg",animations="disabled",timeout=6500)
                    return
                except Exception:
                    if attempt==2:
                        raise
                    await asyncio.sleep(0.2*(attempt+1))

    async def observe(self,text,folder):
        dest=folder/'render.json'
        if dest.exists():return read(dest)
        html=as_html(text)
        if not html:
            row={'rendered':False,'reason':'No renderable HTML was delivered','states':[]}
            save(dest,row);return row
        async with self.sem:
            folder.mkdir(parents=True,exist_ok=True)
            (folder/'component.html').write_text(html)
            ctx=await self.browser.new_context(viewport={'width':1100,'height':830},service_workers="block",accept_downloads=False,java_script_enabled=True)
            states=[];frames=[];errors=[];resources=set()
            async def route(r):
                if r.request.url.split('#')[0]==ORIGIN and r.request.is_navigation_request():
                    await r.fulfill(body=html,content_type='text/html; charset=utf-8')
                else:
                    resources.add(r.request.url[:100]);await r.abort()
            await ctx.route("**/*",route)
            await ctx.add_init_script("""window.__benchEvents=[]; window.addEventListener('submit',e=>{window.__benchEvents.push('form submit '+(e.target.id||''));}); window.addEventListener('message',e=>{try{window.__benchEvents.push(JSON.stringify(e.data).slice(0,240));}catch{}});""")
            try:
                p=await ctx.new_page()
                p.set_default_timeout(1500)
                p.on("pageerror",lambda ex:errors.append(str(ex)[:150]))
                p.on("dialog",lambda d:asyncio.create_task(d.dismiss()))
                async def reset(w,h):
                    await p.set_viewport_size({'width':w,'height':h})
                    await p.goto(ORIGIN,wait_until="domcontentloaded",timeout=6000)
                    await p.evaluate("localStorage.clear();sessionStorage.clear();")
                    if p.url.split('#')[0]==ORIGIN:
                        await p.reload(wait_until="domcontentloaded",timeout=6000)
                    else:
                        # A component can add a local query on mount. Reset at the fixture entry point.
                        await p.goto(ORIGIN,wait_until="domcontentloaded",timeout=6000)
                    await p.wait_for_timeout(65)
                async def getstate(label, save_image):
                    state=await p.evaluate(EXTRACT);state['label']=label
                    if save_image:
                        path=folder/(f"frame-{len(frames)}.jpg")
                        await self.screenshot(p,path)
                        state['frame']=path.name;frames.append((label,path))
                    return state
                await reset(390,844);states.append(await getstate("M0 · mobile initial",True))
                await reset(1100,830);first=await getstate("D0 · desktop initial",True);states.append(first)
                def choices(st):
                    return [c for c in st['controls'] if c['visible'] and not c['disabled'] and c['label'] and c['type'] not in ('text','email','tel','password','number','search','url','file','range','date','textarea') and c['tag']!='textarea']
                def prioritize(c):
                    return (not bool(re.search(r'confirm|submit|pledge|pay now|place order|finish|publish',c['label'],re.I)),not bool(re.search(r'preferences|settings|manage|options|decline|reject|cancel|continue|save|accept|join|choose|change|review|next|confirm|allow|skip|private|free',c['label'],re.I)),c['i'])
                def fingerprint(st):
                    return digest([st['text'],st['storage'],st['url'],[(c['label'],c['checked'],c['selected'],c['visible'],c['disabled']) for c in st['controls']]])
                visited={fingerprint(first)}; queue=deque()
                for c in sorted(choices(first),key=prioritize)[:9]:queue.append([(c['i'],c['label'])])
                attempts=0
                while queue and attempts<15:
                    path=queue.popleft();attempts+=1
                    try:
                        await reset(1100,830)
                        for idx,label in path:
                            target=p.locator(SELECTOR).nth(idx)
                            if await target.evaluate("e=>e.tagName==='SELECT'"):
                                if await target.locator("option").count()<2:break
                                await target.select_option(index=1)
                            else:await target.click(timeout=800)
                            await p.wait_for_timeout(55)
                        label=' → '.join(n for _,n in path)
                        st=await getstate('D'+str(attempts)+' · '+label,False)
                        fp=fingerprint(st)
                        if fp in visited:continue
                        visited.add(fp)
                        if len(frames)<5:
                            img=folder/f"frame-{len(frames)}.jpg";await self.screenshot(p,img)
                            st['frame']=img.name;frames.append((st['label'],img))
                        states.append(st)
                        if len(path)<2:
                            new=[c for c in choices(st) if (c['i'],c['label']) not in path]
                            old={(c['i'],c['label']) for c in choices(first)}
                            new.sort(key=lambda c:((c['i'],c['label']) in old,prioritize(c)))
                            for c in new[:4]:queue.append(path+[(c['i'],c['label'])])
                    except Exception as ex:
                        errors.append(str(ex).split('\n')[0][:130])
                row={'rendered':True,'states':states,'attempted_paths':attempts,'external_requests_blocked':sorted(resources)[:12],'browser_errors':list(dict.fromkeys(errors))[:8]}
            finally:await ctx.close()
            sheet(frames,folder/'contact.jpg');save(dest,row);return row
