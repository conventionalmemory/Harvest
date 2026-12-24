import gzip, json, os, re, sys, time, random, threading, collections, math, datetime, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PART = os.environ.get('PART', '')
OUT = os.path.join(ROOT, 'catalog', ('arcade_part_%s_%s.json.gz' % (PART, os.environ.get('MODE', 'full'))) if PART else 'arcade_test.json.gz' if os.environ.get('MODE') == 'test' else 'arcade.json.gz')
MODE = os.environ.get('MODE', 'full')
THREADS = int(os.environ.get('THREADS', '8'))
BUDGET = float(os.environ.get('BUDGET_MIN', '300')) * 60
Y0, Y1 = int(os.environ.get('Y0', '1978')), int(os.environ.get('Y1', '2004'))
T0 = time.time()
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
WUA = 'ConventionalMemoryHarvest/1.0 (https://conventionalmemory.io; conventionalmemory@users.noreply.github.com)'
CTX = {'client': {'clientName': 'WEB', 'clientVersion': '2.20240620.05.00', 'hl': 'en', 'gl': 'US'}}
STAT = collections.Counter()
LOCK = threading.Lock()
COOL = [0.0]


def left():
    return BUDGET - (time.time() - T0)


def http(url, data=None, headers=None, tries=4, timeout=25, ua=UA):
    h = {'User-Agent': ua, 'Accept-Language': 'en-US,en;q=0.9'}
    if headers: h.update(headers)
    last = None
    for a in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            last = e.code
            if e.code in (400, 401, 403, 404): return e.code, b''
            time.sleep(2 + a * 4 + random.random() * 3)
        except Exception as e:
            last = str(e)[:60]
            time.sleep(1.5 + a * 3 + random.random() * 2)
    with LOCK: STAT['httpfail'] += 1
    return last if isinstance(last, int) else 0, b''


def inner(ep, body, tries=4):
    b = dict(body); b['context'] = CTX
    for a in range(3):
        w = COOL[0] - time.time()
        if w > 0: time.sleep(w + random.random() * 8)
        st, raw = http('https://www.youtube.com/youtubei/v1/' + ep + '?prettyPrint=false', json.dumps(b).encode(), {'Content-Type': 'application/json', 'Origin': 'https://www.youtube.com', 'X-YouTube-Client-Name': '1', 'X-YouTube-Client-Version': CTX['client']['clientVersion']}, tries)
        if st not in (403, 429): break
        with LOCK:
            STAT['cool'] += 1
            COOL[0] = max(COOL[0], time.time() + 60 + 60 * a)
    with LOCK: STAT['yt_' + ep + '_' + str(st)] += 1
    if st != 200: return None
    try: return json.loads(raw)
    except Exception: return None


def walk(o, key, out):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key: out.append(v)
            else: walk(v, key, out)
    elif isinstance(o, list):
        for v in o: walk(v, key, out)
    return out


def txt(o):
    if not o: return ''
    if isinstance(o, str): return o
    if 'simpleText' in o: return o['simpleText']
    return ''.join(r.get('text', '') for r in o.get('runs', []))


def secs(s):
    p = [int(x) for x in re.findall(r'\d+', s or '')]
    if not p or ':' not in (s or ''): return 0
    v = 0
    for x in p: v = v * 60 + x
    return v


def views(s):
    m = re.search(r'([\d,.]+)\s*([KMB]?)', (s or '').replace('No views', '0'))
    if not m: return 0
    try: v = float(m.group(1).replace(',', ''))
    except Exception: return 0
    return int(v * {'': 1, 'K': 1e3, 'M': 1e6, 'B': 1e9}[m.group(2)])


def vr_to(v):
    vid = v.get('videoId')
    if not vid: return None
    ow = v.get('ownerText') or v.get('longBylineText') or v.get('shortBylineText') or {}
    live = 'LIVE' in json.dumps(v.get('badges') or []) or 'upcomingEventData' in v
    return {'vid': vid, 't': txt(v.get('title')), 'ch': txt(ow), 'dur': secs(txt(v.get('lengthText'))), 'views': views(txt(v.get('viewCountText'))), 'live': 1 if live else 0}


def search(q, pages=1):
    out = []
    d = inner('search', {'query': q, 'params': 'EgIQAQ=='})
    for pg in range(pages):
        if not d: break
        for v in walk(d, 'videoRenderer', []):
            x = vr_to(v)
            if x and not x['live']: out.append(x)
        tk = [c.get('token') for c in walk(d, 'continuationCommand', []) if c.get('token')]
        if pg + 1 >= pages or not tk or left() < 300: break
        time.sleep(0.4 + random.random() * 0.6)
        d = inner('search', {'continuation': tk[0]})
    return out


def player(vid):
    d = inner('player', {'videoId': vid}, 2)
    if not d: return {}
    ps = d.get('playabilityStatus') or {}
    vd = d.get('videoDetails') or {}
    mf = (d.get('microformat') or {}).get('playerMicroformatRenderer') or {}
    r = {'status': ps.get('status', ''), 'emb': ps.get('playableInEmbed'), 'dur': int(vd.get('lengthSeconds') or 0)}
    ac = mf.get('availableCountries')
    if ac is not None: r['us'] = 1 if 'US' in ac else 0
    return r


def wd(q, tries=5):
    url = 'https://query.wikidata.org/sparql?format=json&query=' + urllib.parse.quote(q)
    for a in range(tries):
        st, raw = http(url, headers={'Accept': 'application/sparql-results+json'}, tries=1, timeout=90, ua=WUA)
        with LOCK: STAT['wd_' + str(st)] += 1
        if st == 200:
            try: return json.loads(raw)['results']['bindings']
            except Exception: pass
        time.sleep(5 + a * 10)
    return []


def qid(u):
    return u.rsplit('/', 1)[-1]


NA = {'Q49', 'Q30', 'Q13780930', 'Q828', 'Q16'}
PMAP = [
    (r'arcade', 'ARCADE'), (r'super nintendo|super famicom', 'SUPER NES'), (r'^nintendo entertainment system|^family computer|famicom disk', 'NES'),
    (r'nintendo 64', 'NINTENDO 64'), (r'gamecube', 'GAMECUBE'), (r'game boy advance', 'GAME BOY ADVANCE'), (r'game boy color', 'GAME BOY COLOR'),
    (r'^game boy$', 'GAME BOY'), (r'nintendo ds', 'NINTENDO DS'), (r'virtual boy', 'VIRTUAL BOY'), (r'sega cd|mega-cd|mega cd', 'SEGA CD'),
    (r'32x', 'SEGA 32X'), (r'mega drive|genesis', 'GENESIS'), (r'saturn', 'SATURN'), (r'dreamcast', 'DREAMCAST'), (r'master system|sega mark iii', 'MASTER SYSTEM'),
    (r'game gear', 'GAME GEAR'), (r'sg-1000', 'SG-1000'), (r'playstation portable|playstation vita', 'PSP'), (r'playstation 2', 'PLAYSTATION 2'), (r'playstation [345]', ''),
    (r'playstation|^ps1$|^psx$', 'PLAYSTATION'), (r'xbox', 'XBOX'), (r'turbografx|pc engine', 'TURBOGRAFX-16'), (r'neo geo|neo-geo', 'NEO GEO'),
    (r'atari 2600', 'ATARI 2600'), (r'atari 5200', 'ATARI 5200'), (r'atari 7800', 'ATARI 7800'), (r'lynx', 'ATARI LYNX'), (r'jaguar', 'ATARI JAGUAR'),
    (r'atari st', 'ATARI ST'), (r'atari 8-bit|atari 400|atari 800', 'ATARI 800'), (r'colecovision', 'COLECOVISION'), (r'intellivision', 'INTELLIVISION'),
    (r'vectrex', 'VECTREX'), (r'odyssey', 'ODYSSEY 2'), (r'commodore 64', 'COMMODORE 64'), (r'vic-20', 'VIC-20'), (r'amiga', 'AMIGA'),
    (r'ms-dos|^dos$|pc booter|ibm pc', 'PC'), (r'windows', 'PC'), (r'macintosh|mac os|classic mac', 'MAC'), (r'apple ii', 'APPLE II'),
    (r'trs-80|tandy', 'TRS-80'), (r'zx spectrum', 'ZX SPECTRUM'), (r'amstrad', 'AMSTRAD CPC'), (r'msx', 'MSX'), (r'3do', '3DO'), (r'cd-i', 'CD-I'),
    (r'n-gage', 'N-GAGE'), (r'linux', 'PC'),
]
PREF = ['NES', 'SUPER NES', 'GENESIS', 'NINTENDO 64', 'PLAYSTATION', 'PLAYSTATION 2', 'GAMECUBE', 'XBOX', 'DREAMCAST', 'SATURN', 'PC', 'GAME BOY', 'GAME BOY ADVANCE', 'GAME BOY COLOR',
        'TURBOGRAFX-16', 'SEGA CD', 'ATARI 2600', 'COLECOVISION', 'INTELLIVISION', 'ATARI 5200', 'ATARI 7800', 'MASTER SYSTEM', 'GAME GEAR', 'COMMODORE 64', 'AMIGA', 'APPLE II', 'MAC',
        'ATARI 800', 'ATARI ST', '3DO', 'ATARI JAGUAR', 'ATARI LYNX', 'SEGA 32X', 'VIRTUAL BOY', 'NINTENDO DS', 'PSP', 'VECTREX', 'ODYSSEY 2', 'NEO GEO', 'ARCADE']
QP = {'SUPER NES': 'snes', 'NINTENDO 64': 'n64', 'PLAYSTATION': 'ps1', 'PLAYSTATION 2': 'ps2', 'GAME BOY ADVANCE': 'gba', 'TURBOGRAFX-16': 'turbografx', 'COMMODORE 64': 'c64', 'ATARI 2600': 'atari 2600', 'PC': 'pc'}


def pshort(lbl):
    l = (lbl or '').lower().strip()
    for pat, s in PMAP:
        if re.search(pat, l): return s
    return ''


def kper(y):
    if MODE == 'test': return 5
    return 60 if y < 1983 else 90 if y < 1988 else 125 if y < 1992 else 170


def games_for_year(y):
    q = ('SELECT DISTINCT ?g ?l ?sl WHERE { ?g wdt:P31 wd:Q7889; wikibase:sitelinks ?sl. FILTER(?sl >= 5) '
         '?g wdt:P577 ?d. FILTER(?d >= "%d-01-01T00:00:00Z"^^xsd:dateTime && ?d < "%d-01-01T00:00:00Z"^^xsd:dateTime) '
         '?g rdfs:label ?l. FILTER(lang(?l)="en") }' % (y, y + 1))
    rows = wd(q)
    out = {}
    for r in rows:
        g = qid(r['g']['value'])
        out[g] = {'q': g, 'l': r['l']['value'], 'sl': int(r['sl']['value'])}
    return list(out.values())


def details(G):
    ids = [g['q'] for g in G]
    for i in range(0, len(ids), 120):
        vals = ' '.join('wd:' + x for x in ids[i:i + 120])
        q = ('SELECT ?g ?d ?prec ?reg ?dpl WHERE { VALUES ?g { %s } ?g p:P577 ?st. ?st psv:P577 ?v. ?v wikibase:timeValue ?d; wikibase:timePrecision ?prec. '
             'OPTIONAL { ?st pq:P291 ?reg } OPTIONAL { ?st pq:P400 ?dp. ?dp rdfs:label ?dpl. FILTER(lang(?dpl)="en") } }' % vals)
        for r in wd(q):
            g = qid(r['g']['value'])
            G2 = GI.get(g)
            if not G2: continue
            G2.setdefault('ds', []).append((r['d']['value'][:10], int(r['prec']['value']), qid(r['reg']['value']) if 'reg' in r else '', pshort(r['dpl']['value']) if 'dpl' in r else ''))
        q = ('SELECT ?g ?pl WHERE { VALUES ?g { %s } ?g wdt:P400 ?p. ?p rdfs:label ?pl. FILTER(lang(?pl)="en") }' % vals)
        for r in wd(q):
            g = qid(r['g']['value'])
            if g in GI: GI[g].setdefault('pl', []).append(r['pl']['value'])
        FT = 'wd:Q11424 wd:Q5398426 wd:Q506240 wd:Q202866 wd:Q581714 wd:Q24862 wd:Q1259759 wd:Q24856 wd:Q117467246 wd:Q63952888'
        q = ('SELECT DISTINCT ?g WHERE { VALUES ?g { %s } { ?g rdfs:label ?l. FILTER(lang(?l)="en") ?f rdfs:label ?l. ?f wdt:P31 ?t. VALUES ?t { %s } } UNION { ?g wdt:P144 ?b. ?b wdt:P31 ?t. VALUES ?t { %s } } }' % (vals, FT, FT))
        for r in wd(q):
            g = qid(r['g']['value'])
            if g in GI: GI[g]['mv'] = 1; STAT['movie_name'] += 1
        q = ('SELECT ?g ?gl WHERE { VALUES ?g { %s } ?g wdt:P136 ?x. ?x rdfs:label ?gl. FILTER(lang(?gl)="en") }' % vals)
        for r in wd(q):
            g = qid(r['g']['value'])
            if g in GI: GI[g].setdefault('ge', []).append(r['gl']['value'].lower())
        time.sleep(1)


def pick_date(g):
    ds = [d for d in g.get('ds', []) if re.match(r'^\d{4}-\d\d-\d\d$', d[0]) and int(d[0][:4]) >= 1970]
    if not ds: return None, 0
    na = [d for d in ds if d[2] in NA or not d[2]]
    pool = na or ds
    best = sorted(pool, key=lambda d: (d[0], -d[1]))
    d, p = best[0][0], best[0][1]
    g['dpl'] = best[0][3] if len(best[0]) > 3 else ''
    fp = {}
    for x in ds:
        if len(x) > 3 and x[3]: fp[x[3]] = min(fp.get(x[3], '9999'), x[0])
    g['fp'] = fp
    if not na: STAT['date_foreign'] += 1
    y, m, dd = d.split('-')
    if p <= 9 or m == '00': return '%s-06-15' % y, 9
    if p == 10 or dd == '00': return '%s-%s-15' % (y, m), 10
    return d, 11


STOP = {'the', 'of', 'a', 'an', 'and', 'in', 'to', 'for', 'on', 'at', 'vs', 'episode', 'edition'}
ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9', 'x': '10'}


def norm(s):
    s = (s or '').lower().replace('&', ' and ').replace("'", '').replace('.', ' ')
    s = re.sub(r'[^a-z0-9]+', ' ', s)
    return [ROMAN.get(w, w) for w in s.split()]


BAD = re.compile(r"\b(review|reviews|reviewed|reaction|reacts?|retrospective|speedrun|speed ?run|tas|remake|remaster(ed)?|reboot|reimagined|4k|8k|unreal|ue5|fan ?made|fan ?film|mod|mods|rom ?hack|hack|hacked|tier list|ranking|ranked|top \d+|versus|comparison|compared|explained|lore|history of|documentary|unboxing|tutorial|guide|tips|cheats?|glitch(es)?|creepypasta|avgn|angry video|nerd|switch|ps4|ps5|xbox one|series x|series s|steam deck|emulat\w*|retroarch|mister|everdrive|analogue|let'?s ?play|lets ?play|livestream|live stream|stream|soundtrack|ost|theme song|remix|cover|piano|guitar|orchestra|parody|meme|ytp|sfm|cosplay|plush|toy|toys|lego|minecraft|roblox|fortnite|mugen|randomizer|challenge|tiger|lcd|handheld|music|upscal\w*|ai|game ?com|no damage|world record|wr|with commentary|commentary by|podcast|interview|behind the scenes|making of|developer|dev diary|switch online|virtual console|nso|mini|classic edition|collection|anthology|compilation|all commercials|every commercial|commercials|ads|movie|film|cartoon|anime|episode|tribute|honest|pitch meeting|cinemassacre|gamegrumps|game grumps|vinesauce|playthrough part|part \d+|pt\.? ?\d+|ep\.? ?\d+|#\d+)\b", re.I)
FOREIGN = re.compile(r"\b(japan|japanese|jpn|jp|cm|famicom|uk|europe|european|aus|australia|australian|german|deutsch|espa[nñ]ol|spanish|french|fran[cç]ais|italian|italiano|brasil|portugu\w*|russian|korean|polski|nederlands|uk advert|pal)\b|[^\x00-\x7f\u2010-\u2027\u2122\u00ae\u00e9]", re.I)
KIND = [('ad', re.compile(r"\b(commercial|tv ?ad|tv spot|advert|advertisement|ad)\b", re.I)), ('at', re.compile(r"\battract\b", re.I)),
        ('tr', re.compile(r"\b(trailer|teaser|promo|preview|reveal|e3)\b", re.I)), ('gp', re.compile(r"\b(gameplay|longplay|playthrough|walkthrough|full game|no commentary|level 1|stage 1|world 1|intro|opening|title screen)\b", re.I))]
GCTX = re.compile(r"\b(video ?games?|videogames?|games?|gameplay|nes|snes|super nintendo|super nes|famicom|nintendo|sega|genesis|mega ?drive|n64|playstation|ps1|psx|psone|ps2|xbox|game ?cube|gcn|dreamcast|saturn|game ?boy|gba|gbc|atari|2600|5200|7800|lynx|jaguar|coleco|colecovision|intellivision|commodore|c64|amiga|ms-?dos|dos|pc|windows|cd-?rom|3do|neo ?geo|arcade|turbografx|turbo ?duo|sega cd|32x|game gear|master system|apple ii|macintosh|computer|software|cartridge|e3|ces|ects|konami|capcom|namco|taito|activision|electronic arts|ea sports|acclaim|ubi ?soft|eidos|square|squaresoft|enix|sierra|lucasarts|origin|microprose|interplay|blizzard|id software|epyx|broderbund|spectrum holobyte|accolade|tengen|ljn|thq|midway|williams|data east|irem|snk|hudson|working designs|psygnosis|ocean|virgin|sunsoft|jaleco|natsume|nintendo power|toys ?r ?us|funcoland|babbage|electronics boutique)\b", re.I)
MOVX = re.compile(r"\b(netflix|hulu|disney\+|amazon prime|prime video|hbo|series|season|episode|paramount|pictures|movie|movies|film|films|in theaters|theatrical|box office|blu-?ray|dvd|starring|cast|director|official teaser|anime|cartoon|fox kids|kids wb|cbs|abc|nbc)\b", re.I)
DUR = {'ad': (8, 240), 'at': (20, 1500), 'tr': (20, 420), 'gp': (60, 40000)}
KW = {'ad': 3.2, 'at': 2.9, 'tr': 2.6, 'gp': 1.6}


LEAD = set("""the official original classic retro vintage old legacy vs tv us usa american english
nes snes famicom genesis mega drive sega nintendo atari arcade n64 ps1 psx playstation ps2 gamecube gcn xbox pc dos msdos ms amiga c64 commodore game boy gameboy gb gbc gba color advance
dreamcast saturn turbografx engine neo geo entertainment system cd master mark lynx jaguar 3do coleco colecovision intellivision apple ii mac macintosh spectrum msx
namco capcom konami taito williams midway irem data east snk hudson square enix ea sports activision epyx broderbund sierra lucasarts id software origin microprose atari games
commercial commercials ad advert trailer teaser gameplay longplay playthrough walkthrough attract mode intro of a an for from 80s 90s 1980s 1990s game video retrospective""".split())
TRAIL = set("""commercial commercials ad advert advertisement spot tv trailer teaser promo preview gameplay longplay playthrough walkthrough attract mode intro opening title screen complete full
no commentary hd 60fps 50fps 30fps 1080p 720p 480p us usa ntsc version ver arcade game video original official e3 launch first look sneak peek cinematic reveal debut
nes snes famicom genesis mega drive sega nintendo atari n64 ps1 psx playstation ps2 gamecube gcn xbox pc dos msdos ms amiga c64 commodore game boy gameboy gb gbc gba color advance dreamcast saturn
turbografx engine neo geo super entertainment system cd master lynx jaguar 3do coleco colecovision intellivision apple mac macintosh spectrum msx windows 95 98
for on from by part level stage round area act zone chapter mission""".split())
MODERN = re.compile(r"\b(wii|wiiware|wii u|3ds|2ds|vc|eshop|ps3|ps vita|vita|360|xbla|psn|steam|gog|ios|android|iphone|ipad|mobile|switch|nso|remaster\w*|remake|reboot|definitive|anniversary|hd collection|collection|reloaded|special edition|director'?s cut|vr)\b", re.I)


def title_ok(gt, vt, year=None):
    g = norm(gt)
    v = norm(vt)
    gs = [w for w in g if w not in STOP]
    if not gs or not v: return False
    if gs[0] not in v: return False
    for i0 in [i for i, w in enumerate(v) if w == g[0] or (g[0] in STOP and w == gs[0])]:
        j = i0
        ok = True
        for w in g:
            if j < len(v) and v[j] == w: j += 1
            elif w in STOP: continue
            else: ok = False; break
        if not ok: continue
        if any(not (x in LEAD or x.isdigit()) for x in v[:i0]): return False
        if j < len(v):
            nx = v[j]
            if not (nx in TRAIL or (nx.isdigit() and len(nx) == 4 and 1970 <= int(nx) <= 2005) or (nx == '1' and not any(w.isdigit() for w in g))): return False
        if year:
            for y in re.findall(r'\b(19[789]\d|20\d\d)\b', vt):
                if int(y) > year + 1: return False
        return True
    return False


def score(c, gm, kind):
    lo, hi = DUR[kind]
    if not (lo <= c['dur'] <= hi): return None
    t = c['t']
    gw = set(w for w in norm(gm['l']) if not w.isdigit())
    tb = re.sub(r'\s+', ' ', ''.join(w for w in re.split(r'(\W+)', t) if w.lower() not in gw))
    if BAD.search(tb): return None
    if FOREIGN.search(t): return None
    if kind in ('ad', 'tr') and re.search(r'\bmega ?(cd|drive)\b|super famicom|pc engine', t, re.I): return None
    if not title_ok(gm['l'], t, int(gm['date'][:4])): return None
    if MODERN.search(tb): return None
    if kind in ('tr', 'ad'):
        gy = int(gm['date'][:4])
        gc = GCTX.search(tb)
        if MOVX.search(tb): return None
        if kind == 'tr' and gy < 1995 and re.search(r'\bofficial\b', t, re.I) and not gc: return None
        if (gm.get('mv') or (kind == 'tr' and gy < 1993)) and not gc: return None
        if gy < 2000 and c['views'] > 1500000 and not gc: return None
        if kind == 'ad' and re.search(r'tv ?spot|trailer', t, re.I) and not gc: return None
    s = KW[kind] + math.log10(c['views'] + 10) * 0.55
    tl = t.lower()
    if gm.get('ps') and any(p.lower().split()[0] in tl for p in gm['ps'][:3]): s += 0.4
    if gm['date'][:4] in t: s += 0.3
    if kind == 'gp' and re.search(r'no commentary|longplay', tl): s += 0.6
    if kind == 'gp' and re.search(r'\b(part|walkthrough)\b', tl): s -= 0.6
    return s


def kind_of(t, want):
    for k, rx in KIND:
        if rx.search(t): return k
    return None


def queries(gm):
    t = gm['l']
    p = gm['ps'][0] if gm.get('ps') else ''
    pq = QP.get(p, p.lower())
    y = int(gm['date'][:4])
    if p == 'ARCADE': return [t + ' arcade attract mode', t + ' arcade commercial', t + ' arcade gameplay', t + ' arcade longplay']
    if p in ('PC', 'AMIGA', 'COMMODORE 64', 'APPLE II', 'MAC', 'ATARI ST', 'ATARI 800'):
        dq = 'dos' if p == 'PC' and y < 1996 else pq
        q = [t + ' ' + dq + ' intro', t + ' commercial', t + ' ' + dq + ' gameplay']
        if y >= 1992: q.append(t + ' trailer')
        q.append(t + ' ' + dq + ' longplay')
        return q
    q = [t + ' ' + pq + ' commercial', t + ' commercial ' + str(y)]
    if y >= 1993: q.append(t + ' ' + pq + ' trailer')
    q += [t + ' ' + pq + ' gameplay', t + ' ' + pq + ' intro', t + ' ' + pq + ' longplay']
    if len(gm.get('ps', [])) > 1 and gm['ps'][1] not in ('ARCADE', p):
        p2 = gm['ps'][1]
        q.append(t + ' ' + QP.get(p2, p2.lower()) + ' commercial')
    return q


EMB = {}


def embok(vid):
    if vid in EMB: return EMB[vid]
    st, raw = http('https://www.youtube.com/oembed?format=json&url=' + urllib.parse.quote('https://www.youtube.com/watch?v=' + vid, safe=''), tries=3, timeout=15)
    ok = st == 200
    EMB[vid] = (ok, 0)
    with LOCK: STAT['emb_ok' if ok else 'emb_%s' % st] += 1
    return EMB[vid]


def harvest_game(gm):
    if left() < 600: return None
    cands = {}
    seen = set()
    for qi, q in enumerate(queries(gm)):
        want = 'gp' if ('gameplay' in q or ' intro' in q) else 'ad' if 'commercial' in q else 'at' if 'attract' in q else 'tr'
        res = search(q)
        with LOCK: STAT['searches'] += 1
        for c in res:
            if c['vid'] in seen: continue
            k = kind_of(c['t'], want)
            if not k: continue
            sc = score(c, gm, k)
            if sc is None: continue
            seen.add(c['vid'])
            cands.setdefault(k, []).append((sc, c))
        time.sleep(0.4 + random.random() * 0.8)
    if not cands and gm.get('ps') and gm['ps'][0] != 'ARCADE':
        for q in (gm['l'] + ' ' + str(gm['date'][:4]) + ' commercial', gm['l'] + ' longplay'):
            for c in search(q):
                if c['vid'] in seen: continue
                k = kind_of(c['t'], 'gp')
                if not k: continue
                sc = score(c, gm, k)
                if sc is None: continue
                seen.add(c['vid'])
                cands.setdefault(k, []).append((sc, c))
            with LOCK: STAT['searches'] += 1
            time.sleep(0.4)
    clips = []
    CAP = {'ad': 3, 'at': 1, 'tr': 2, 'gp': 3}
    for k in ('ad', 'at', 'tr', 'gp'):
        n = 0
        durs = []
        for sc, c in sorted(cands.get(k, []), key=lambda x: -x[0])[:8]:
            if k == 'ad' and any(abs(c['dur'] - x) <= 1 for x in durs) and len(cands.get(k, [])) > CAP[k] + 1: continue
            ok, d = embok(c['vid'])
            if not ok: continue
            clips.append([c['vid'], k, d or c['dur'], c['t'][:90], c['views']])
            durs.append(c['dur'])
            n += 1
            if n >= CAP[k]: break
    with LOCK:
        STAT['games_done'] += 1
        STAT['games_with_clips' if clips else 'games_no_clips'] += 1
        for x in clips: STAT['clip_' + x[1]] += 1
    return clips


CRX = re.compile(r"\b(commercials?|ads|adverts?|tv spots)\b", re.I)
CGX = re.compile(r"\b(video ?games?|nintendo|sega|atari|arcade|playstation|snes|genesis|n64|gaming|game|coleco|intellivision|gameboy|game boy|dreamcast|xbox|gamecube)\b", re.I)


def comps_for_year(y):
    out = []
    seen = set()
    qs = ['%d video game commercials' % y, 'video game commercials %d' % y, '%d video game ads' % y, '%d toy commercials video games' % y]
    if y < 1986: qs += ['%d atari commercials' % y, '%d coleco intellivision commercials' % y]
    elif y < 1990: qs += ['%d nintendo commercials' % y, '%d nes commercials' % y]
    elif y < 1995: qs += ['%d snes commercials' % y, '%d sega genesis commercials' % y]
    elif y < 2000: qs += ['%d n64 commercials' % y, '%d playstation commercials' % y]
    else: qs += ['%d ps2 commercials' % y, '%d gamecube xbox commercials' % y]
    if MODE == 'test': qs = qs[:3]
    for q in qs:
        for c in search(q):
            t = c['t']
            STAT['comp_seen'] += 1
            if c['vid'] in seen or not (120 <= c['dur'] <= 7200): continue
            if not (CRX.search(t) and CGX.search(t)): continue
            yrs = [int(x) for x in re.findall(r'\b(19[789]\d|200\d)\b', t)]
            STAT['comp_dur'] += 1
            if not yrs or max(yrs) > Y1: continue
            cyr = max(yrs)
            STAT['comp_year'] += 1
            if FOREIGN.search(t) or re.search(r'\b(review|reaction|remaster|4k|ai|upscale|toy|cereal|cartoon|movie|music)\b', t, re.I): continue
            seen.add(c['vid'])
            c['cy'] = cyr
            out.append((math.log10(c['views'] + 10), c))
        time.sleep(0.5)
    res = []
    for sc, c in sorted(out, key=lambda x: -x[0])[:16]:
        ok, d = embok(c['vid'])
        if ok: res.append([c['vid'], c['cy'], d or c['dur'], c['t'][:90], c['views']])
        if len(res) >= 10: break
    return res


SPC = [
    ('Starcade game show episode', 1982, r'starcade', 'show'), ('Starcade 1983 episode', 1983, r'starcade', 'show'),
    ('Atari 2600 store demo video', 1981, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Atari dealer demo tape', 1982, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'),
    ('Colecovision demo tape', 1982, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Intellivision demo video', 1980, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'),
    ('Vectrex promo video', 1983, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Atari 7800 promo video', 1986, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'),
    ('Sega Master System promo video', 1987, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Nintendo NES promotional video', 1987, r'promo|vhs|video', 'inf'),
    ('Nintendo Power VHS', 1990, r'nintendo power', 'inf'), ('Super Mario Bros 3 Nintendo Power video', 1990, r'nintendo power|vhs|strategy', 'inf'),
    ('Video Power Johnny Arcade episode', 1990, r'video power', 'show'), ('Nintendo World Championships 1990', 1990, r'world championship', 'show'),
    ('Nick Arcade episode', 1992, r'nick arcade', 'show'), ('GamePro TV episode', 1991, r'gamepro', 'show'),
    ('Super Nintendo promotional VHS 1991', 1991, r'promo|vhs|video', 'inf'), ('Sega Genesis promo VHS', 1990, r'promo|vhs|video', 'inf'),
    ('Sonic the Hedgehog 2 promotional video', 1992, r'promo|vhs|video|special', 'inf'), ('Sega CD infomercial', 1993, r'infomercial|promo', 'inf'),
    ('Philips CD-i infomercial', 1992, r'infomercial|promo|cd-i', 'inf'), ('3DO infomercial', 1994, r'infomercial|promo|3do', 'inf'),
    ('Atari Jaguar infomercial', 1994, r'infomercial|promo|jaguar', 'inf'), ('Donkey Kong Country Exposed', 1994, r'exposed', 'inf'),
    ('Star Fox Nintendo Power VHS', 1993, r'nintendo power|vhs|promo', 'inf'), ('Sega Channel promo video', 1994, r'sega channel', 'inf'),
    ('Sega Saturn promo video 1995', 1995, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Virtual Boy promo video', 1995, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'),
    ('PlayStation demo video 1995', 1995, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Nintendo 64 promotional VHS', 1996, r'promo|vhs|video', 'inf'),
    ('Nintendo 64 kiosk demo', 1996, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Electric Playground episode', 1997, r'electric playground', 'show'),
    ('Pokemon Nintendo Power VHS', 1998, r'nintendo power|vhs|promo', 'inf'), ('Game Boy Color promo video', 1998, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'),
    ('Sega Dreamcast promo video 1999', 1999, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Judgment Day video game show 1999', 1999, r'judgment day', 'show'),
    ('PlayStation 2 promo video 2000', 2000, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Xbox promo VHS 2001', 2001, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'),
    ('Nintendo GameCube promo video 2001', 2001, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'), ('Game Boy Advance promo video', 2001, r'store demo|dealer|kiosk|promo\w*|sales|vhs|demo (video|tape|vhs|disc)|video tape', 'inf'),
    ('GameSpot TV episode', 2002, r'gamespot', 'show'), ('Cheat Pringles Gamer Cheat episode', 2003, r'cheat', 'show'),
    ('X-Play 2003 episode', 2003, r'x-?play', 'show'), ('Electronic Gaming Monthly video 1993', 1993, r'egm|electronic gaming', 'inf'),
    ('Sega Visions VHS', 1992, r'sega visions|vhs', 'inf'), ('Nintendo Super Power Supplies catalog video', 1993, r'nintendo|power', 'inf'),
]
SPBAD = re.compile(r"\b(review|reaction|reacts?|remaster\w*|4k|ai|upscal\w*|cartoon|movie|film|music|blockbuster|parody|ytp|documentary|retrospective|history of|unboxing|let'?s ?play|podcast|tribute|switch|ps4|ps5|meme|compilation of fails|fan ?made|remake|speedrun|top \d+|party|demo ?scene|scene|homebrew|native|real hardware|on real|collection|cartridge|rom|emulat\w*|mister|everdrive|new game)\b", re.I)
SPK = re.compile(r"\b(infomercial|promo|promotional|vhs|demo|dealer|sales video|in-?store|kiosk|special|exposed|episode|show|tv|tape)\b", re.I)


def specials():
    out = []
    seen = set()
    L = SPC if MODE != 'test' else SPC[:6]
    for yy in range(Y0, Y1 + 1):
        if MODE == 'test': break
        L = L + [('%d video game infomercial' % yy, -yy, r'infomercial|promo', 'inf'), ('%d video game promo vhs' % yy, -yy, r'promo\w*|vhs|store demo|kiosk|sales', 'inf')]
    for q, y0, must, kind in L:
        if left() < 300: break
        strict = y0 < 0
        y0 = abs(y0)
        got = []
        for c in search(q):
            t = c['t']
            with LOCK: STAT['sp_seen'] += 1
            if c['vid'] in seen or not (150 <= c['dur'] <= 4200): continue
            if not re.search(must, t, re.I) or not SPK.search(t): continue
            if FOREIGN.search(t) or SPBAD.search(t): continue
            if strict and not CGX.search(t): continue
            yrs = [int(x) for x in re.findall(r'\b(19[789]\d|200\d)\b', t)]
            if strict and not yrs: continue
            if yrs and (max(yrs) > Y1 or max(yrs) < y0 - 2): continue
            if any(int(x) > 2005 for x in re.findall(r'\b(20[1-9]\d)\b', t)): continue
            cy = max(yrs) if yrs else y0
            got.append((math.log10(c['views'] + 10), c, cy))
        n = 0
        for sc, c, cy in sorted(got, key=lambda x: -x[0]):
            if c['vid'] in seen: continue
            ok, d = embok(c['vid'])
            if not ok: continue
            seen.add(c['vid'])
            out.append([c['vid'], cy, d or c['dur'], c['t'][:90], c['views'], kind])
            with LOCK: STAT['sp_' + kind] += 1
            n += 1
            if n >= (4 if kind == 'show' else 3): break
        time.sleep(0.5 + random.random())
    return out


GI = {}
PLAUNCH = {'NES': 1985, 'SUPER NES': 1991, 'GENESIS': 1989, 'NINTENDO 64': 1996, 'PLAYSTATION': 1995, 'PLAYSTATION 2': 2000, 'GAMECUBE': 2001, 'XBOX': 2001, 'DREAMCAST': 1999, 'SATURN': 1995,
           'GAME BOY': 1989, 'GAME BOY COLOR': 1998, 'GAME BOY ADVANCE': 2001, 'NINTENDO DS': 2004, 'PSP': 2005, 'TURBOGRAFX-16': 1989, 'SEGA CD': 1992, 'SEGA 32X': 1994, 'ATARI 2600': 1977,
           'ATARI 5200': 1982, 'ATARI 7800': 1986, 'ATARI LYNX': 1989, 'ATARI JAGUAR': 1993, 'COLECOVISION': 1982, 'INTELLIVISION': 1979, 'MASTER SYSTEM': 1986, 'GAME GEAR': 1991, 'NEO GEO': 1990,
           '3DO': 1993, 'VIRTUAL BOY': 1995, 'PC': 1981, 'MAC': 1984, 'AMIGA': 1985, 'COMMODORE 64': 1982, 'APPLE II': 1977, 'ATARI 800': 1979, 'ATARI ST': 1985, 'VECTREX': 1982, 'ODYSSEY 2': 1978,
           'ZX SPECTRUM': 1982, 'MSX': 1983, 'AMSTRAD CPC': 1984, 'TRS-80': 1977, 'VIC-20': 1980, 'CD-I': 1991, 'N-GAGE': 2003, 'SG-1000': 1983, 'ARCADE': 1971}
CPL = [(r'\b(snes|super nintendo|super nes|super famicom)\b', 'SUPER NES'), (r'\b(nes|famicom|nintendo entertainment)\b', 'NES'), (r'\b(genesis|mega ?drive)\b', 'GENESIS'),
       (r'\b(n64|nintendo 64)\b', 'NINTENDO 64'), (r'\b(ps2|playstation 2)\b', 'PLAYSTATION 2'), (r'\b(ps1|psx|playstation)\b', 'PLAYSTATION'), (r'\b(gamecube|gcn)\b', 'GAMECUBE'),
       (r'\bxbox\b', 'XBOX'), (r'\bdreamcast\b', 'DREAMCAST'), (r'\bsaturn\b', 'SATURN'), (r'\b(gba|game boy advance)\b', 'GAME BOY ADVANCE'), (r'\b(gbc|game boy color)\b', 'GAME BOY COLOR'),
       (r'\b(game ?boy|gb)\b', 'GAME BOY'), (r'\b(turbografx|pc engine)\b', 'TURBOGRAFX-16'), (r'\b(sega cd|mega cd)\b', 'SEGA CD'), (r'\bmaster system\b', 'MASTER SYSTEM'),
       (r'\bgame gear\b', 'GAME GEAR'), (r'\b(atari 2600|2600)\b', 'ATARI 2600'), (r'\bcolecovision\b', 'COLECOVISION'), (r'\bintellivision\b', 'INTELLIVISION'),
       (r'\b(arcade|attract)\b', 'ARCADE'), (r'\b(c64|commodore 64)\b', 'COMMODORE 64'), (r'\bamiga\b', 'AMIGA'), (r'\b(pc|dos|ms-dos|windows)\b', 'PC'), (r'\bneo ?geo\b', 'NEO GEO')]


def fixplat(g, clips):
    y = int(g['date'][:4])
    ps = [p for p in g.get('ps', []) if PLAUNCH.get(p, 0) <= y + 1]
    cnt = collections.Counter()
    for c in clips:
        for rx, p in CPL:
            if re.search(rx, c[3], re.I) and PLAUNCH.get(p, 0) <= y + 1: cnt[p] += 1; break
    for p, _ in cnt.most_common():
        if p in ps: ps.remove(p)
        ps.insert(0, p) if p == cnt.most_common(1)[0][0] else ps.append(p)
    return ps




def main():
    if os.environ.get('SPONLY'):
        sp = specials()
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with gzip.open(OUT, 'wt') as f: json.dump({'v': 1, 'made': datetime.date.today().isoformat(), 'games': [], 'comps': [], 'sp': sp, 'miss': [], 'stat': dict(STAT)}, f, separators=(',', ':'))
        print('wrote specials', len(sp), dict(STAT))
        return
    years = list(range(Y0, Y1 + 1)) if MODE != 'test' else [y for y in (1985, 1991, 1998) if Y0 <= y <= Y1]
    sel = []
    for y in years:
        G = games_for_year(y)
        print('year', y, 'candidates', len(G), flush=True)
        for g in G: GI[g['q']] = g
        details(G)
        keep = []
        for g in G:
            d, p = pick_date(g)
            if not d or not (Y0 <= int(d[:4]) <= Y1): continue
            if int(d[:4]) != y: continue
            ps = []
            for l in g.get('pl', []):
                s = pshort(l)
                if s and s not in ps: ps.append(s)
            for x in g.get('fp', {}):
                if x and x not in ps: ps.append(x)
            ps = [x for x in ps if not g.get('fp', {}).get(x) or g['fp'][x][:4] <= str(int(d[:4]) + 1)]
            ps.sort(key=lambda s: PREF.index(s) if s in PREF else 99)
            if g.get('dpl'):
                if g['dpl'] in ps: ps.remove(g['dpl'])
                ps.insert(0, g['dpl'])
            if ps and ps[0] == 'ARCADE':
                hp = [x for x in ps[1:] if not g.get('fp', {}).get(x) or g['fp'][x][:4] <= str(int(d[:4]) + 2)]
                if hp: ps.remove(hp[0]); ps.insert(0, hp[0])
            g['date'], g['prec'], g['ps'] = d, p, ps
            keep.append(g)
        keep.sort(key=lambda g: -g['sl'])
        home = [g for g in keep if any(p != 'ARCADE' for p in g['ps'])]
        arc = [g for g in keep if g['ps'] and all(p == 'ARCADE' for p in g['ps'])]
        k = kper(y)
        take = home[:k] + arc[:max(2, k // 10)]
        sel += take
        print('  kept', len(take), 'home', len(home[:k]), 'arcade', len(arc[:max(2, k // 10)]), flush=True)
    random.seed(7)
    order = sorted(sel, key=lambda g: -g['sl'])
    print('games', len(order), flush=True)
    res = {}
    with ThreadPoolExecutor(THREADS) as ex:
        for g, clips in zip(order, ex.map(harvest_game, order)):
            if clips: res[g['q']] = clips
    comps = []
    cs = set()
    for y in (years if MODE != 'test' else years[:1]):
        if left() < 400: break
        for c in comps_for_year(y):
            if c[0] not in cs: cs.add(c[0]); comps.append(c)
    games = []
    byk = {}
    for g in order:
        if g['q'] not in res: continue
        k = ' '.join(norm(g['l']))
        o = byk.get(k)
        if o and abs(int(o[1][:4]) - int(g['date'][:4])) <= 2:
            have = set(c[0] for c in o[5])
            o[5] += [c for c in res[g['q']] if c[0] not in have]
            STAT['dupe_merged'] += 1
            continue
        row = [g['l'], g['date'], g['prec'], fixplat(g, res[g['q']])[:4], g['sl'], res[g['q']], g['q'], sorted(set(g.get('ge', [])))[:4], g.get('mv', 0)]
        byk[k] = row
        games.append(row)
    games.sort(key=lambda x: x[1])
    miss = [[g['l'], g['date'], g['sl']] for g in order if g['q'] not in res][:150]
    o = {'v': 1, 'made': datetime.date.today().isoformat(), 'games': games, 'comps': comps, 'miss': miss, 'stat': dict(STAT)}
    if MODE == 'test':
        print('stat', dict(STAT))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with gzip.open(OUT, 'wt') as f: json.dump(o, f, separators=(',', ':'))
    print('wrote', len(games), 'games', len(comps), 'comps', dict(STAT))


if __name__ == '__main__':
    main()
    sys.stdout.flush()
    os._exit(0)
