import asyncio, json, os, time
from playwright.async_api import async_playwright
SITE = os.environ.get('SITE', 'https://retrotv.conventionalmemory.io/')
YR = int(os.environ.get('YR', '1998'))
CH = [int(x) for x in os.environ.get('CH', '2,4,5,6,8,9,10,11,12,14,16,21,23,24,28,31,34,40,43,48').split(',')]
async def main():
    out = []
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--autoplay-policy=no-user-gesture-required'])
        ctx = await b.new_context(viewport={'width': 720, 'height': 480})
        pg = await ctx.new_page()
        net = []
        await pg.route(lambda u: 'supabase.co' in u or 'ntfy' in u, lambda r: r.abort())
        def onresp(r):
            u = r.url
            if 'archive.org' in u or 'googlevideo' in u:
                net.append({'t': round(time.time(), 1), 'st': r.status, 'u': u[:160], 'ct': r.headers.get('content-type', ''), 'loc': r.headers.get('location', '')[:120]})
        pg.on('response', onresp)
        pg.on('requestfailed', lambda r: net.append({'t': round(time.time(), 1), 'fail': (r.failure or '')[:80], 'u': r.url[:160]}) if 'archive.org' in r.url else None)
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)[:200]))
        await pg.add_init_script("try{if(!sessionStorage.getItem('x')){sessionStorage.setItem('x',1);localStorage.setItem('afterglow-tv',JSON.stringify({year:%d,ch:2,on:true}))}}catch(e){}" % YR)
        await pg.goto(SITE + '?kiosk=1&tv=ZZZZZZZZ&os=2&pc=' + str(int(time.time())))
        for i in range(40):
            await pg.wait_for_timeout(1000)
            if await pg.evaluate("typeof TV!=='undefined'"): break
        else:
            print('no TV', await pg.title(), (await pg.content())[:1500]); await b.close(); return
        await pg.wait_for_timeout(4000)
        if not await pg.evaluate("TV.state().on"): await pg.evaluate("TV.cmd('power')")
        await pg.wait_for_timeout(3000)
        for c in CH:
            net.clear()
            t0 = time.time()
            await pg.evaluate("TV.cmd('tune',%d)" % c)
            tl = []
            for i in range(30):
                await pg.wait_for_timeout(1000)
                s = json.loads(await pg.evaluate("JSON.stringify(TV.state())"))
                tl.append((i + 1, s['mode'], s.get('card', ''), s.get('rf', 0), round(s.get('pos', -1), 1)))
                if s['mode'] == 'video' and s.get('pos', -1) > 0 and i >= 4: break
            s = json.loads(await pg.evaluate("JSON.stringify(TV.state())"))
            first_video = next((x[0] for x in tl if x[1] == 'video'), None)
            out.append({'ch': c, 'title': s.get('title'), 'src': (s.get('src') or '')[-110:], 'first_video_s': first_video, 'end': tl[-1], 'modes': [x[1] for x in tl], 'net': net[:8]})
            print(json.dumps(out[-1]), flush=True)
        print('pageerrors', errs[:5])
        await b.close()
    json.dump(out, open('playcheck.json', 'w'), indent=1)
asyncio.run(main())
