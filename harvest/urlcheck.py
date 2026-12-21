import asyncio, json, os, time, urllib.request
from playwright.async_api import async_playwright
U = [u for u in os.environ.get('URLS', '').split('|') if u]
def head(u):
    t = time.time()
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={'Range': 'bytes=0-1023', 'User-Agent': 'Mozilla/5.0'}), timeout=30)
        return {'st': r.status, 'host': r.geturl().split('/')[2], 'ct': r.headers.get('content-type'), 'cr': r.headers.get('content-range'), 'acao': r.headers.get('access-control-allow-origin'), 'ms': int((time.time() - t) * 1000)}
    except Exception as e:
        return {'err': str(e)[:120], 'ms': int((time.time() - t) * 1000)}
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
        pg = await b.new_page()
        await pg.set_content('<html><body style="margin:0;background:#000"></body></html>')
        for u in U:
            h = head(u)
            r = await pg.evaluate("""async u=>{const v=document.createElement('video');v.muted=true;v.preload='auto';document.body.appendChild(v);const t0=performance.now();const ev={};['loadedmetadata','canplay','playing','error','stalled','waiting'].forEach(k=>v.addEventListener(k,()=>{if(!(k in ev))ev[k]=Math.round(performance.now()-t0)}));v.src=u;try{v.play().catch(e=>{ev.playerr=String(e).slice(0,80)})}catch(e){}await new Promise(r=>setTimeout(r,20000));const o={ev,rs:v.readyState,ns:v.networkState,ct:Math.round(v.currentTime*10)/10,w:v.videoWidth,h:v.videoHeight,err:v.error&&v.error.code,msg:v.error&&v.error.message};v.pause();v.removeAttribute('src');v.load();v.remove();return o}""", u)
            print(json.dumps({'u': u[-90:], 'head': h, 'play': r}), flush=True)
        await b.close()
asyncio.run(main())
