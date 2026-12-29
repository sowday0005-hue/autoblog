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
キーワード「{keyword}」で検索する読者向けに、検索上位の記事に負けない実用的な記事を書いてください。
構成ルール:
- 冒頭に「この記事の結論」として、読者の疑問への答えを3行以内で先に示す（<h2>この記事の結論</h2>）
- 次に手順・比較・注意点を <h2> 見出し4〜6個で展開する。手順は番号付きリスト（<ol><li>）で具体的に
- 比較や条件の整理には表（<table><tr><th><td>）を1つ以上使う
- 最後に <h2>よくある質問</h2> でQ&Aを3つ（<h3>Q. 質問</h3><p>A. 回答</p>）
- 最後に <h2>まとめ</h2> で要点を箇条書き
内容ルール:
- 「絶対」「誰でも簡単」「必ず得する」などの断定表現を使わない
- 価格・還元率・キャンペーン期限など変わりやすい数値を断定しない。必要な場合は「公式サイトで最新情報を確認してください」と添える
- 実在しない制度・商品名を作らない。制度の期限や条件など一般に知られた事実は具体的に書く
- 読者が次にやる行動が分かるよう、具体的な手順・必要書類・期限を明記する
- 本文はHTML断片（<h2> <h3> <p> <ul> <ol> <li> <table> <tr> <th> <td> <strong> のみ）。<html>や<body>は含めない
- 関連する箇所に [[AFF:furusato]] または [[AFF:sim]] を最大1回ずつ置いてよい
- 2500〜3500字程度
- タイトルはキーワードを含み、数字や具体性のある32字以内
- descriptionはキーワードを含み、読むメリットが分かる120字以内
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

def refresh_existing(links, articles=None):
    pdir = PUBLIC / "p"
    if not pdir.exists():
        return
    by_path = {a["path"]: a for a in (articles or [])}
    for f in pdir.glob("*.html"):
        html_text = f.read_text(encoding="utf-8")
        orig = html_text
        for key in ("furusato", "sim"):
            pat = re.compile(r'<aside class="aff" data-aff="' + key + r'">.*?</aside>', re.S)
            html_text = pat.sub(lambda m: aff_block(key, links[key]), html_text) if key in links else pat.sub("", html_text)
        if GA_ID and GA_ID not in html_text and "</head>" in html_text:
            html_text = html_text.replace("</head>", ga_block() + "</head>", 1)
        # 旧デザインを新CSSに差し替え
        html_text = re.sub(r"<style>.*?</style>", "<style>" + CSS + "</style>", html_text, count=1, flags=re.S)
        if 'class="site"' not in html_text:
            html_text = html_text.replace("<header>", '<header class="site">', 1)
            html_text = html_text.replace("<footer>", '<footer class="site">', 1)
        if "<article>" not in html_text and "<main>" in html_text:
            html_text = html_text.replace("<main>", "<main>\n<article>", 1)
            html_text = html_text.replace("</main>", "</article>\n</main>", 1)
        if "DOMContentLoaded" not in html_text and "</body>" in html_text:
            html_text = html_text.replace("</body>", TOC_JS + "\n</body>", 1)
        html_text = re.sub(r'<div class="banner-ad">.*?</div>', "", html_text, flags=re.S)
        if "</article>" in html_text:
            html_text = html_text.replace("</article>", BANNER_HTML + "\n</article>", 1)
        # 関連記事を最新に更新
        article = by_path.get("p/" + f.name)
        if article and articles:
            html_text = re.sub(r'<section class="related">.*?</section>', "", html_text, flags=re.S)
            rel = related_block(article, articles)
            if rel and "</article>" in html_text:
                html_text = html_text.replace("</article>", rel + "\n</article>", 1)
        if html_text != orig:
            f.write_text(html_text, encoding="utf-8")


BANNER_HTML = """<div class="banner-ad"><p class="pr">PR</p>
<a href="https://px.a8.net/svt/ejp?a8mat=4BJ29V+805TKI+5XO8+5YJRL" rel="sponsored nofollow noopener" target="_blank"><img border="0" width="300" height="250" alt="即モバ" src="https://www26.a8.net/svt/bgt?aid=261229092390&wid=001&eno=01&mid=s00000027692001001000&mc=1" loading="lazy"></a>
<img border="0" width="1" height="1" src="https://www10.a8.net/0.gif?a8mat=4BJ29V+805TKI+5XO8+5YJRL" alt="">
<p><a href="https://px.a8.net/svt/ejp?a8mat=4BJ29V+7D3D8I+2HOM+1H9F0H" rel="sponsored nofollow noopener" target="_blank"><img border="0" width="234" height="60" alt="楽天市場" src="https://www26.a8.net/svt/bgt?aid=261229891439&wid=001&eno=01&mid=s00000011623001046000&mc=1" loading="lazy"></a></p>
<img border="0" width="1" height="1" src="https://www12.a8.net/0.gif?a8mat=4BJ29V+7D3D8I+2HOM+1H9F0H" alt="">
<p><a href="https://px.a8.net/svt/ejp?a8mat=4BJ29V+7DJCKY+1WP2+6D4GH" rel="sponsored nofollow noopener" target="_blank"><img border="0" width="300" height="250" alt="DMM FX" src="https://www27.a8.net/svt/bgt?aid=261229891446&wid=001&eno=01&mid=s00000008903001069000&mc=1" loading="lazy"></a></p>
<img border="0" width="1" height="1" src="https://www11.a8.net/0.gif?a8mat=4BJ29V+7DJCKY+1WP2+6D4GH" alt="">
</div>"""

def adsense_block():
    if not ADSENSE_CLIENT:
        return ""
    client = esc(ADSENSE_CLIENT)
    return (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={client}" crossorigin="anonymous"></script>'
            f'<ins class="adsbygoogle" style="display:block" data-ad-client="{client}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
            "<script>(adsbygoogle = window.adsbygoogle || []).push({});</script>")

CSS = """
:root{--main:#0f766e;--main-dark:#115e59;--accent:#f59e0b;--bg:#f7f7f5;--card:#fff;--text:#1f2937;--muted:#6b7280;--border:#e5e7eb}
*{box-sizing:border-box}
body{font-family:"Hiragino Kaku Gothic ProN","Noto Sans JP",sans-serif;margin:0;background:var(--bg);color:var(--text);line-height:1.9;font-size:16px}
header.site{background:var(--main);padding:14px 16px}
header.site a{color:#fff;text-decoration:none;font-weight:700;font-size:20px;letter-spacing:.02em}
header.site .tag{color:#ccfbf1;font-size:12px;margin-left:10px}
main{max-width:780px;margin:0 auto;padding:20px 16px 48px}
article,.card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:28px 24px;box-shadow:0 1px 3px rgba(0,0,0,.04)}
h1{font-size:26px;line-height:1.5;margin:8px 0 12px}
h2{font-size:21px;line-height:1.5;margin:36px 0 14px;padding:10px 14px;background:#f0fdfa;border-left:5px solid var(--main);border-radius:0 8px 8px 0}
h3{font-size:17px;margin:24px 0 8px;padding-left:10px;border-left:3px solid var(--accent)}
p{margin:12px 0}
ul,ol{padding-left:24px;margin:12px 0}
li{margin:6px 0}
table{width:100%;border-collapse:collapse;margin:16px 0;font-size:14px;display:block;overflow-x:auto}
th{background:var(--main);color:#fff;padding:10px;text-align:left;white-space:nowrap}
td{border:1px solid var(--border);padding:10px;vertical-align:top}
tr:nth-child(even) td{background:#f9fafb}
strong{color:var(--main-dark);background:linear-gradient(transparent 65%,#fef3c7 65%)}
a{color:var(--main)}
.meta{color:var(--muted);font-size:13px}
.tags span{display:inline-block;background:#f0fdfa;color:var(--main-dark);border:1px solid #99f6e4;border-radius:999px;padding:1px 10px;font-size:12px;margin-right:6px}
nav.crumb{font-size:13px;color:var(--muted);margin-bottom:8px}
.toc{background:#fffbeb;border:1px solid #fde68a;border-radius:10px;padding:16px 20px;margin:20px 0}
.toc p{margin:0 0 8px;font-weight:700}
.toc ul{margin:0;padding-left:20px}
.toc a{text-decoration:none}
.aff{border:2px solid var(--accent);background:#fffbeb;border-radius:12px;padding:18px;margin:28px 0;text-align:center}
.aff .pr{font-size:11px;color:var(--muted);margin:0 0 8px;text-align:left}
.aff a{display:inline-block;background:var(--accent);color:#fff;font-weight:700;text-decoration:none;padding:12px 22px;border-radius:999px;line-height:1.5}
.banner-ad{text-align:center;margin:32px 0}.banner-ad .pr{font-size:11px;color:var(--muted);text-align:left;margin:0 0 6px}.banner-ad img{max-width:100%;height:auto;border-radius:8px}
.related{margin-top:36px}
.related ul{list-style:none;padding:0}
.related li{border-top:1px solid var(--border);padding:10px 0;margin:0}
.related a{text-decoration:none;font-weight:600}
.hero{background:linear-gradient(135deg,var(--main),var(--main-dark));color:#fff;border-radius:16px;padding:36px 28px;margin-bottom:24px;text-align:center}
.hero h1{margin:0 0 10px;font-size:30px}
.hero p{margin:0;color:#ccfbf1}
.cats{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin:0 0 28px;padding:0;list-style:none}
.cats li{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:18px;text-align:center;margin:0}
.cats .icon{font-size:28px;display:block;margin-bottom:6px}
.cats b{display:block;font-size:16px}
.cats span{color:var(--muted);font-size:12px}
.sec-title{font-size:20px;margin:28px 0 14px;padding:0;background:none;border:none}
.post-list{list-style:none;padding:0;margin:0}
.post-list li{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:18px 20px;margin:0 0 14px}
.post-list a{font-size:18px;font-weight:700;text-decoration:none;line-height:1.6}
.post-list p{color:var(--muted);font-size:14px;margin:6px 0 0}
footer.site{max-width:780px;margin:0 auto;padding:0 16px 32px;font-size:13px;color:var(--muted)}
@media(max-width:600px){article,.card{padding:20px 16px}h1{font-size:22px}h2{font-size:19px}}
"""

TOC_JS = """<script>
document.addEventListener('DOMContentLoaded',function(){
  var hs=document.querySelectorAll('article h2');
  if(hs.length<2)return;
  var box=document.createElement('div');box.className='toc';
  var html='<p>目次</p><ul>';
  hs.forEach(function(h,i){h.id='sec'+i;html+='<li><a href="#sec'+i+'">'+h.textContent+'</a></li>';});
  box.innerHTML=html+'</ul>';
  var meta=document.querySelector('article .meta');
  if(meta){meta.after(box);}
});
</script>"""

def page(title, description, body, path="", article=None):
    canonical = f"{SITE_URL}/{path}" if path else f"{SITE_URL}/"
    og_type = "article" if article else "website"
    jsonld = ""
    if article:
        data = {"@context": "https://schema.org", "@type": "Article",
                "headline": article["title"], "description": article["description"],
                "datePublished": article["date"], "dateModified": article["date"],
                "mainEntityOfPage": canonical,
                "author": {"@type": "Organization", "name": SITE_NAME},
                "publisher": {"@type": "Organization", "name": SITE_NAME}}
        jsonld = '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False) + "</script>"
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)} | {esc(SITE_NAME)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta name="twitter:card" content="summary">
{jsonld}
{ga_block()}
<style>{CSS}</style>
</head>
<body>
<header class="site"><a href="{esc(SITE_URL)}/">{esc(SITE_NAME)}</a><span class="tag">暮らしの固定費を見直すメモ</span></header>
<main>
{body}
</main>
<footer class="site"><p><a href="{esc(SITE_URL)}/about.html">運営者情報</a> | <a href="{esc(SITE_URL)}/privacy.html">プライバシーポリシー</a></p><p>当サイトはアフィリエイト広告を利用しています。</p></footer>
{TOC_JS}
</body>
</html>
"""

def related_block(article, articles):
    others = [a for a in articles if a["path"] != article["path"]]
    same = [a for a in others if a["kw"].split()[0] == article["kw"].split()[0]]
    picks = (same + [a for a in others if a not in same])[:4]
    if not picks:
        return ""
    items = "\n".join(f'<li><a href="{esc(SITE_URL)}/{esc(a["path"])}">{esc(a["title"])}</a></li>' for a in picks)
    return f'<section class="related"><h2>関連記事</h2><ul>{items}</ul></section>'

def article_page(article, body_html, articles=None):
    tags = "".join(f"<span>{esc(t)}</span>" for t in article.get("tags", []))
    related = related_block(article, articles) if articles else ""
    body = f"""<article>
<nav class="crumb"><a href="{esc(SITE_URL)}/">ホーム</a> &gt; {esc(article['kw'])}</nav>
<h1>{esc(article['title'])}</h1>
<p class="meta"><time datetime="{esc(article['date'])}">{esc(article['date'])}</time> 公開</p>
<p class="tags">{tags}</p>
{adsense_block()}
{body_html}
{adsense_block()}
{BANNER_HTML}
{related}
</article>"""
    return page(article["title"], article["description"], body, article["path"], article=article)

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
    def post_li(a):
        return (f'<li><p class="meta"><time datetime="{esc(a["date"])}">{esc(a["date"])}</time></p>'
                f'<a href="{esc(SITE_URL)}/{esc(a["path"])}">{esc(a["title"])}</a>'
                f'<p>{esc(a["description"])}</p></li>')
    items = "\n".join(post_li(a) for a in ordered)
    cats_def = [("🎁", "ふるさと納税", "返礼品と控除の手続き"), ("📱", "格安SIM", "スマホ代を下げる"),
                ("🔁", "サブスク", "使っていない月額を止める"), ("💡", "電気代", "料金プランと節電のコツ")]
    cats = "".join(f'<li><span class="icon">{i}</span><b>{n}</b><span>{d}</span></li>' for i, n, d in cats_def)
    index_body = (f'<section class="hero"><h1>{esc(SITE_NAME)}</h1>'
                  f'<p>暮らしの固定費を見直すための実用メモ。毎朝、新しい記事を追加しています。</p></section>'
                  f'<ul class="cats">{cats}</ul>'
                  f'{adsense_block()}'
                  f'<h2 class="sec-title">新着記事</h2><ul class="post-list">{items}</ul>'
                  f'{BANNER_HTML}')
    (PUBLIC / "index.html").write_text(page(SITE_NAME, "ふるさと納税・格安SIM・サブスク・電気代など、暮らしの固定費を見直すための実用メモ", index_body), encoding="utf-8")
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
        out.write_text(article_page(article, body_html, articles + [article]), encoding="utf-8")
        articles.append(article)
        done_kw.add(keyword)
        created += 1
        print(f"created {path} ({keyword})")
    refresh_existing(links, articles)
    save_articles(articles)
    rebuild_site(articles)
    print(f"done: {created} new article(s), {len(articles)} total")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
