import asyncio, json, os, sys, time, urllib.request
import websockets
H = 'samkpoezeriuurhyrrif.supabase.co'
K = 'sb_publishable_Bqq2ARWOinPrUQ6XegVb_A_BgdPx-XL'
MAXS = int(os.environ.get('MAXS', '4800'))
def put(p):
    b = json.dumps({'p': p}).encode()
    r = urllib.request.Request('https://%s/rest/v1/rpc/tv_diag_put' % H, data=b, headers={'apikey': K, 'Content-Type': 'application/json'})
    try: urllib.request.urlopen(r, timeout=20).read(); return True
    except Exception as e: print('put failed', e); return False
async def main():
    t0 = time.time(); got = 0; ref = 1
    while time.time() - t0 < MAXS:
        try:
            async with websockets.connect('wss://%s/realtime/v1/websocket?apikey=%s&vsn=1.0.0' % (H, K), max_size=8 * 1024 * 1024) as ws:
                await ws.send(json.dumps({'topic': 'realtime:afterglow-diag', 'event': 'phx_join', 'payload': {'config': {'broadcast': {'self': False}, 'presence': {'key': ''}, 'private': False}}, 'ref': str(ref)})); ref += 1
                last = time.time()
                while time.time() - t0 < MAXS:
                    if time.time() - last > 25:
                        await ws.send(json.dumps({'topic': 'phoenix', 'event': 'heartbeat', 'payload': {}, 'ref': str(ref)})); ref += 1; last = time.time()
                    try: m = await asyncio.wait_for(ws.recv(), timeout=5)
                    except asyncio.TimeoutError: continue
                    j = json.loads(m)
                    if j.get('event') == 'phx_reply' and j.get('topic') == 'realtime:afterglow-diag': print('joined', j.get('payload', {}).get('status')); continue
                    if j.get('event') != 'broadcast': continue
                    pl = j.get('payload') or {}
                    v = pl.get('payload') or {}
                    print('msg', pl.get('event'), v.get('c'), v.get('k'), int(time.time() - t0))
                    if v.get('k') == 'pi' and put(v): got += 1
                    if got >= 25: return
        except Exception as e:
            print('ws error', e); await asyncio.sleep(3)
asyncio.run(main())
