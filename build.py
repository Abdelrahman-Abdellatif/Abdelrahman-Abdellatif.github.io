#!/usr/bin/env python3
"""Build the blog: posts/*.md -> blog/index.html and blog/<slug>/index.html.

Each post starts with a front-matter block:
---
title: ...
series: ...        (optional)
part: 1            (optional)
date: YYYY-MM-DD
slug: url-name
tags: a, b, c
description: one or two sentences (used for LinkedIn previews)
---

Run:  python3 build.py            (pages only)
      python3 build.py --og       (pages + LinkedIn preview images, needs playwright)
"""
import datetime, html, json, pathlib, re, sys
import markdown

ROOT = pathlib.Path(__file__).parent
SITE = "https://abdelrahman-abdellatif.github.io"
AUTHOR = "Abdelrahman Abdellatif"

def esc(s): return html.escape(str(s), quote=True)

def nb(text):
    # keep hyphenated names like STM32MP257F-DK or U-Boot on one line
    return re.sub(r"(\S*\w-\w\S*)", r'<span class="nb">\1</span>', text)

def fill(tpl, **kw):
    # plain {name} replacement, so CSS and JS braces in templates are left alone
    for k, v in kw.items():
        tpl = tpl.replace("{" + k + "}", str(v))
    return tpl

def parse(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    meta = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        meta[k.strip()] = v.strip()
    meta["tags"] = [t.strip() for t in meta.get("tags", "").split(",") if t.strip()]
    meta["date_obj"] = datetime.date.fromisoformat(meta["date"])
    body = text[m.end():]
    md = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists"],
                           extension_configs={"toc": {"permalink": False}})
    out = md.convert(body)
    # tables scroll sideways on phones
    out = out.replace("<table>", '<div class="tbl"><table>').replace("</table>", "</table></div>")
    # Arabic paragraphs read right to left
    out = re.sub(r"<p>([^<]*[؀-ۿ][^<]*)</p>", r'<p dir="rtl" lang="ar" class="ar">\1</p>', out)
    # code blocks get a copy button
    out = out.replace("<pre><code", '<div class="code"><button class="copy" type="button">Copy</button><pre><code').replace("</code></pre>", "</code></pre></div>")
    meta["html"] = out
    meta["toc"] = [t for t in md.toc_tokens]
    words = len(re.sub(r"<[^>]+>", " ", out).split())
    meta["minutes"] = max(1, round(words / 200))
    return meta

def nice_date(d): return d.strftime("%-d %B %Y")

HEAD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{desc}">
<meta name="author" content="{author}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="{ogtype}">
<meta property="og:site_name" content="{author}">
<meta property="og:title" content="{ogtitle}">
<meta property="og:description" content="{desc}">
<meta property="og:url" content="{url}">
{ogimage}
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@500;600;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<style>
/* Same night palette as the main site; the blog is a calm reading room off the red world */
:root{color-scheme:dark;--bg:#06070a;--bg2:#0c0e13;--bg3:#11141b;--line:#1d212b;--ink:#ecebe6;--soft:#cfd0d4;--dim:#9a9ca6;--red:#ff3b4e;--redd:#7a1220;--blue:#3aa0ff}
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:80px}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.7 Inter,system-ui,sans-serif;overflow-x:clip}
a{color:var(--red)}
h1,h2,h3{font-family:"Chakra Petch",Inter,sans-serif;line-height:1.1;letter-spacing:-.01em;text-wrap:balance}
.nav{position:sticky;top:0;z-index:10;display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;padding:12px max(5vw,16px);background:#06070ae6;backdrop-filter:blur(8px);border-bottom:1px solid var(--line)}
.nav .me{font-family:"Chakra Petch",sans-serif;font-weight:700;text-decoration:none;color:var(--ink);margin-right:auto}
.nav a.l{text-decoration:none;color:var(--dim);font-size:15px;padding:8px 2px}
.nav a.l:hover,.nav a.l.cur{color:var(--ink)}
.wrap{max-width:1180px;margin:0 auto;padding:0 max(5vw,16px)}
footer{border-top:1px solid var(--line);color:var(--dim);font-size:14px;margin-top:64px}
footer .wrap{display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;padding-block:24px}
footer a{color:var(--dim)}
.tag{display:inline-block;font-size:13px;padding:2px 10px;border-radius:999px;border:1px solid var(--line);color:var(--dim);margin:0 6px 6px 0}
.meta{color:var(--dim);font-size:15px}
:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
.nb{white-space:nowrap}
{extra_css}
</style>
</head>
<body>
<nav class="nav">
  <a class="me" href="/">A. Abdellatif</a>
  <a class="l" href="/#embedded">Embedded</a>
  <a class="l" href="/#robotics">Robotics &amp; ROS</a>
  <a class="l cur" href="/blog/">Blog</a>
  <a class="l" href="/#contact">Contact</a>
</nav>
"""

FOOT = """<footer><div class="wrap"><span>&copy; {year} {author}</span><span><a href="/">Home</a> · <a href="/blog/">All posts</a> · <a href="https://github.com/Abdelrahman-Abdellatif">GitHub</a></span></div></footer>
{script}
</body>
</html>
"""

POST_CSS = """
.top{padding:clamp(32px,6vw,72px) 0 28px;border-bottom:1px solid var(--line);background:radial-gradient(60% 120% at 0% 0%,#2a0710 0%,transparent 60%)}
.series{color:var(--red);font-size:15px;font-weight:600}
.top h1{font-size:clamp(32px,5vw,52px);margin:10px 0 14px;max-width:22ch}
.top .desc{font-size:19px;color:var(--soft);max-width:62ch;margin:0 0 16px}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 250px;gap:56px;align-items:start;padding-top:36px}
.toc{position:sticky;top:84px;font-size:14px;border-left:2px solid var(--line);padding-left:16px}
.toc b{display:block;font-family:"Chakra Petch",sans-serif;font-size:15px;margin-bottom:8px}
.toc a{display:block;color:var(--dim);text-decoration:none;padding:4px 0;line-height:1.35}
.toc a:hover,.toc a.on{color:var(--ink)}
.toc a.on{color:var(--red)}
article{max-width:74ch}
article h2{font-size:clamp(24px,3vw,32px);margin:52px 0 14px;padding-top:6px}
article h3{font-size:21px;margin:34px 0 10px}
article p,article li{color:var(--soft)}
article strong{color:var(--ink)}
article ul,article ol{padding-left:22px}
article li{margin-bottom:6px}
article code{font:14.5px "JetBrains Mono",ui-monospace,monospace;background:var(--bg3);border:1px solid var(--line);border-radius:5px;padding:1px 6px;color:#ffd0d5;overflow-wrap:anywhere}
.code{position:relative;margin:18px 0}
.code pre{margin:0;background:#000;border:1px solid var(--line);border-radius:12px;padding:16px 18px;overflow-x:auto}
.code pre code{background:none;border:0;padding:0;color:#d7d7d7;font-size:14px;line-height:1.6;overflow-wrap:normal;white-space:pre}
.copy{position:absolute;top:8px;right:8px;background:var(--bg3);border:1px solid var(--line);color:var(--dim);border-radius:8px;padding:4px 10px;font:13px Inter,sans-serif;cursor:pointer;min-height:32px}
.copy:hover{color:var(--ink)}
.tbl{overflow-x:auto;margin:18px 0;border:1px solid var(--line);border-radius:12px}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{text-align:left;vertical-align:top;padding:10px 14px;border-bottom:1px solid var(--line)}
th{background:var(--bg2);color:var(--ink);font-weight:600;white-space:nowrap}
td{color:var(--soft)}
tr:last-child td{border-bottom:0}
.ar{font-size:22px;color:var(--ink);text-align:right}
.end{margin-top:56px;padding:22px;border:1px solid var(--line);border-radius:14px;background:var(--bg2)}
.end b{font-family:"Chakra Petch",sans-serif;font-size:19px;display:block;margin-bottom:6px}
.end p{margin:0 0 10px;color:var(--soft)}
@media(max-width:980px){.layout{grid-template-columns:minmax(0,1fr)}.toc{display:none}}
@media(max-width:600px){body{font-size:16px}table{font-size:14px}th,td{padding:8px 10px}}
"""

POST_JS = """<script>
{
document.querySelectorAll(".copy").forEach(b=>b.addEventListener("click",async()=>{
  const t=b.nextElementSibling.innerText;
  try{await navigator.clipboard.writeText(t);b.textContent="Copied";}catch(e){b.textContent="Select and copy";}
  setTimeout(()=>b.textContent="Copy",1600);
}));
const links=[...document.querySelectorAll(".toc a")];
const heads=links.map(a=>document.getElementById(a.getAttribute("href").slice(1))).filter(Boolean);
const spy=()=>{let cur=heads[0];for(const h of heads){if(h.getBoundingClientRect().top<120)cur=h;}links.forEach(a=>a.classList.toggle("on",cur&&a.getAttribute("href")==="#"+cur.id));};
addEventListener("scroll",spy,{passive:true});spy();
}
</script>"""

INDEX_CSS = """
.top{padding:clamp(32px,6vw,72px) 0 8px}
.top h1{font-size:clamp(36px,5vw,52px);margin:0 0 12px}
.top p{font-size:19px;color:var(--soft);max-width:60ch;margin:0}
.posts{display:grid;gap:18px;margin-top:32px}
.post{display:grid;grid-template-columns:150px minmax(0,1fr);gap:24px;padding:24px;border:1px solid var(--line);border-radius:16px;background:var(--bg2);text-decoration:none;color:inherit;transition:border-color .2s}
.post:hover{border-color:var(--red)}
.post .when{color:var(--dim);font-size:14px}
.post .when b{display:block;color:var(--red);font-weight:600;margin-bottom:4px}
.post h2{font-size:clamp(22px,3vw,28px);margin:0 0 8px}
.post p{color:var(--soft);margin:0 0 12px}
.post .go{color:var(--red);font-weight:600;font-size:15px}
@media(max-width:600px){.post{grid-template-columns:minmax(0,1fr);gap:8px}}
"""

def page_head(title, desc, url, ogtype, ogtitle, ogimg, css):
    og = f'<meta property="og:image" content="{esc(ogimg)}">\n<meta property="og:image:width" content="1200">\n<meta property="og:image:height" content="630">' if ogimg else ""
    return fill(HEAD, extra_css=css, title=esc(title), desc=esc(desc), author=esc(AUTHOR),
                url=esc(url), ogtype=ogtype, ogtitle=esc(ogtitle), ogimage=og)

def build_post(p, has_og):
    url = f"{SITE}/blog/{p['slug']}/"
    series = f"{p['series']} · Part {p['part']}" if p.get("series") else ""
    toc = "".join(f'<a href="#{esc(t["id"])}">{esc(t["name"])}</a>' for t in p["toc"])
    ld = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": p["title"],
          "datePublished": p["date"], "author": {"@type": "Person", "name": AUTHOR, "url": SITE},
          "description": p["description"], "url": url}
    out = page_head(f'{p["title"]} | {AUTHOR}', p["description"], url, "article", p["title"],
                    f"{url}og.png" if has_og else "", POST_CSS)
    out += f"""<header class="top"><div class="wrap">
  <div class="series">{esc(series)}</div>
  <h1>{nb(esc(p["title"]))}</h1>
  <p class="desc">{nb(esc(p["description"]))}</p>
  <div class="meta">{esc(AUTHOR)} · {nice_date(p["date_obj"])} · {p["minutes"]} min read</div>
  <div style="margin-top:12px">{"".join(f'<span class="tag">{esc(t)}</span>' for t in p["tags"])}</div>
</div></header>
<div class="wrap layout">
<article>
{p["html"]}
<div class="end"><b>Thanks for reading</b><p>I'm an embedded Linux engineer in Vilnius, working with Yocto, BSPs, kernels and bootloaders on STM32MP2 and i.MX93. Questions or corrections are welcome.</p><a href="/#contact">Get in touch →</a> &nbsp; <a href="/blog/">More posts →</a></div>
</article>
<aside class="toc"><b>On this page</b>{toc}</aside>
</div>
<script type="application/ld+json">{json.dumps(ld)}</script>
"""
    out += fill(FOOT, year=datetime.date.today().year, author=esc(AUTHOR), script=POST_JS)
    d = ROOT / "blog" / p["slug"]; d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(out, encoding="utf-8")

def build_index(posts):
    url = f"{SITE}/blog/"
    desc = "Hands-on write-ups on embedded Linux, bootloaders, Yocto and robotics, with every command and the real problems I hit."
    out = page_head(f"Blog | {AUTHOR}", desc, url, "website", f"Blog | {AUTHOR}", "", INDEX_CSS)
    items = "".join(f"""<a class="post" href="/blog/{esc(p['slug'])}/">
  <div class="when">{f"<b>{esc(p['series'])} · Part {esc(p['part'])}</b>" if p.get('series') else ""}{nice_date(p['date_obj'])}<br>{p['minutes']} min read</div>
  <div><h2>{nb(esc(p['title']))}</h2><p>{nb(esc(p['description']))}</p><div>{"".join(f'<span class="tag">{esc(t)}</span>' for t in p['tags'])}</div><span class="go">Read the post →</span></div>
</a>""" for p in posts)
    out += f"""<main class="wrap">
<header class="top"><h1>Blog</h1><p>{esc(desc)}</p></header>
<div class="posts">{items}</div>
</main>
"""
    out += fill(FOOT, year=datetime.date.today().year, author=esc(AUTHOR), script="")
    (ROOT / "blog").mkdir(exist_ok=True)
    (ROOT / "blog" / "index.html").write_text(out, encoding="utf-8")

OG_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
{fonts}
*{box-sizing:border-box}body{margin:0;width:1200px;height:630px;background:#06070a;color:#ecebe6;font-family:Inter,sans-serif;position:relative;overflow:hidden}
.glow{position:absolute;inset:0;background:radial-gradient(55% 80% at 0% 0%,#3a0812 0%,transparent 70%)}
.in{position:absolute;inset:64px 72px;display:flex;flex-direction:column}
.s{color:#ff3b4e;font-size:28px;font-weight:500}
h1{font-family:"Chakra Petch",sans-serif;font-size:66px;line-height:1.04;margin:18px 0 0;letter-spacing:-.01em;max-width:1000px}
.chain{display:flex;gap:10px;margin-top:auto;font-family:"Chakra Petch",sans-serif;font-size:24px}
.chain span{border:2px solid #7a1220;border-radius:10px;padding:8px 14px;color:#ffd0d5}
.chain i{color:#ff3b4e;font-style:normal;align-self:center}
.by{position:absolute;right:72px;top:60px;color:#9a9ca6;font-size:22px;text-align:right}
.by b{display:block;color:#ecebe6;font-size:26px}
</style></head><body><div class="glow"></div><div class="in">
<div class="s">{series}</div><h1>{title}</h1>
<div class="chain">{chain}</div></div>
<div class="by"><b>Abdelrahman Abdellatif</b>abdelrahman-abdellatif.github.io/blog</div>
</body></html>"""

def font_css():
    import base64
    f = ROOT / "tools" / "fonts"
    out = ""
    for fam, wt, name in [("Chakra Petch", 700, "chakra-petch-latin-700-normal.woff2"), ("Inter", 500, "inter-latin-500-normal.woff2")]:
        data = base64.b64encode((f / name).read_bytes()).decode()
        out += f"@font-face{{font-family:'{fam}';font-weight:{wt};src:url(data:font/woff2;base64,{data}) format('woff2')}}\n"
    return out

def build_og(posts):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={"width": 1200, "height": 630})
        for p in posts:
            series = f"{p['series']} · Part {p['part']}" if p.get("series") else "Blog"
            steps = [t.strip() for t in p.get("chain", "").split(",") if t.strip()] or p["tags"][:4]
            chain = '<i>→</i>'.join(f"<span>{esc(t)}</span>" for t in steps)
            title = esc(p["title"]).replace("-", "\u2011")  # keep words like U-Boot on one line
            pg.set_content(fill(OG_HTML, fonts=font_css(), series=esc(series), title=title, chain=chain))
            pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(300)
            pg.screenshot(path=str(ROOT / "blog" / p["slug"] / "og.png"))
        b.close()

def main():
    posts = sorted((parse(f) for f in (ROOT / "posts").glob("*.md")), key=lambda p: p["date_obj"], reverse=True)
    want_og = "--og" in sys.argv
    for p in posts:
        has_og = want_og or (ROOT / "blog" / p["slug"] / "og.png").exists()
        build_post(p, has_og)
    build_index(posts)
    if want_og:
        build_og(posts)
    print(f"built {len(posts)} post(s)")

if __name__ == "__main__":
    main()
