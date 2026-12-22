"""ゲームごとのページ（steam/games/{slug}.html）を作る。いまは見本の段階で、SLUGS にある作品だけを出力する。"""
import json
import math
from collections import Counter
from datetime import date, timedelta
from html import escape
from pathlib import Path

ROOT = Path(__file__).parent
SITE = ROOT / "steam"
SLUGS = ["disco-elysium"]
MONTHS_EN = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
W, H, L, R, T, B = 760, 260, 92, 14, 16, 30


def yen(v):
    return f"¥{v // 100:,}"


def md(d):
    return f"{d.year}/{d.month}/{d.day}"


def periods(records):
    """毎日の記録を、同じ値段が続いた期間にまとめる。記録が抜けた日をまたぐときは分けて gap を付ける（前後が同じ値段なら10日までは続きとみなす）"""
    out = []
    for r in records:
        if not r.get("price_final"):
            continue
        d = date.fromisoformat(r["date"])
        gap = bool(out) and (d - out[-1]["end"]).days > (10 if out[-1]["price"] == r["price_final"] else 3)
        if out and not gap and out[-1]["price"] == r["price_final"]:
            out[-1]["end"] = d
        else:
            out.append({"start": d, "end": d, "price": r["price_final"], "off": r.get("discount_percent") or 0, "gap": gap})
    return out


def period_text(p, ps):
    """始まりや終わりの日を記録していない期間は、分かる側だけを書く"""
    i = ps.index(p)
    start = "" if i == 0 or p["gap"] else md(p["start"])
    end = "" if p is ps[-1] or ps[i + 1]["gap"] else (f'{p["end"].month}/{p["end"].day}' if start and p["start"].year == p["end"].year else md(p["end"]))
    return f"{start} 〜 {end}".strip()


def nice_step(top):
    raw = top / 4
    p = 10 ** math.floor(math.log10(raw))
    return next(m * p for m in (1, 2, 2.5, 5, 10) if m * p >= raw)


def chart(ps, lang="ja"):
    d0, d1 = ps[0]["start"], ps[-1]["end"]
    top = max(p["price"] for p in ps) / 100
    step = nice_step(top)
    ymax = step * math.ceil(top / step)
    x = lambda d: L + (W - L - R) * (d - d0).days / max(1, (d1 - d0).days)
    y = lambda v: T + (H - T - B) * (1 - v / ymax)
    grid = ""
    v = 0
    while v <= ymax:
        grid += f'<line x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}" class="grid"/><text x="{L - 8}" y="{y(v) + 4:.1f}" text-anchor="end">¥{v:,.0f}</text>'
        v += step
    m = date(d0.year, d0.month, 1)
    while m <= d1:
        if m >= d0 and (m.month % 2 == 1 or (d1 - d0).days < 150):
            grid += f'<text x="{x(m):.1f}" y="{H - 8}" text-anchor="middle">{MONTHS_EN[m.month - 1] if lang == "en" else f"{m.month}月"}</text>'
        m = (m + timedelta(days=32)).replace(day=1)
    path = ""
    for i, p in enumerate(ps):
        path += f'{"M" if not i or p["gap"] else "L"}{x(p["start"]):.1f},{y(p["price"] / 100):.1f}'
        end = ps[i + 1]["start"] if i + 1 < len(ps) and not ps[i + 1]["gap"] else p["end"]
        path += f'L{x(end):.1f},{y(p["price"] / 100):.1f}'
    data = [[(p["start"] - d0).days, p["price"] // 100, p["off"], (p["end"] - d0).days] for p in ps]
    last = ps[-1]
    return f'''<div class="price-chart" data-start="{d0}" data-days="{(d1 - d0).days}" data-ymax="{ymax:g}" data-periods='{json.dumps(data)}'>
<svg viewBox="0 0 {W} {H}" role="img" aria-label="{f"Price history, {md(d0)} to {md(d1)}" if lang == "en" else f"{md(d0)}から{md(d1)}までの値段の推移"}">
{grid}<path d="{path}" class="price-line"/>
<circle cx="{x(last["end"]):.1f}" cy="{y(last["price"] / 100):.1f}" r="5" class="price-dot"/>
<g class="hover" visibility="hidden"><line y1="{T}" y2="{H - B}" class="cross"/><circle r="5" class="price-dot"/></g></svg>
<div class="chart-tip" hidden></div></div>'''


def low_text(months, lang="ja"):
    """app.js の lowText と同じ言い方"""
    y = months // 12
    if lang == "en":
        return f"{y}-year low" if y else f"{months}-month low"
    return f"{y}年で最安" if y else f"{months}か月で最安"


def similar(game, games, n=4):
    """タグの重なりで似た作品を選ぶ。本棚の中で珍しいタグほど重く見る"""
    df = Counter(t for g in games for t in set(g.get("tags_ja") or []))
    mine = set(game.get("tags_ja") or [])
    score = lambda g: sum(1 / df[t] for t in mine & set(g.get("tags_ja") or []))
    pool = [g for g in games if g is not game and not g.get("tool") and not g.get("coming_soon") and (g.get("required_age") or 0) < 18]
    return [g for g in sorted(pool, key=score, reverse=True)[:n] if score(g) > 0]


def sale_table(ps, lang="ja"):
    sales = [p for p in ps if p["off"]]
    if not sales:
        return ""
    prices = {p["price"] for p in sales}
    low = min(prices) if len(prices) > 1 else None  # 毎回同じ値段なら目印を付けない
    head = ("Period", "Discount", "Price") if lang == "en" else ("期間", "割引", "値段")
    rows = "".join(f'<tr{" class=low" if p["price"] == low else ""}><td>{period_text(p, ps).replace("〜", "–") if lang == "en" else period_text(p, ps)}</td><td>-{p["off"]}%</td><td>{yen(p["price"])}</td></tr>' for p in reversed(sales))
    return f'''<h2>{"Past sales" if lang == "en" else "セールの記録"}</h2>
<table class="sale-table"><thead><tr>{"".join(f"<th>{h}</th>" for h in head)}</tr></thead><tbody>{rows}</tbody></table>'''


def price_section(g, records, lang="ja"):
    """記事ページの本文のあとに置く、今の値段・推移・セールの記録"""
    ps = periods(records)
    if not ps or g.get("is_free") or not g.get("price_final") or (ps[-1]["end"] - ps[0]["start"]).days < 14:
        return ""
    return f'''<section class="price-section">
<h2>{"Price history" if lang == "en" else "値段の推移"}</h2>
{price_html(g, lang)}
{chart(ps, lang)}
{sale_table(ps, lang)}
</section>
{CHART_JS}'''


def price_html(g, lang="ja"):
    off = g.get("discount_percent") or 0
    s = f'<span class="discount-badge">-{off}%</span>' if off else ""
    s += f'<span class="price-final">{"無料" if g.get("is_free") else yen(g["price_final"])}</span>'
    if off:
        s += f'<span class="price-original">{yen(g["price_initial"])}</span>'
    if g.get("low_months"):
        s += f'<span class="low-stamp">{low_text(g["low_months"], lang)}</span>'
    return f'<span class="price-row">{s}</span>'


def render(g, games, history, labels, head, foot):
    name = g["name_ja"].strip()
    ps = periods(history.get(str(g["appid"]), []))
    low = min(p["price"] for p in ps)
    pct = round(100 * g["total_positive"] / g["total_reviews"])
    faces = "".join(f'<img src="../img/{k}.png" alt="{n}" class="recommend-avatar">' for k, n in (("scala", "Dr.スカラ"), ("kotori", "ことり"))
                    if (g.get("by") or "scala") in (k, "both"))
    langs = (g.get("supported_languages") or "").split("<br>")[0]
    facts = [("レビュー", f'{labels.get(g["review_score_desc"], "")}（{pct}%）'),
             ("発売日", g["release_date_ja"]), ("開発", "、".join(g.get("developers") or [])),
             ("日本語", "対応" if "日本語" in langs else "非対応"),
             ("対応OS", "、".join(n for k, n in (("windows", "Windows"), ("mac", "Mac"), ("linux", "Linux")) if (g.get("platforms") or {}).get(k)))]
    cards = "".join(f'''<a href="https://store.steampowered.com/app/{s["appid"]}/" target="_blank" rel="noopener" class="wishlist-card"><img src="{s["header_image"]}" alt="" class="wishlist-img" loading="lazy" width="460" height="215"><div class="wishlist-body"><p class="game-genre-line">{escape(s.get("comment") or "")}</p><h3 class="wishlist-name">{escape(s["name_ja"].strip())}</h3>{price_html(s)}</div></a>''' for s in similar(g, games))
    title = f"{name}のセールと最安値"
    desc = f"{name}（{g.get('comment', '')}）のSteamでの値段の推移とセールの記録。{md(ps[0]['start'])}からの最安値は{yen(low)}。"
    return head.format(title=escape(title), desc=escape(desc), slug=g["slug"], image=g["header_image"], name=escape(name)) + f'''
<div class="game-hero">
  <div class="game-hero-img"><img src="{g["header_image"]}" alt="{escape(name)}" width="460" height="215"></div>
  <div class="game-hero-body">
    <p class="featured-eyebrow">{escape(g.get("comment") or "")}</p>
    <h1 class="featured-name">{escape(name)}</h1>
    <div class="recommend-badges"><span class="curator-stamp">{faces}</span><span class="recommend-badge {"recommend-niche" if g.get("recommend") == "niche" else ""}">{"同好の士におすすめ" if g.get("recommend") == "niche" else "みんなにおすすめ"}</span></div>
    {price_html(g)}
    <a href="https://store.steampowered.com/app/{g["appid"]}/" target="_blank" rel="noopener" class="featured-cta">Steamで見る</a>
  </div>
</div>
<p class="game-lead">{escape(g["short_description_ja"])}</p>
<dl class="game-facts">{"".join(f"<div><dt>{k}</dt><dd>{escape(str(v))}</dd></div>" for k, v in facts)}</dl>
<h2>値段の推移</h2>
{chart(ps)}
{sale_table(ps)}
<h2>似たゲーム</h2>
<div class="wishlist-grid">{cards}</div>
''' + foot


CHART_JS = '''<script>
document.querySelectorAll('.price-chart').forEach(el => {
  const svg = el.querySelector('svg'), hover = el.querySelector('.hover'), tip = el.querySelector('.chart-tip');
  const P = JSON.parse(el.dataset.periods), days = +el.dataset.days, ymax = +el.dataset.ymax, start = new Date(el.dataset.start + 'T00:00:00');
  const hide = () => { hover.setAttribute('visibility', 'hidden'); tip.hidden = true; };
  svg.addEventListener('pointerleave', hide);
  svg.addEventListener('pointermove', e => {
    const b = svg.getBoundingClientRect(), k = b.width / 760;
    const day = Math.max(0, Math.min(days, Math.round(((e.clientX - b.left) / k - 92) / 654 * days)));
    const p = P.filter(q => q[0] <= day).pop();
    if (day > p[3] + 1) return hide();
    const x = 92 + 654 * day / days, y = 16 + 214 * (1 - p[1] / ymax);
    hover.setAttribute('visibility', 'visible');
    const l = hover.querySelector('line'), c = hover.querySelector('circle');
    l.setAttribute('x1', x); l.setAttribute('x2', x); c.setAttribute('cx', x); c.setAttribute('cy', y);
    const d = new Date(start); d.setDate(d.getDate() + day);
    tip.textContent = `${d.getMonth() + 1}/${d.getDate()}  ¥${p[1].toLocaleString()}${p[2] ? `  -${p[2]}%` : ''}`;
    tip.hidden = false;
    tip.style.left = Math.max(60, Math.min(b.width - 60, x * k)) + 'px'; tip.style.top = y * k + 'px';
  });
});
</script>'''

HEAD = '''<!DOCTYPE html>
<html lang="ja" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | すばらしきSteamゲームの本棚</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="https://steam.subara3.com/games/{slug}.html">
<meta name="theme-color" content="#6ba9f0">
<link rel="icon" type="image/png" href="../img/icon.png">
<link rel="apple-touch-icon" href="../img/icon.png">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc}">
<meta property="og:image" content="{image}">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=LINE+Seed+JP:wght@400;700;800&display=swap">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css">
<link rel="stylesheet" href="../style.css">
</head>
<body class="article-page game-page">
<header class="article-masthead container"><a href="../" class="mini-brand">すばらしきSteamゲームの本棚</a><nav class="mini-nav"><a href="../articles/about.html">このサイトについて</a></nav></header>
<main class="container article-main">
<nav class="breadcrumb"><a href="../">トップ</a><span aria-hidden="true">/</span><span aria-current="page">{name}</span></nav>'''
FOOT = '''<p class="back-to-shelf"><a href="../">&larr; 本棚にもどる</a></p>
</main>
''' + CHART_JS + '''
</body></html>'''

if __name__ == "__main__":
    games = json.loads((SITE / "data/games.json").read_text(encoding="utf-8"))["games"]
    history = json.loads((SITE / "data/history.json").read_text(encoding="utf-8"))
    labels = json.loads((ROOT / "templates/i18n.json").read_text(encoding="utf-8"))["reviewScoreJa"]
    (SITE / "games").mkdir(exist_ok=True)
    for g in games:
        if g["slug"] in SLUGS:
            (SITE / "games" / f'{g["slug"]}.html').write_text(render(g, games, history, labels, HEAD, FOOT), encoding="utf-8")
            print(g["slug"], [(str(p["start"]), str(p["end"]), p["price"] // 100, p["off"]) for p in periods(history[str(g["appid"])])])
