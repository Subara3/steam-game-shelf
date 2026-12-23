"""
サイトビルダー: data/snapshots/ + content/*.md → site/ に静的サイトを生成。
stdlib のみ使用。Markdown は簡易パーサーで変換。
"""

import json
import re
import shutil
import urllib.request
from datetime import date, datetime
from pathlib import Path

from game_pages import price_section

BASE_DIR = Path(__file__).resolve().parent
SNAPSHOTS_DIR = BASE_DIR / "data" / "snapshots"
CONTENT_DIR = BASE_DIR / "content"
CONTENT_EN_DIR = BASE_DIR / "content" / "en"
SITE_DIR = BASE_DIR / "steam"
GAMES_PATH = BASE_DIR / "games.json"
TEMPLATE_DIR = BASE_DIR / "templates"
HISTORY_CACHE_PATH = BASE_DIR / "data" / "history-cache.json"
BUILD_SCRIPT_PATH = Path(__file__).resolve()
# CSS のキャッシュバスター（記事ページ・トップ共通）
BUILD_VER = datetime.now().strftime("%Y%m%d%H%M")


def load_game_list() -> list[dict]:
    with open(GAMES_PATH, encoding="utf-8") as f:
        return json.load(f)["games"]


def load_latest_snapshot() -> dict | None:
    """最新の日次スナップショットを読み込む"""
    files = sorted(SNAPSHOTS_DIR.glob("2*-*-*.json"), reverse=True)
    if not files:
        return None
    with open(files[0], encoding="utf-8") as f:
        return json.load(f)


def load_price_history() -> dict:
    """全日次スナップショットから価格履歴を構築（キャッシュ付き）"""
    cache = {"files_processed": [], "history": {}}
    if HISTORY_CACHE_PATH.exists():
        try:
            with open(HISTORY_CACHE_PATH, encoding="utf-8") as f:
                cache = json.load(f)
        except (json.JSONDecodeError, KeyError):
            cache = {"files_processed": [], "history": {}}

    processed = set(cache.get("files_processed", []))
    history = cache.get("history", {})
    new_files = 0

    for f in sorted(SNAPSHOTS_DIR.glob("2*-*-*.json")):
        if f.name in processed:
            continue
        with open(f, encoding="utf-8") as fh:
            snap = json.load(fh)
        date = snap.get("date", "")
        for game in snap.get("games", []):
            appid = str(game["appid"])
            if appid not in history:
                history[appid] = []
            history[appid].append({
                "date": date,
                "price_final": game.get("price_final", 0),
                "discount_percent": game.get("discount_percent", 0),
            })
        processed.add(f.name)
        new_files += 1

    if new_files > 0:
        cache["files_processed"] = sorted(processed)
        cache["history"] = history
        with open(HISTORY_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        print(f"  価格履歴キャッシュ更新: {new_files}件の新規スナップショット")
    else:
        print(f"  価格履歴キャッシュ使用: 新規スナップショットなし")

    return history


def parse_markdown_frontmatter(text: str) -> tuple[dict, str]:
    """--- で囲まれたフロントマターとMarkdown本文を分離"""
    meta = {}
    body = text
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n(.*)', text, re.DOTALL)
    if match:
        for line in match.group(1).splitlines():
            if ":" in line:
                key, val = line.split(":", 1)
                key = key.strip()
                val = val.strip()
                # 簡易配列パース [a, b, c]
                if val.startswith("[") and val.endswith("]"):
                    val = [v.strip().strip('"').strip("'") for v in val[1:-1].split(",")]
                meta[key] = val
        body = match.group(2)
    return meta, body


DIALOGUE_CHARS = {
    "scala": {"name_ja": "Dr.スカラ", "name_en": "Dr. Scala", "img": "img/scala.png", "side": "left"},
    "kotori": {"name_ja": "ことり", "name_en": "Kotori", "img": "img/kotori.png", "side": "right"},
}


def inline_markdown(text: str) -> str:
    """インラインMarkdown変換"""
    text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'\*(.+?)\*', r'<em>\1</em>', text)
    text = re.sub(r'\[(.+?)\]\((.+?)\)', r'<a href="\2">\1</a>', text)
    return text


PET_SAFETY_LABELS = {
    "ja": {
        "safe": "犬猫の無事度：無事",
        "none": "犬猫の無事度：そもそも登場しない",
        "mild": "犬猫の無事度：無事ではない（軽度）",
        "severe": "犬猫の無事度：無事ではない（深刻）",
    },
    "en": {
        "safe": "Pet Safety: Safe",
        "none": "Pet Safety: Not applicable",
        "mild": "Pet Safety: Some concern (mild)",
        "severe": "Pet Safety: Some concern (severe)",
    },
}


def simple_markdown_to_html(md: str, lang: str = "ja", img_prefix: str = "../", pet_safety: str = "") -> str:
    """最低限のMarkdown→HTML変換（対話記法・プロフィール記法対応）

    対話記法: > キャラID: セリフ
    例: > scala: やあ、今日のセール情報だよ
        > kotori: わー、安くなってますね！

    プロフィール記法: >> キャラID 〜 <<
    例: >> scala
        プロフィール本文
        <<
    """
    lines = md.split("\n")
    html_lines = []
    in_paragraph = False
    in_profile = False
    in_pet_safety = False
    profile_char = None
    profile_lines = []

    def close_paragraph():
        nonlocal in_paragraph
        if in_paragraph:
            html_lines.append("</p>")
            in_paragraph = False

    def close_pet_safety():
        nonlocal in_pet_safety
        if in_pet_safety:
            html_lines.append("</div>")
            in_pet_safety = False

    for line in lines:
        stripped = line.strip()

        # プロフィール開始: >> scala / >> kotori
        profile_start = re.match(r'^>>\s*(scala|kotori)\s*$', stripped)
        if profile_start:
            close_paragraph()
            in_profile = True
            profile_char = profile_start.group(1)
            profile_lines = []
            continue

        # プロフィール終了: <<
        if stripped == "<<" and in_profile:
            char = DIALOGUE_CHARS[profile_char]
            name = char[f"name_{lang}"]
            full_img = char["img"].replace(".png", "-full.png")
            paras = []
            buf = []
            for pl in profile_lines:
                if pl.strip() == "":
                    if buf:
                        paras.append(" ".join(buf))
                        buf = []
                else:
                    buf.append(inline_markdown(pl.strip()))
            if buf:
                paras.append(" ".join(buf))
            body_html = "".join(f"<p>{p}</p>" for p in paras)
            html_lines.append(
                f'<div class="profile-card">'
                f'<img src="{img_prefix}{full_img}" alt="{name}" class="profile-img">'
                f'<div class="profile-info">'
                f'<div class="profile-name">{name}</div>'
                f'<div class="profile-text">{body_html}</div>'
                f'</div></div>'
            )
            in_profile = False
            profile_char = None
            profile_lines = []
            continue

        if in_profile:
            profile_lines.append(line)
            continue

        # 対話記法: > scala: セリフ  / > kotori: セリフ
        dialogue_match = re.match(r'^>\s*(scala|kotori)\s*:\s*(.+)', stripped)
        if dialogue_match:
            close_paragraph()
            char_id = dialogue_match.group(1)
            text = inline_markdown(dialogue_match.group(2).strip())
            char = DIALOGUE_CHARS[char_id]
            name = char[f"name_{lang}"]
            side = char["side"]
            html_lines.append(
                f'<div class="dialogue dialogue-{side}">'
                f'<img src="{img_prefix}{char["img"]}" alt="{name}" class="dialogue-avatar">'
                f'<div class="dialogue-bubble">'
                f'<span class="dialogue-name">{name}</span>'
                f'{text}'
                f'</div></div>'
            )
            continue

        # Steam OGP カード: !steam[appid](ゲーム名)
        steam_match = re.match(r'^!steam\[(\d+)\]\((.+?)\)\s*$', stripped)
        if steam_match:
            close_paragraph()
            s_appid = steam_match.group(1)
            s_name = steam_match.group(2)
            html_lines.append(
                f'<a href="https://store.steampowered.com/app/{s_appid}/" target="_blank" class="steam-ogp-card">'
                f'<img src="https://cdn.akamai.steamstatic.com/steam/apps/{s_appid}/header.jpg" alt="{s_name}" class="steam-ogp-img">'
                f'<span class="steam-ogp-name">{s_name}</span>'
                f'</a>'
            )
            continue

        # 画像: ![alt](src)
        img_match = re.match(r'^!\[(.+?)\]\((.+?)\)\s*$', stripped)
        if img_match:
            close_paragraph()
            alt = img_match.group(1)
            src = img_match.group(2)
            if src.startswith("img/"):
                src = img_prefix + src
            html_lines.append(
                f'<figure class="article-figure">'
                f'<img src="{src}" alt="{alt}" class="article-img">'
                f'<figcaption>{alt}</figcaption>'
                f'</figure>'
            )
            continue

        # 見出し
        if stripped.startswith("### "):
            close_paragraph()
            html_lines.append(f"<h3>{inline_markdown(stripped[4:])}</h3>")
        elif stripped.startswith("## "):
            close_paragraph()
            heading_text = stripped[3:]
            if "犬猫" in heading_text:
                close_pet_safety()
                labels = PET_SAFETY_LABELS.get(lang, PET_SAFETY_LABELS["ja"])
                pet_label = labels.get(pet_safety, labels.get("mild", ""))
                level_class = f"pet-safety-{pet_safety}" if pet_safety else "pet-safety-mild"
                html_lines.append(
                    f'<div class="pet-safety-section {level_class}">'
                    f'<div class="pet-safety-header">'
                    f'<span class="pet-safety-label">{pet_label}</span>'
                    f'</div>'
                )
                in_pet_safety = True
            else:
                close_pet_safety()
                html_lines.append(f"<h2>{inline_markdown(heading_text)}</h2>")
        elif stripped.startswith("# "):
            close_paragraph()
            close_pet_safety()
            html_lines.append(f"<h1>{inline_markdown(stripped[2:])}</h1>")
        elif stripped == "":
            close_paragraph()
        else:
            processed = inline_markdown(stripped)
            if not in_paragraph:
                html_lines.append("<p>")
                in_paragraph = True
            html_lines.append(processed)

    close_paragraph()
    close_pet_safety()
    return "\n".join(html_lines)


def load_articles(content_dir: Path = CONTENT_DIR, lang: str = "ja", img_prefix: str = "../") -> dict:
    """指定ディレクトリの *.md を読み込み、slug → {meta, html} のマップを返す"""
    articles = {}
    if not content_dir.exists():
        return articles
    for md_file in sorted(content_dir.glob("*.md")):
        slug = md_file.stem
        text = md_file.read_text(encoding="utf-8")
        meta, body = parse_markdown_frontmatter(text)
        html = simple_markdown_to_html(body, lang=lang, img_prefix=img_prefix, pet_safety=meta.get("pet_safety", ""))
        # pet_safety セクションを本文から分離（記事の外に配置するため）
        pet_html = ""
        pet_idx = html.find('<div class="pet-safety-section')
        if pet_idx >= 0:
            pet_html = html[pet_idx:]
            html = html[:pet_idx].rstrip()
        articles[slug] = {"meta": meta, "html": html, "pet_html": pet_html, "slug": slug}
    return articles


def cleanup_orphaned_articles(articles: dict, articles_en: dict | None = None):
    """content/ に対応する .md がない孤立した記事HTMLを削除"""
    cleaned = 0
    for articles_dir, valid_slugs in [
        (SITE_DIR / "articles", set(articles.keys())),
        (SITE_DIR / "articles" / "en", set(articles_en.keys()) if articles_en else set()),
    ]:
        if not articles_dir.exists():
            continue
        for html_file in articles_dir.glob("*.html"):
            if html_file.stem not in valid_slugs:
                html_file.unlink()
                print(f"  孤立記事削除: {html_file.name}")
                cleaned += 1
    if cleaned:
        print(f"  計{cleaned}件の孤立記事を削除")


LOW_MIN_DAYS = 92  # これより記録の短い作品には「最安」を付けない


def record_low_months(game: dict, records: list[dict]) -> int:
    """セール中の値段が、手元の記録の中で最も安い（同額を含む）なら、記録の長さを月数で返す。違えば 0"""
    price = game.get("price_final") or 0
    records = [r for r in records if r.get("price_final")]
    if not price or not game.get("discount_percent") or not records:
        return 0
    first = date.fromisoformat(records[0]["date"])
    days = (date.fromisoformat(records[-1]["date"]) - first).days
    if days < LOW_MIN_DAYS or price > min(r["price_final"] for r in records):
        return 0
    return int(days / 30.4)


def build_data_json(snapshot: dict, history: dict, articles: dict, articles_en: dict = None):
    """site/data/ にダッシュボード用JSONを出力"""
    data_dir = SITE_DIR / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    # games.json マスターからメタ情報を読み込み
    game_master = {}
    if GAMES_PATH.exists():
        with open(GAMES_PATH, encoding="utf-8") as f:
            for entry in json.load(f).get("games", []):
                game_master[entry["appid"]] = entry
    # games.json は追加した順に並んでいる（末尾が新しい）
    added_order = {appid: i for i, appid in enumerate(game_master)}

    # ゲーム一覧（記事有無フラグ + recommend 付き）
    games = []
    for g in snapshot.get("games", []):
        slug = g.get("slug", "")
        g["has_article"] = slug in articles
        if slug in articles:
            g["article_title"] = articles[slug]["meta"].get("title", "")
        # recommend / multi / coming_soon をマスターから上書き（編集判断はマスターが正）
        master = game_master.get(g.get("appid"), {})
        g["recommend"] = master.get("recommend", g.get("recommend", "all"))
        if master.get("coming_soon"):
            g["coming_soon"] = True
        if master.get("free_section"):
            g["free_section"] = True
        if master.get("multi"):
            g["multi"] = True
        if master.get("by"):
            g["by"] = master["by"]
        if master.get("featured"):
            g["featured"] = True
        if master.get("tool"):
            g["tool"] = True
        # 一言コメント（日本語UIで説明文が英語しかない時の代替にも使う）
        if master.get("comment"):
            g["comment"] = master["comment"]
        # 日本語説明の手動上書き
        if master.get("desc_ja"):
            g["short_description_ja"] = master["desc_ja"]
        g["low_months"] = record_low_months(g, history.get(str(g.get("appid")), []))
        g["added_order"] = added_order.get(g.get("appid"), -1)
        games.append(g)

    # coming_soon / free_section ゲームがスナップショットに無い場合、マスターから補完
    snapshot_appids = {g["appid"] for g in games}
    for appid, master in game_master.items():
        if (master.get("coming_soon") or master.get("free_section") or master.get("tool")) and appid not in snapshot_appids:
            name = master.get("name_ja", master.get("comment", ""))
            entry = {
                "appid": appid,
                "slug": master.get("slug", ""),
                "name_ja": name,
                "name_en": master.get("name_en", name),
                "name": name,
                "short_description_ja": master.get("comment", ""),
                "short_description_en": master.get("comment", ""),
                "short_description": master.get("comment", ""),
                "header_image": f"https://cdn.akamai.steamstatic.com/steam/apps/{appid}/header.jpg",
                "recommend": master.get("recommend", "all"),
                "has_article": master.get("slug", "") in articles,
            }
            if master.get("coming_soon"):
                entry["coming_soon"] = True
            if master.get("free_section"):
                entry["free_section"] = True
            if master.get("multi"):
                entry["multi"] = True
            if master.get("by"):
                entry["by"] = master["by"]
            if master.get("tool"):
                entry["tool"] = True
            if master.get("featured"):
                entry["featured"] = True
            if master.get("comment"):
                entry["comment"] = master["comment"]
            games.append(entry)

    games_data = {
        "date": snapshot.get("date", ""),
        "timestamp": snapshot.get("timestamp", ""),
        "games": games,
    }
    with open(data_dir / "games.json", "w", encoding="utf-8") as f:
        json.dump(games_data, f, ensure_ascii=False, indent=2)

    # 価格履歴
    with open(data_dir / "history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

    # 記事一覧
    article_list = []
    for slug, art in articles.items():
        article_list.append({
            "slug": slug,
            "title": art["meta"].get("title", slug),
            "appid": art["meta"].get("appid", ""),
            "tags": art["meta"].get("tags", []),
            "lang": "ja",
        })
    if articles_en:
        for slug, art in articles_en.items():
            article_list.append({
                "slug": slug,
                "title": art["meta"].get("title", slug),
                "appid": art["meta"].get("appid", ""),
                "tags": art["meta"].get("tags", []),
                "lang": "en",
            })
    with open(data_dir / "articles.json", "w", encoding="utf-8") as f:
        json.dump(article_list, f, ensure_ascii=False, indent=2)


def build_article_pages(articles: dict, lang: str = "ja", snapshot: dict | None = None, other_lang_slugs: set | None = None, history: dict | None = None):
    """Markdown記事をHTMLページとして出力（差分ビルド対応）"""
    # appid → header_image マップ構築
    header_images = {}
    if snapshot:
        for g in snapshot.get("games", []):
            header_images[str(g.get("appid", ""))] = g.get("header_image", "")
    if lang == "en":
        articles_dir = SITE_DIR / "articles" / "en"
        content_dir = CONTENT_EN_DIR
        prefix = "../../"
        html_lang = "en"
        top_label = "Top"
        store_label = "Steam Store Page"
        site_name = "The Wonderful Steam Game Shelf"
    else:
        articles_dir = SITE_DIR / "articles"
        content_dir = CONTENT_DIR
        prefix = "../"
        html_lang = "ja"
        top_label = "トップ"
        store_label = "Steam ストアページ"
        site_name = "すばらしきSteamゲームの本棚"

    articles_dir.mkdir(parents=True, exist_ok=True)
    # 最安の月数などを足し終えた本棚のデータ（build_data_json の出力）
    with open(SITE_DIR / "data" / "games.json", encoding="utf-8") as f:
        shelf = {str(g["appid"]): g for g in json.load(f)["games"]}
    build_script_mtime = BUILD_SCRIPT_PATH.stat().st_mtime

    for slug, art in articles.items():
        out_path = articles_dir / f"{slug}.html"
        md_path = content_dir / f"{slug}.md"

        # 値段の推移は毎日変わるので、載せる記事は毎回作り直す
        game = shelf.get(str(art["meta"].get("appid", "")))
        price_html = price_section(game, (history or {}).get(str(game["appid"]), []), lang) if game else ""

        # 差分ビルド: .md と build_site.py の両方が出力より古ければスキップ
        if not price_html and out_path.exists() and md_path.exists():
            out_mtime = out_path.stat().st_mtime
            if md_path.stat().st_mtime < out_mtime and build_script_mtime < out_mtime:
                continue
        meta = art["meta"]
        title = meta.get("title", slug)
        appid = meta.get("appid", "")

        if appid:
            header_img = header_images.get(str(appid), f"https://cdn.akamai.steamstatic.com/steam/apps/{appid}/header.jpg")
            ogp_card = (
                f'<a href="https://store.steampowered.com/app/{appid}/" target="_blank" class="steam-ogp-card">'
                f'<img src="{header_img}" alt="{title}" class="steam-ogp-img">'
                f'<span class="steam-ogp-name">{store_label}</span>'
                f'</a>'
            )
        else:
            ogp_card = ""

        # EmoteLab クレジット（記事外に配置）
        emotelab_appid = meta.get("emotelab", "")
        if emotelab_appid:
            emotelab_img = header_images.get(str(emotelab_appid), "")
            if not emotelab_img:
                try:
                    url = f"https://store.steampowered.com/api/appdetails?appids={emotelab_appid}"
                    with urllib.request.urlopen(url, timeout=10) as resp:
                        api = json.loads(resp.read())
                    emotelab_img = api[str(emotelab_appid)]["data"]["header_image"]
                except Exception:
                    emotelab_img = f"https://cdn.akamai.steamstatic.com/steam/apps/{emotelab_appid}/header.jpg"
            credit_label = "このサイトのキャラクターは EmoteLab で作成しました" if lang == "ja" else "Characters on this site were created with EmoteLab"
            emotelab_html = (
                f'<div class="emotelab-credit">'
                f'<p>{credit_label}</p>'
                f'<a href="https://store.steampowered.com/app/{emotelab_appid}/" target="_blank" class="steam-ogp-card">'
                f'<img src="{emotelab_img}" alt="EmoteLab" class="steam-ogp-img">'
                f'<span class="steam-ogp-name">EmoteLab</span>'
                f'</a>'
                f'</div>'
            )
        else:
            emotelab_html = ""

        # SEO: フロントマターの description を優先し、なければ最初の対話行から抽出
        desc_text = meta.get("description", "")
        for dline in art["html"].split("\n"):
            if desc_text:
                break
            if "dialogue-bubble" in dline:
                # dialogue-name タグを除去してからテキスト抽出
                text = re.sub(r'<span class="dialogue-name">.*?</span>', '', dline)
                text = re.sub(r'<[^>]+>', '', text).strip()
                if text:
                    desc_text = text
                    if len(desc_text) > 120:
                        desc_text = desc_text[:117] + "..."
                    break
        if not desc_text:
            desc_text = f"{title} - {site_name}"

        # OG image: ゲーム記事ならSteamヘッダー画像、それ以外はサイトOGP画像
        if appid:
            og_image = header_images.get(str(appid), f"https://cdn.akamai.steamstatic.com/steam/apps/{appid}/header.jpg")
        else:
            og_image = "https://steam.subara3.com/img/ogp.png"

        if lang == "en":
            canonical_url = f"https://steam.subara3.com/articles/en/{slug}.html"
            ja_url = f"https://steam.subara3.com/articles/{slug}.html"
            en_url = canonical_url
        else:
            canonical_url = f"https://steam.subara3.com/articles/{slug}.html"
            ja_url = canonical_url
            en_url = f"https://steam.subara3.com/articles/en/{slug}.html"

        # hreflang: 対応する他言語版が存在する場合のみ出力
        hreflang_tags = ""
        if other_lang_slugs and slug in other_lang_slugs:
            hreflang_tags = (
                f'\n<link rel="alternate" hreflang="ja" href="{ja_url}">'
                f'\n<link rel="alternate" hreflang="en" href="{en_url}">'
                f'\n<link rel="alternate" hreflang="x-default" href="{ja_url}">'
            )

        og_image_tag = f'\n<meta property="og:image" content="{og_image}">'
        og_locale = "ja_JP" if lang == "ja" else "en_US"
        twitter_card = "summary_large_image"

        # メタキーワード
        tags = meta.get("tags", [])
        keywords_tag = ""
        if tags:
            keywords_str = ",".join(tags) if isinstance(tags, list) else tags
            keywords_tag = f'\n<meta name="keywords" content="{keywords_str}">'

        # JSON-LD: Article + BreadcrumbList
        json_ld_image = f'"image": "{og_image}",'
        desc_escaped = desc_text.replace('"', '\\"')
        title_escaped = title.replace('"', '\\"')
        date_published = meta.get("date", "")
        json_ld_date = f'"datePublished": "{date_published}",' if date_published else ""
        json_ld = f'''<script type="application/ld+json">
[{{
  "@context": "https://schema.org",
  "@type": "Article",
  "headline": "{title_escaped}",
  "description": "{desc_escaped}",
  {json_ld_image}
  {json_ld_date}
  "url": "{canonical_url}",
  "publisher": {{
    "@type": "Organization",
    "name": "{site_name}",
    "url": "https://steam.subara3.com/"
  }},
  "mainEntityOfPage": "{canonical_url}"
}},
{{
  "@context": "https://schema.org",
  "@type": "BreadcrumbList",
  "itemListElement": [
    {{"@type": "ListItem", "position": 1, "name": "{site_name}", "item": "https://steam.subara3.com/"}},
    {{"@type": "ListItem", "position": 2, "name": "{title_escaped}", "item": "{canonical_url}"}}
  ]
}}]
</script>'''

        # 他言語版への切替リンク（存在する場合のみ）
        if other_lang_slugs and slug in other_lang_slugs:
            if lang == "en":
                lang_switch = f'<a href="../{slug}.html" class="article-lang" hreflang="ja" lang="ja">日本語</a>'
            else:
                lang_switch = f'<a href="en/{slug}.html" class="article-lang" hreflang="en" lang="en">English</a>'
        else:
            lang_switch = ""

        tag_list = tags if isinstance(tags, list) else ([tags] if tags else [])
        tags_html = "".join(f'<span class="tag">{t}</span>' for t in tag_list)
        about_label = "About" if lang == "en" else "このサイトについて"
        masthead_title = (
            'The Wonderful Steam Game Shelf' if lang == "en"
            else 'すばらしきSteamゲームの本棚'
        )
        header_class = "article-header has-cover" if ogp_card else "article-header"

        html = f"""<!DOCTYPE html>
<html lang="{html_lang}" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{meta.get("seo_title", title)} | {site_name}</title>
<meta name="description" content="{desc_text}">{keywords_tag}
<link rel="canonical" href="{canonical_url}">{hreflang_tags}
<link rel="sitemap" type="application/xml" href="https://steam.subara3.com/sitemap.xml">
<meta name="theme-color" content="#6ba9f0">
<link rel="icon" type="image/png" href="{prefix}img/icon.png">
<link rel="apple-touch-icon" href="{prefix}img/icon.png">
<meta property="og:type" content="article">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{desc_text}">
<meta property="og:url" content="{canonical_url}">
<meta property="og:site_name" content="{site_name}">
<meta property="og:locale" content="{og_locale}">{og_image_tag}
<meta name="twitter:card" content="{twitter_card}">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{desc_text}">
<meta name="twitter:image" content="{og_image}">
<link rel="dns-prefetch" href="https://cdn.akamai.steamstatic.com">
<link rel="preconnect" href="https://cdn.akamai.steamstatic.com" crossorigin>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=LINE+Seed+JP:wght@400;700;800&display=swap">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css">
<link rel="stylesheet" href="{prefix}style.css?v={BUILD_VER}">
{json_ld}
<!-- Google Analytics 4（本番のドメインで開いたときだけ数える） -->
<script>
if (/(^|\\.)subara3\\.com$/.test(location.hostname)) {{
  const s = document.createElement('script');
  s.async = true;
  s.src = 'https://www.googletagmanager.com/gtag/js?id=G-E7C627EQWW';
  document.head.append(s);
  window.dataLayer = window.dataLayer || [];
  window.gtag = function () {{ dataLayer.push(arguments); }};
  gtag('js', new Date());
  gtag('config', 'G-E7C627EQWW', {{ anonymize_ip: true }});
}}
</script>
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-7086371722392050"
     crossorigin="anonymous"></script>
</head>
<body class="article-page">
<header class="article-masthead container">
  <a href="{prefix}" class="mini-brand">{masthead_title}</a>
  <nav class="mini-nav" aria-label="Site">
    <a href="{prefix}{"articles/en/about.html" if lang == "en" else "articles/about.html"}">{about_label}</a>
    {lang_switch}
  </nav>
</header>
<main class="container article-main">
  <nav class="breadcrumb" aria-label="Breadcrumb">
    <a href="{prefix}">{top_label}</a><span class="breadcrumb-sep" aria-hidden="true">/</span><span aria-current="page">{title}</span>
  </nav>
  <article class="article-content">
    <header class="{header_class}">
      <div class="article-heading">
        <div class="article-tags">{tags_html}</div>
        <h1>{title}</h1>
      </div>
      {ogp_card}
    </header>
    <div class="article-body">
    {art["html"]}
    </div>
  </article>

  {art.get("pet_html", "")}

  {price_html}

  {emotelab_html}

  <div class="ad-slot-article">
    <ins class="adsbygoogle" style="display:block" data-ad-client="ca-pub-7086371722392050"
         data-ad-slot="4953305789" data-ad-format="auto" data-full-width-responsive="true"></ins>
    <script>(adsbygoogle = window.adsbygoogle || []).push({{}});</script>
  </div>

  <p class="back-to-shelf"><a href="{prefix}">&larr; {"Back to the shelf" if lang == "en" else "本棚にもどる"}</a></p>
</main>
<footer class="site-footer container">
  <div class="footer-inner">
    <p class="footer-brand"><a href="{prefix}">{site_name}</a></p>
    <nav class="footer-links" aria-label="Site links">
      <a href="{prefix}{"articles/en/about.html" if lang == "en" else "articles/about.html"}">{about_label}</a>
      <a href="https://subara3.com/">栖王ヴァルハラ３丁目</a>
      <a href="https://pulse.subara3.com/">PULSE</a>
    </nav>
    <p class="footer-credit">Steam data &copy; <a href="https://store.steampowered.com/" target="_blank" rel="noopener">Valve Corporation</a></p>
  </div>
</footer>
</body>
</html>"""
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"  記事生成 ({lang}): {out_path.name}")


def main():
    print("サイトビルド開始...")

    snapshot = load_latest_snapshot()
    if not snapshot:
        print("スナップショットなし。先に fetch_steam.py を実行してください。")
        return

    history = load_price_history()
    articles = load_articles()
    articles_en = load_articles(CONTENT_EN_DIR, lang="en", img_prefix="../../")
    print(f"スナップショット: {snapshot['date']} ({len(snapshot['games'])}本)")
    print(f"記事: {len(articles)}本 (ja), {len(articles_en)}本 (en)")

    # data JSON 出力
    build_data_json(snapshot, history, articles, articles_en)
    print(f"データJSON出力完了")

    # 孤立記事の削除
    cleanup_orphaned_articles(articles, articles_en)

    # 記事ページ生成（差分ビルド）
    en_slugs = set(articles_en.keys()) if articles_en else set()
    ja_slugs = set(articles.keys()) if articles else set()
    if articles:
        build_article_pages(articles, lang="ja", snapshot=snapshot, other_lang_slugs=en_slugs, history=history)
    if articles_en:
        build_article_pages(articles_en, lang="en", snapshot=snapshot, other_lang_slugs=ja_slugs, history=history)

    # i18n インライン JS 生成
    i18n_path = TEMPLATE_DIR / "i18n.json"
    if i18n_path.exists():
        with open(i18n_path, encoding="utf-8") as f:
            i18n_data = f.read().strip()
        with open(SITE_DIR / "i18n-data.js", "w", encoding="utf-8") as f:
            f.write(f"window.__i18n={i18n_data};")
        print("i18nインラインJS生成完了")

    # sitemap.xml 生成
    base_url = "https://steam.subara3.com"
    today = datetime.now().strftime("%Y-%m-%d")
    sitemap_urls = [
        {"loc": f"{base_url}/", "priority": "1.0", "changefreq": "daily"},
    ]
    for slug in articles:
        sitemap_urls.append({
            "loc": f"{base_url}/articles/{slug}.html",
            "priority": "0.8",
            "changefreq": "weekly",
        })
    for slug in articles_en:
        sitemap_urls.append({
            "loc": f"{base_url}/articles/en/{slug}.html",
            "priority": "0.7",
            "changefreq": "weekly",
        })
    sitemap_xml = '<?xml version="1.0" encoding="UTF-8"?>\n'
    sitemap_xml += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
    for u in sitemap_urls:
        sitemap_xml += f'  <url>\n'
        sitemap_xml += f'    <loc>{u["loc"]}</loc>\n'
        sitemap_xml += f'    <lastmod>{today}</lastmod>\n'
        sitemap_xml += f'    <changefreq>{u["changefreq"]}</changefreq>\n'
        sitemap_xml += f'    <priority>{u["priority"]}</priority>\n'
        sitemap_xml += f'  </url>\n'
    sitemap_xml += '</urlset>\n'
    with open(SITE_DIR / "sitemap.xml", "w", encoding="utf-8") as f:
        f.write(sitemap_xml)
    print("sitemap.xml 生成完了")

    # robots.txt 生成
    robots_txt = f"User-agent: *\nAllow: /\n\nSitemap: {base_url}/sitemap.xml\n"
    with open(SITE_DIR / "robots.txt", "w", encoding="utf-8") as f:
        f.write(robots_txt)
    print("robots.txt 生成完了")

    # 静的ファイルコピー (templates/ → site/)
    for src in (TEMPLATE_DIR,):
        if src.exists():
            for f in src.iterdir():
                if f.is_file():
                    shutil.copy2(f, SITE_DIR / f.name)
                elif f.is_dir():
                    dest = SITE_DIR / f.name
                    if dest.exists():
                        shutil.rmtree(dest)
                    shutil.copytree(f, dest)

    # Cache busting: add ?v=timestamp to CSS/JS references
    ver = BUILD_VER
    index_path = SITE_DIR / "index.html"
    if index_path.exists():
        html = index_path.read_text(encoding="utf-8")
        html = html.replace('href="style.css"', f'href="style.css?v={ver}"')
        html = html.replace('src="app.js"', f'src="app.js?v={ver}"')
        html = html.replace('src="i18n-data.js"', f'src="i18n-data.js?v={ver}"')

        # noscript にゲーム一覧を注入（SEO/AI検索対策）
        noscript_items = []
        games_json_path = SITE_DIR / "data" / "games.json"
        _games_data = json.loads(games_json_path.read_text(encoding="utf-8")) if games_json_path.exists() else {}
        for g in _games_data.get("games", []):
            name = g.get("name", "")
            appid = g.get("appid", "")
            price = g.get("price_formatted", "")
            discount = g.get("discount_percent", 0)
            price_info = f" ({price}" + (f", -{discount}%" if discount else "") + ")" if price else ""
            noscript_items.append(
                f'<li><a href="https://store.steampowered.com/app/{appid}/">{name}</a>{price_info}</li>'
            )
        if noscript_items:
            noscript_html = "<ul>\n    " + "\n    ".join(noscript_items) + "\n  </ul>"
            html = html.replace("<!-- __NOSCRIPT_GAMES__ -->", noscript_html)

        index_path.write_text(html, encoding="utf-8")

    for articles_dir in [SITE_DIR / "articles", SITE_DIR / "articles" / "en"]:
        if articles_dir.exists():
            for article_html in articles_dir.glob("*.html"):
                html = article_html.read_text(encoding="utf-8")
                html = html.replace('href="../style.css"', f'href="../style.css?v={ver}"')
                article_html.write_text(html, encoding="utf-8")

    print(f"\nビルド完了: {SITE_DIR}")


if __name__ == "__main__":
    main()
