#!/usr/bin/env python3
import html, json, os, re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
JST = timezone(timedelta(hours=9))
SITE_URL = os.environ.get("SITE_URL", "https://example.github.io/autoblog").rstrip("/")
SITE_NAME = os.environ.get("SITE_NAME", "節約メモ")
CONTACT = os.environ.get("CONTACT", "")
ADSENSE_CLIENT = os.environ.get("ADSENSE_CLIENT", "").strip()
GA_ID = os.environ.get("GA_ID", "G-19MK2FHVS5").strip()
MODEL = os.environ.get("LLM_MODEL") or os.environ.get("OPENAI_MODEL", "gemini-3.8-flash")
LLM_BASE_URL = os.environ.get("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")

def esc(value):
    return html.escape(str(value), quote=True)

def generate(keyword):
    from openai import OpenAI
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY / OPENAI_API_KEY が未設定です")
    client = OpenAI(api_key=api_key, base_url=LLM_BASE_URL, timeout=60.0, max_retries=0)
    prompt = f"""あなたは日本語の節約・生活情報ブログのライターです。
キーワード「{keyword}」で検索する読者向けに、実用的な記事を書いてください。
ルール:
- 「絶対」「誰でも簡単」「必ず得する」などの断定表現を使わない
- 価格・還元率・キャンペーン期限など変わりやすい数値を断定しない。必要な場合は「公式サイトで最新情報を確認してください」と添える
- 実在しない制度・商品名を作らない
- 本文はHTML断片（<h2> <h3> <p> <ul> <li> のみ）。<html>や<body>は含めない
- 関連する箇所に [[AFF:furusato]] または [[AFF:sim]] を最大1回ずつ置いてよい
- 1500〜2500字程度
次のJSONだけを返してください:
{{"title": "記事タイトル", "description": "120字以内の説明", "body_html": "本文HTML", "tags": ["タグ1", "タグ2"]}}"""
    last_error = None
    for _ in range(2):
        try:
            resp = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": prompt}], response_format={"type": "json_object"})
            data = json.loads(resp.choices[0].message.content)
            for key in ("title", "description", "body_html"):
                if not str(data.get(key, "")).strip():
                    raise ValueError(f"missing field: {key}")
            data.setdefault("tags", [])
            return data
        except Exception as e:
            last_error = e
    raise RuntimeError(f"generation failed for {keyword!r}: {last_error}")

def load_links():
    path = ROOT / "links.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {k: v for k, v in data.items() if str(v.get("url", "")).startswith("http") and "REPLACE_ME" not in str(v.get("url", ""))}

def aff_block(key, link):
    label = esc(link.get("label", key))
    url = esc(link.get("url", "REPLACE_ME"))
    pixel = str(link.get("pixel", "")).strip()
    img = f'<img src="{esc(pixel)}" width="1" height="1" alt="" loading="lazy">' if pixel else ""
    return (f'<aside class="aff" data-aff="{esc(key)}"><p class="pr">PR</p>'
            f'<p><a href="{url}" rel="sponsored nofollow noopener" target="_blank">{label}</a></p>{img}</aside>')

def apply_affiliate(body_html, links):
    used = set()
    for key, link in links.items():
        tag = f"[[AFF:{key}]]"
        if tag in body_html:
            body_html = body_html.replace(tag, aff_block(key, link), 1).replace(tag, "")
            used.add(key)
    body_html = re.sub(r"\[\[AFF:[^\]]*\]\]", "", body_html)
    for key, link in links.items():
        if key not in used:
            body_html += "\n" + aff_block(key, link)
    return body_html

def ga_block():
    if not GA_ID:
        return ""
    return (f'<script async src="https://www.googletagmanager.com/gtag/js?id={esc(GA_ID)}"></script>'
            f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}"
            f"gtag('js',new Date());gtag('config','{esc(GA_ID)}');</script>")

def refresh_existing(links):
    pdir = PUBLIC / "p"
    if not pdir.exists():
        return
    for f in pdir.glob("*.html"):
        html_text = f.read_text(encoding="utf-8")
        orig = html_text
        for key in ("furusato", "sim"):
            pat = re.compile(r'<aside class="aff" data-aff="' + key + r'">.*?</aside>', re.S)
            html_text = pat.sub(lambda m: aff_block(key, links[key]), html_text) if key in links else pat.sub("", html_text)
        if GA_ID and GA_ID not in html_text and "</head>" in html_text:
            html_text = html_text.replace("</head>", ga_block() + "</head>", 1)
        if html_text != orig:
            f.write_text(html_text, encoding="utf-8")

def adsense_block():
    if not ADSENSE_CLIENT:
        return ""
    client = esc(ADSENSE_CLIENT)
    return (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={client}" crossorigin="anonymous"></script>'
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="{client}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
            "<script>(adsbygoogle = window.adsbygoogle || []).push({});</script>")

def page(title, description, body, path=""):
    canonical = f"{SITE_URL}/{path}" if path else f"{SITE_URL}/"
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} | {esc(SITE_NAME)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
{ga_block()}
<style>body{{font-family:sans-serif;max-width:760px;margin:0 auto;padding:16px;line-height:1.8;color:#222}}a{{color:#06c}}.aff{{border:1px solid #ddd;border-radius:8px;padding:12px;margin:24px 0}}.pr{{font-size:12px;color:#888;margin:0}}header,footer{{font-size:14px;color:#555}}</style>
</head>
<body>
<header><a href="{esc(SITE_URL)}/">{esc(SITE_NAME)}</a></header>
<main>
{body}
</main>
<footer><p><a href="{esc(SITE_URL)}/about.html">運営者情報</a> | <a href="{esc(SITE_URL)}/privacy.html">プライバシーポリシー</a></p></footer>
</body>
</html>
"""

def article_page(article, body_html):
    tags = "、".join(esc(t) for t in article.get("tags", []))
    body = f"""<nav><a href="{esc(SITE_URL)}/">ホーム</a> &gt; {esc(article['kw'])}</nav>
<h1>{esc(article['title'])}</h1>
<p><time datetime="{esc(article['date'])}">{esc(article['date'])}</time>{f' | {tags}' if tags else ''}</p>
{adsense_block()}
{body_html}
{adsense_block()}"""
    return page(article["title"], article["description"], body, article["path"])

def load_articles():
    path = ROOT / "articles.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []

def save_articles(articles):
    (ROOT / "articles.json").write_text(json.dumps(articles, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def load_keywords():
    path = ROOT / "keywords.txt"
    if not path.exists():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.strip().startswith("#")]

def rebuild_site(articles):
    PUBLIC.mkdir(parents=True, exist_ok=True)
    (PUBLIC / "p").mkdir(parents=True, exist_ok=True)
    ordered = sorted(articles, key=lambda a: a["path"], reverse=True)
    items = "\n".join(f'<li><time datetime="{esc(a["date"])}">{esc(a["date"])}</time> <a href="{esc(SITE_URL)}/{esc(a["path"])}">{esc(a["title"])}</a><p>{esc(a["description"])}</p></li>' for a in ordered)
    (PUBLIC / "index.html").write_text(page(SITE_NAME, f"{SITE_NAME}の記事一覧", f"<h1>{esc(SITE_NAME)}</h1>\n{adsense_block()}\n<ul>\n{items}\n</ul>"), encoding="utf-8")
    contact_line = f"<p>連絡先: {esc(CONTACT)}</p>" if CONTACT else ""
    about_body = (f"<h1>運営者情報</h1><p>{esc(SITE_NAME)}は、ふるさと納税・格安SIM・サブスク・電気代など、暮らしの固定費を見直すための情報をまとめるブログです。</p>"
                  "<p>当サイトはアフィリエイト広告を利用しています。記事内のリンクから申し込みがあった場合、運営者に報酬が支払われることがあります。掲載情報は作成時点のもので、最新の条件は各公式サイトでご確認ください。</p>" + contact_line)
    (PUBLIC / "about.html").write_text(page("運営者情報", f"{SITE_NAME}の運営者情報", about_body, "about.html"), encoding="utf-8")
    privacy_body = ("<h1>プライバシーポリシー</h1>"
                    "<p>当サイトでは、広告配信のためにGoogle AdSense等の第三者配信事業者がCookieを使用する場合があります。Cookieにより、ユーザーの興味に応じた広告が表示されることがあります。</p>"
                    "<p>アフィリエイトプログラムの利用に伴い、提携事業者がCookie等を通じて成果を計測する場合があります。</p>"
                    "<p>アクセス解析や広告に関するCookieは、ブラウザの設定で無効化できます。</p>" + contact_line)
    (PUBLIC / "privacy.html").write_text(page("プライバシーポリシー", f"{SITE_NAME}のプライバシーポリシー", privacy_body, "privacy.html"), encoding="utf-8")
    urls = [f"{SITE_URL}/", f"{SITE_URL}/about.html", f"{SITE_URL}/privacy.html"] + [f"{SITE_URL}/{a['path']}" for a in ordered]
    sitemap = ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
               + "\n".join(f"<url><loc>{esc(u)}</loc></url>" for u in urls) + "\n</urlset>\n")
    (PUBLIC / "sitemap.xml").write_text(sitemap, encoding="utf-8")
    (PUBLIC / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n", encoding="utf-8")
    ads_txt = PUBLIC / "ads.txt"
    if ADSENSE_CLIENT:
        ads_txt.write_text(f"google.com, {ADSENSE_CLIENT.removeprefix('ca-')}, DIRECT, f08c47fec0942fa0\n", encoding="utf-8")
    elif ads_txt.exists():
        ads_txt.unlink()

def main(count=None):
    if count is None:
        count = int(os.environ.get("COUNT", "2"))
    articles = load_articles()
    done_kw = {a["kw"] for a in articles}
    links = load_links()
    today = datetime.now(JST).strftime("%Y%m%d")
    date_str = datetime.now(JST).strftime("%Y-%m-%d")
    seq = sum(1 for a in articles if a["path"].startswith(f"p/{today}-"))
    created = 0
    failures = 0
    for keyword in load_keywords():
        if created >= count:
            break
        if keyword in done_kw:
            continue
        try:
            data = generate(keyword)
        except Exception as e:
            print(f"skip {keyword!r}: {e}", file=sys.stderr)
            failures += 1
            if failures >= 3:
                print("too many failures; stopping", file=sys.stderr)
                break
            continue
        seq += 1
        path = f"p/{today}-{seq:03d}.html"
        article = {"kw": keyword, "title": str(data["title"]), "description": str(data["description"]),
                   "tags": [str(t) for t in data.get("tags", [])], "date": date_str, "path": path}
        body_html = apply_affiliate(str(data["body_html"]), links)
        out = PUBLIC / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(article_page(article, body_html), encoding="utf-8")
        articles.append(article)
        done_kw.add(keyword)
        created += 1
        print(f"created {path} ({keyword})")
    refresh_existing(links)
    save_articles(articles)
    rebuild_site(articles)
    print(f"done: {created} new article(s), {len(articles)} total")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
