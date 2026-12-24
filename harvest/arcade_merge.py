import glob, gzip, json, os, re, sys, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODE = os.environ.get('MODE', 'full')
BASE = os.path.join(ROOT, 'catalog', 'arcade.json.gz')
OUT = os.path.join(ROOT, 'catalog', 'arcade_test.json.gz' if MODE == 'test' else 'arcade.json.gz')
PARTS = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'parts')


def norm(s):
    return re.sub(r'[^a-z0-9]+', ' ', (s or '').lower()).strip()


def load(p):
    with gzip.open(p, 'rt') as f: return json.load(f)


base = load(BASE) if os.path.exists(BASE) else {'games': [], 'comps': [], 'sp': []}
games, byq, byk = [], {}, {}
for g in base.get('games', []):
    games.append(g)
    if len(g) > 6 and g[6]: byq[g[6]] = g
    byk[(norm(g[0]), g[1][:4])] = g
comps = {c[0]: c for c in base.get('comps', [])}
sp = {c[0]: c for c in base.get('sp', [])}
stat = {'base_games': len(games), 'base_clips': sum(len(g[5]) for g in games)}
files = sorted(glob.glob(os.path.join(PARTS, '**', 'arcade_part_*_%s.json.gz' % MODE), recursive=True))
for p in files:
    o = load(p)
    for g in o.get('games', []):
        h = byq.get(g[6]) if len(g) > 6 and g[6] else None
        if not h: h = byk.get((norm(g[0]), g[1][:4]))
        if h:
            have = set(c[0] for c in h[5])
            add = [c for c in g[5] if c[0] not in have]
            h[5] += add
            stat['clips_added'] = stat.get('clips_added', 0) + len(add)
            if len(g) > 7 and len(h) > 7 and not h[7]: h[7] = g[7]
            if len(g) > 8:
                while len(h) < 9: h.append(0)
                h[8] = g[8]
        else:
            games.append(g)
            if len(g) > 6 and g[6]: byq[g[6]] = g
            byk[(norm(g[0]), g[1][:4])] = g
            stat['games_added'] = stat.get('games_added', 0) + 1
            stat['clips_added'] = stat.get('clips_added', 0) + len(g[5])
    for c in o.get('comps', []): comps.setdefault(c[0], c)
    for c in o.get('sp', []): sp.setdefault(c[0], c)
    for k, v in (o.get('stat') or {}).items():
        if isinstance(v, int): stat['p_' + k] = stat.get('p_' + k, 0) + v
games.sort(key=lambda x: x[1])
stat['parts'] = len(files)
stat['games'] = len(games)
stat['clips'] = sum(len(g[5]) for g in games)
stat['comps'] = len(comps)
stat['sp'] = len(sp)
out = {'v': 1, 'made': datetime.date.today().isoformat(), 'games': games, 'comps': list(comps.values()), 'sp': list(sp.values()), 'miss': base.get('miss', []), 'stat': stat}
with gzip.open(OUT, 'wt') as f: json.dump(out, f, separators=(',', ':'))
print(json.dumps({k: v for k, v in stat.items() if not k.startswith('p_') or k in ('p_cool', 'p_searches', 'p_games_done', 'p_games_with_clips', 'p_sp_inf', 'p_sp_show', 'p_yt_search_200', 'p_yt_search_403', 'p_httpfail')}))
