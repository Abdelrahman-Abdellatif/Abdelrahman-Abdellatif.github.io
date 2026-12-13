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
chain: A, B, C     (optional, the strip on the LinkedIn preview image)
description: one or two sentences (used for LinkedIn previews)
---

Run:  python3 build.py            (pages only)
      python3 build.py --og       (pages + LinkedIn preview images, needs playwright)
Needs: pip install markdown pygments
"""
import datetime, html, json, pathlib, re, sys, urllib.parse
import markdown
from pygments import highlight
from pygments.lexers import get_lexer_by_name, TextLexer
from pygments.formatters import HtmlFormatter
from pygments.util import ClassNotFound

ROOT = pathlib.Path(__file__).parent
SITE = "https://abdelrahman-abdellatif.github.io"
AUTHOR = "Abdelrahman Abdellatif"
LINKEDIN = "https://www.linkedin.com/in/abdelrahman-abdellatif-/"
EMAIL = "abdelrahman0abdellatif@gmail.com"
TAG_COLORS = ["#ff3b4e", "#3aa0ff", "#b98bff", "#2fd3a6", "#ffb547", "#ff7ab6"]

def esc(s): return html.escape(str(s), quote=True)

def fill(tpl, **kw):
    # plain {name} replacement, so CSS and JS braces in templates are left alone
    for k, v in kw.items():
        tpl = tpl.replace("{" + k + "}", str(v))
    return tpl

def nb(text):
    # keep hyphenated names like STM32MP257F-DK or U-Boot on one line
    return re.sub(r"(\S*\w-\w\S*)", r'<span class="nb">\1</span>', text)

def tag_html(tags):
    return "".join(f'<span class="tag" style="--c:{TAG_COLORS[sum(map(ord, t)) % len(TAG_COLORS)]}">{esc(t)}</span>' for t in tags)

# ---------- code blocks: highlighted at build time, shown as an editor window ----------
LABELS = {"bash": "Terminal", "sh": "Terminal", "shell": "Terminal", "c": "C", "cpp": "C++", "python": "Python",
          "dts": "Device Tree", "make": "Makefile", "bitbake": "BitBake", "": "Output", "text": "Output"}
FMT = HtmlFormatter(nowrap=True)

def mark_commands(code_html):
    # colour the command word at the start of each shell line (git, make, sudo dd, ...)
    out = []
    for line in code_html.split("\n"):
        m = re.match(r'^(\s*)(sudo(?:\s+|<span class="w"> </span>))?([A-Za-z_][\w.\-/]*)(?=<span class="w">|\s|$)', line)
        if m and not line.lstrip().startswith("<"):
            pre, sudo, cmd = m.group(1), m.group(2) or "", m.group(3)
            sudo_html = '<span class="cmd">sudo</span> ' if sudo else ""
            line = pre + sudo_html + f'<span class="cmd">{cmd}</span>' + line[m.end():]
        out.append(line)
    return "\n".join(out)

def code_window(m):
    lang = (m.group(1) or "").strip()
    raw = html.unescape(m.group(2))
    try:
        lexer = get_lexer_by_name(lang) if lang else TextLexer()
    except ClassNotFound:
        lexer = TextLexer()
    body = highlight(raw, lexer, FMT).rstrip("\n")
    if lang in ("bash", "sh", "shell"):
        body = mark_commands(body)
    label = LABELS.get(lang, lang.upper() or "Output")
    kind = "term" if lang in ("bash", "sh", "shell") else ("out" if not lang or lang == "text" else "src")
    return (f'<div class="win {kind}"><div class="bar"><i></i><i></i><i></i><span>{esc(label)}</span>'
            f'<button class="copy" type="button">Copy</button></div><pre><code>{body}</code></pre></div>')

def parse(path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    meta = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        meta[k.strip()] = v.strip()
    meta["tags"] = [t.strip() for t in meta.get("tags", "").split(",") if t.strip()]
    meta["date_obj"] = datetime.date.fromisoformat(meta["date"])
    md = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists"])
    out = md.convert(text[m.end():])
    out = re.sub(r'<pre><code(?: class="language-([\w+-]+)")?>(.*?)</code></pre>', code_window, out, flags=re.S)
    out = out.replace("<table>", '<div class="tbl"><table>').replace("</table>", "</table></div>")
    # Arabic lines are centred and read right to left
    out = re.sub(r"<p>([^<]*[؀-ۿ][^<]*)</p>", r'<p dir="rtl" lang="ar" class="ar">\1</p>', out)
    # "Step 4: Build U-Boot" headings get a numbered badge
    out = re.sub(r'<h2 id="([^"]+)">Step (\d+): ', r'<h2 id="\1" class="step"><span class="num">\2</span>', out)
    meta["html"] = out
    meta["toc"] = list(md.toc_tokens)
    meta["minutes"] = max(1, round(len(re.sub(r"<[^>]+>", " ", out).split()) / 200))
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
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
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
/* Same night palette as the main site, with the red and blue of the two capsules carried into the blog */
:root{color-scheme:dark;--bg:#07080c;--bg2:#0d0f15;--bg3:#141821;--line:#1f2430;--ink:#eeede8;--soft:#d0d2d8;--dim:#9a9ca6;--red:#ff3b4e;--blue:#3aa0ff;--violet:#b98bff;--mint:#2fd3a6;--amber:#ffb547}
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:84px}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.75 Inter,system-ui,sans-serif;overflow-x:clip}
a{color:var(--blue)}
h1,h2,h3{font-family:"Chakra Petch",Inter,sans-serif;line-height:1.1;letter-spacing:-.01em;text-wrap:balance}
.nav{position:sticky;top:0;z-index:10;display:flex;flex-wrap:wrap;gap:6px 20px;align-items:center;padding:12px max(5vw,16px);background:#07080ce6;backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.nav .me{font-family:"Chakra Petch",sans-serif;font-weight:700;text-decoration:none;color:var(--ink);margin-right:auto}
.nav a.l{text-decoration:none;color:var(--dim);font-size:15px;padding:8px 2px}
.nav a.l:hover,.nav a.l.cur{color:var(--ink)}
.wrap{max-width:1180px;margin:0 auto;padding:0 max(5vw,16px)}
.nb{white-space:nowrap}
.tag{display:inline-block;font-size:13px;line-height:1.5;padding:2px 11px;border-radius:999px;margin:0 6px 6px 0;color:var(--c);background:color-mix(in srgb,var(--c) 14%,transparent);border:1px solid color-mix(in srgb,var(--c) 40%,transparent)}
footer{border-top:1px solid var(--line);color:var(--dim);font-size:14px;margin-top:72px}
footer .wrap{display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between;padding-block:24px}
footer a{color:var(--dim)}
:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
{extra_css}
</style>
</head>
<body>
<nav class="nav">
  <a class="me" href="/">A. Abdellatif</a>
  <a class="l" href="/#choose">About me</a>
  <a class="l cur" href="/blog/">Blog</a>
  <a class="l" href="/#contact">Contact</a>
</nav>
"""

FOOT = """<footer><div class="wrap"><span>&copy; {year} {author}</span><span><a href="/blog/">All posts</a> · <a href="{linkedin}" target="_blank" rel="noopener">LinkedIn</a> · <a href="https://github.com/Abdelrahman-Abdellatif" target="_blank" rel="noopener">GitHub</a></span></div></footer>
{script}
</body>
</html>
"""

POST_CSS = """
.progress{position:fixed;top:0;left:0;height:3px;width:0;z-index:20;background:linear-gradient(90deg,var(--red),var(--violet),var(--blue))}
.top{position:relative;padding:clamp(36px,6vw,80px) 0 34px;border-bottom:1px solid var(--line);background:radial-gradient(50% 140% at 0% 0%,#3a0812 0%,transparent 65%),radial-gradient(45% 120% at 100% 100%,#082447 0%,transparent 65%),var(--bg)}
.top::after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:2px;background:linear-gradient(90deg,var(--red),var(--violet),var(--blue))}
.series{display:inline-flex;align-items:center;gap:8px;font-size:14px;font-weight:600;color:#fff;background:linear-gradient(90deg,#c41a2e,#6b3bd6);border-radius:999px;padding:4px 14px}
.top h1{font-size:clamp(32px,5vw,54px);margin:16px 0 14px;max-width:22ch}
.top .desc{font-size:19px;color:var(--soft);max-width:62ch;margin:0 0 18px}
.byline{display:flex;flex-wrap:wrap;align-items:center;gap:10px 14px;color:var(--dim);font-size:15px}
.byline .av{width:38px;height:38px;border-radius:50%;display:grid;place-items:center;font:700 15px "Chakra Petch",sans-serif;color:#fff;background:linear-gradient(135deg,var(--red),var(--blue))}
.byline b{color:var(--ink);font-weight:600}
.share{display:flex;flex-wrap:wrap;gap:8px;margin-top:18px}
.share a,.share button{display:inline-flex;align-items:center;gap:8px;min-height:40px;padding:0 14px;border-radius:10px;border:1px solid var(--line);background:var(--bg2);color:var(--soft);font:500 14px Inter,sans-serif;text-decoration:none;cursor:pointer}
.share a:hover,.share button:hover{border-color:var(--blue);color:#fff}
.layout{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:56px;align-items:start;padding-top:36px}
.toc{position:sticky;top:88px;font-size:14px;max-height:calc(100vh - 110px);overflow:auto;padding:16px;border:1px solid var(--line);border-radius:14px;background:var(--bg2)}
.toc b{display:block;font-family:"Chakra Petch",sans-serif;font-size:15px;margin-bottom:8px}
.toc a{display:block;color:var(--dim);text-decoration:none;padding:5px 0 5px 12px;line-height:1.35;border-left:2px solid var(--line)}
.toc a:hover{color:var(--ink)}
.toc a.on{color:#fff;border-left-color:var(--red)}
article{max-width:76ch}
article h2{font-size:clamp(24px,3vw,32px);margin:56px 0 14px;padding-top:4px}
article h2.step{display:flex;align-items:center;gap:14px}
article h2 .num{flex:none;width:44px;height:44px;border-radius:12px;display:grid;place-items:center;font-size:20px;color:#fff;background:linear-gradient(135deg,var(--red),var(--violet))}
article h3{font-size:21px;margin:36px 0 10px;color:#ffd3d8}
article p,article li{color:var(--soft)}
article strong{color:#fff}
article ul,article ol{padding-left:22px}
article li{margin-bottom:6px}
article li::marker{color:var(--red)}
article :not(pre)>code{font:14.5px "JetBrains Mono",ui-monospace,monospace;background:#1b1420;border:1px solid #3a2531;border-radius:6px;padding:1px 6px;color:#ff9fb0;overflow-wrap:anywhere}
.ar{font-size:26px;color:#fff;text-align:center;margin:8px 0 28px;font-family:"Amiri","Noto Naskh Arabic","Geeza Pro",serif}
/* editor windows */
.win{margin:22px 0;border-radius:12px;overflow:hidden;background:#1e1f26;border:1px solid #2e303a;box-shadow:0 18px 40px -18px #000}
.win .bar{display:flex;align-items:center;gap:8px;padding:9px 12px;background:#2a2c35;border-bottom:1px solid #22242c}
.win .bar i{width:12px;height:12px;border-radius:50%;background:#ff5f57}
.win .bar i:nth-child(2){background:#febc2e}
.win .bar i:nth-child(3){background:#28c840}
.win .bar span{flex:1;text-align:center;color:#a7a9b4;font:500 13px Inter,sans-serif}
.win .copy{background:#383b46;border:0;color:#d6d8e0;border-radius:7px;padding:3px 10px;font:500 12.5px Inter,sans-serif;cursor:pointer;min-height:28px}
.win .copy:hover{background:#4a4e5c;color:#fff}
.win pre{margin:0;padding:16px 18px;overflow-x:auto}
.win code{font:14px/1.65 "JetBrains Mono",ui-monospace,monospace;color:#e6e6ea;white-space:pre}
.win.out{background:#111216}
.win.out code{color:#b9f6ca}
/* Xcode-like dark colours */
.win .cmd{color:#67b7f5;font-weight:600}
.win .c,.win .c1,.win .cm,.win .ch,.win .cs{color:#7f8c98;font-style:italic}
.win .k,.win .kd,.win .kn,.win .kr,.win .kc,.win .kt{color:#fc5fa3;font-weight:600}
.win .s,.win .s1,.win .s2,.win .sb,.win .sh,.win .sd,.win .sx{color:#fc6a5d}
.win .se,.win .si{color:#ffb547}
.win .m,.win .mi,.win .mf,.win .mh,.win .il{color:#d0bf69}
.win .nb,.win .bp{color:#a167e6}
.win .nv,.win .vg,.win .vi{color:#41d1c0}
.win .nf,.win .fm{color:#67b7a4}
.win .na,.win .nt{color:#a8d4ff}
.win .o,.win .p{color:#c9c9d1}
.win .err{color:#ff8a8a}
/* tables */
.tbl{overflow-x:auto;margin:20px 0;border:1px solid var(--line);border-radius:12px}
table{border-collapse:collapse;width:100%;font-size:15px}
th,td{text-align:left;vertical-align:top;padding:11px 14px;border-bottom:1px solid var(--line)}
th{background:linear-gradient(90deg,#2a0d16,#101a33);color:#fff;font-weight:600;white-space:nowrap}
td{color:var(--soft)}
tbody tr:nth-child(even) td{background:#0c0e14}
tr:last-child td{border-bottom:0}
blockquote{margin:20px 0;padding:14px 18px;border-left:4px solid var(--amber);background:#1a1508;border-radius:0 12px 12px 0;color:var(--soft)}
.end{margin-top:60px;padding:24px;border-radius:16px;background:linear-gradient(135deg,#1a0a10,#0a1426);border:1px solid var(--line)}
.end b{font-family:"Chakra Petch",sans-serif;font-size:21px;display:block;margin-bottom:6px}
.end p{margin:0 0 14px;color:var(--soft)}
.end .row{display:flex;flex-wrap:wrap;gap:10px}
.end a{display:inline-flex;align-items:center;min-height:42px;padding:0 16px;border-radius:10px;text-decoration:none;font-weight:600;font-size:15px;color:#fff;background:var(--bg3);border:1px solid var(--line)}
.end a.pri{background:linear-gradient(90deg,var(--red),var(--violet));border:0}
.totop{position:fixed;right:18px;bottom:18px;width:46px;height:46px;border-radius:50%;border:1px solid var(--line);background:var(--bg2);color:var(--ink);font-size:18px;cursor:pointer;opacity:0;pointer-events:none;transition:opacity .2s}
.totop.show{opacity:1;pointer-events:auto}
@media(max-width:980px){.layout{grid-template-columns:minmax(0,1fr)}.toc{display:none}}
@media(max-width:600px){body{font-size:16px}table{font-size:14px}th,td{padding:8px 10px}.win code{font-size:13px}article h2 .num{width:38px;height:38px;font-size:18px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
"""

POST_JS = """<script>
{
document.querySelectorAll(".copy").forEach(b=>b.addEventListener("click",async()=>{
  const t=b.closest(".win").querySelector("code").innerText;
  try{await navigator.clipboard.writeText(t);b.textContent="Copied";}catch(e){b.textContent="Select it";}
  setTimeout(()=>b.textContent="Copy",1600);
}));
const cl=document.getElementById("copyLink");
if(cl)cl.addEventListener("click",async()=>{try{await navigator.clipboard.writeText(location.href.split("#")[0]);cl.textContent="Link copied";}catch(e){cl.textContent="Copy from the address bar";}setTimeout(()=>cl.textContent="Copy link",1800);});
const bar=document.querySelector(".progress"),up=document.querySelector(".totop"),art=document.querySelector("article");
const links=[...document.querySelectorAll(".toc a")];
const heads=links.map(a=>document.getElementById(decodeURIComponent(a.getAttribute("href").slice(1)))).filter(Boolean);
const onScroll=()=>{
  const r=art.getBoundingClientRect(),h=r.height-innerHeight;
  bar.style.width=Math.min(100,Math.max(0,(-r.top)/Math.max(1,h)*100))+"%";
  up.classList.toggle("show",scrollY>900);
  let cur=heads[0];for(const x of heads){if(x.getBoundingClientRect().top<130)cur=x;}
  links.forEach(a=>a.classList.toggle("on",!!cur&&a.getAttribute("href")==="#"+cur.id));
};
addEventListener("scroll",onScroll,{passive:true});onScroll();
up.addEventListener("click",()=>scrollTo({top:0,behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"}));
}
</script>"""

INDEX_CSS = """
.top{padding:clamp(36px,6vw,80px) 0 34px;border-bottom:1px solid var(--line);background:radial-gradient(50% 140% at 0% 0%,#3a0812 0%,transparent 65%),radial-gradient(45% 120% at 100% 100%,#082447 0%,transparent 65%)}
.top h1{font-size:clamp(38px,6vw,60px);margin:0 0 12px}
.top h1 span{background:linear-gradient(90deg,var(--red),var(--violet),var(--blue));-webkit-background-clip:text;background-clip:text;color:transparent}
.top p{font-size:19px;color:var(--soft);max-width:60ch;margin:0}
.filters{display:flex;flex-wrap:wrap;gap:8px;margin:28px 0 8px}
.filters button{min-height:40px;padding:0 16px;border-radius:999px;border:1px solid var(--line);background:var(--bg2);color:var(--dim);font:500 14.5px Inter,sans-serif;cursor:pointer}
.filters button[aria-pressed=true]{color:#fff;border-color:transparent;background:linear-gradient(90deg,var(--red),var(--violet))}
.posts{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,520px),1fr));gap:22px;margin-top:18px}
.post{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:18px;overflow:hidden;background:var(--bg2);text-decoration:none;color:inherit;transition:border-color .2s,transform .2s}
.post[hidden]{display:none}
.post:hover{border-color:var(--violet);transform:translateY(-3px)}
.post img{display:block;width:100%;height:auto;aspect-ratio:1200/630;object-fit:cover;border-bottom:1px solid var(--line)}
.post .in{padding:20px 22px 22px;display:flex;flex-direction:column;gap:8px}
.post .when{color:var(--dim);font-size:14px}
.post .when b{color:var(--red);font-weight:600}
.post h2{font-size:clamp(22px,2.6vw,27px);margin:0}
.post p{color:var(--soft);margin:0}
.post .go{color:var(--blue);font-weight:600;font-size:15px}
.empty{color:var(--dim);padding:24px 0}
@media(prefers-reduced-motion:reduce){.post{transition:none}.post:hover{transform:none}}
"""

INDEX_JS = """<script>
{
const btns=[...document.querySelectorAll(".filters button")],cards=[...document.querySelectorAll(".post")];
document.querySelector(".filters").addEventListener("click",e=>{
  const b=e.target.closest("button");if(!b)return;
  btns.forEach(x=>x.setAttribute("aria-pressed",x===b));
  const t=b.dataset.t;let n=0;
  cards.forEach(c=>{const on=t==="All"||c.dataset.tags.split("|").includes(t);c.hidden=!on;n+=on;});
  document.querySelector(".empty").hidden=n>0;
});
}
</script>"""

def page_head(title, desc, url, ogtype, ogtitle, ogimg, css):
    og = (f'<meta property="og:image" content="{esc(ogimg)}">\n<meta property="og:image:width" content="1200">\n'
          f'<meta property="og:image:height" content="630">') if ogimg else ""
    return fill(HEAD, extra_css=css, title=esc(title), desc=esc(desc), author=esc(AUTHOR),
                url=esc(url), ogtype=ogtype, ogtitle=esc(ogtitle), ogimage=og)

def foot(script):
    return fill(FOOT, year=datetime.date.today().year, author=esc(AUTHOR), linkedin=LINKEDIN, script=script)

def build_post(p, has_og):
    url = f"{SITE}/blog/{p['slug']}/"
    series = f"{p['series']} · Part {p['part']}" if p.get("series") else ""
    toc = "".join(f'<a href="#{esc(t["id"])}">{esc(t["name"])}</a>' for t in p["toc"])
    share = "https://www.linkedin.com/sharing/share-offsite/?url=" + urllib.parse.quote(url, safe="")
    ld = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": p["title"],
          "datePublished": p["date"], "author": {"@type": "Person", "name": AUTHOR, "url": SITE},
          "description": p["description"], "url": url}
    out = page_head(f'{p["title"]} | {AUTHOR}', p["description"], url, "article", p["title"],
                    f"{url}og.png" if has_og else "", POST_CSS)
    out += f"""<div class="progress" aria-hidden="true"></div>
<header class="top"><div class="wrap">
  {f'<span class="series">{esc(series)}</span>' if series else ""}
  <h1>{nb(esc(p["title"]))}</h1>
  <p class="desc">{nb(esc(p["description"]))}</p>
  <div class="byline"><span class="av">AA</span><span><b>{esc(AUTHOR)}</b> · {nice_date(p["date_obj"])} · {p["minutes"]} min read</span></div>
  <div style="margin-top:14px">{tag_html(p["tags"])}</div>
  <div class="share"><a href="{esc(share)}" target="_blank" rel="noopener">Share on LinkedIn</a><button id="copyLink" type="button">Copy link</button></div>
</div></header>
<div class="wrap layout">
<article>
{p["html"]}
<div class="end"><b>Thanks for reading</b><p>I'm an embedded Linux engineer in Lithuania, working with Yocto, BSPs, kernels and bootloaders on STM32MP2 and i.MX93. Questions, corrections or ideas for the next part are welcome.</p>
<div class="row"><a class="pri" href="{LINKEDIN}" target="_blank" rel="noopener">Connect on LinkedIn</a><a href="mailto:{EMAIL}">Email me</a><a href="/blog/">More posts</a></div></div>
</article>
<aside class="toc"><b>On this page</b>{toc}</aside>
</div>
<button class="totop" type="button" aria-label="Back to top">↑</button>
<script type="application/ld+json">{json.dumps(ld)}</script>
"""
    out += foot(POST_JS)
    d = ROOT / "blog" / p["slug"]; d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(out, encoding="utf-8")

def build_index(posts):
    url = f"{SITE}/blog/"
    desc = "Hands-on write-ups on embedded Linux, bootloaders, Yocto and robotics, with every command and the real problems I hit."
    out = page_head(f"Blog | {AUTHOR}", desc, url, "website", f"Blog | {AUTHOR}", "", INDEX_CSS)
    tags = ["All"] + sorted({t for p in posts for t in p["tags"]})
    items = ""
    for p in posts:
        img = f"/blog/{p['slug']}/og.png"
        has_img = (ROOT / "blog" / p["slug"] / "og.png").exists()
        series = f"<b>{esc(p['series'])} · Part {esc(p['part'])}</b> · " if p.get("series") else ""
        items += f"""<a class="post" href="/blog/{esc(p['slug'])}/" data-tags="{esc('|'.join(p['tags']))}">
  {f'<img src="{img}" alt="" loading="lazy" width="1200" height="630">' if has_img else ""}
  <div class="in"><div class="when">{series}{nice_date(p['date_obj'])} · {p['minutes']} min read</div>
  <h2>{nb(esc(p['title']))}</h2><p>{nb(esc(p['description']))}</p><div>{tag_html(p['tags'])}</div><span class="go">Read the post →</span></div>
</a>"""
    filters = "".join(f'<button type="button" data-t="{esc(t)}" aria-pressed="{str(t == "All").lower()}">{esc(t)}</button>' for t in tags)
    out += f"""<header class="top"><div class="wrap"><h1><span>Blog</span></h1><p>{esc(desc)}</p></div></header>
<main class="wrap">
<div class="filters">{filters}</div>
<div class="posts">{items}</div>
<p class="empty" hidden>No posts with this tag yet.</p>
</main>
"""
    out += foot(INDEX_JS)
    (ROOT / "blog").mkdir(exist_ok=True)
    (ROOT / "blog" / "index.html").write_text(out, encoding="utf-8")

OG_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
{fonts}
*{box-sizing:border-box}body{margin:0;width:1200px;height:630px;background:#07080c;color:#eeede8;font-family:Inter,sans-serif;position:relative;overflow:hidden}
.glow{position:absolute;inset:0;background:radial-gradient(55% 90% at 0% 0%,#40091a 0%,transparent 70%),radial-gradient(50% 90% at 100% 100%,#0a2a55 0%,transparent 70%)}
.line{position:absolute;left:0;right:0;bottom:0;height:8px;background:linear-gradient(90deg,#ff3b4e,#b98bff,#3aa0ff)}
.in{position:absolute;inset:60px 72px 72px;display:flex;flex-direction:column}
.s{align-self:flex-start;color:#fff;font-size:24px;font-weight:500;background:linear-gradient(90deg,#c41a2e,#6b3bd6);border-radius:999px;padding:6px 20px}
h1{font-family:"Chakra Petch",sans-serif;font-size:66px;line-height:1.04;margin:26px 0 0;letter-spacing:-.01em;max-width:1000px}
.chain{display:flex;gap:10px;margin-top:auto;font-family:"Chakra Petch",sans-serif;font-size:24px}
.chain span{border:2px solid #6b3bd6;background:#151025;border-radius:10px;padding:8px 14px;color:#e6dcff}
.chain i{color:#ff3b4e;font-style:normal;align-self:center}
.by{position:absolute;right:72px;top:62px;color:#9a9ca6;font-size:22px;text-align:right}
.by b{display:block;color:#eeede8;font-size:26px}
</style></head><body><div class="glow"></div><div class="line"></div><div class="in">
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
            title = esc(p["title"]).replace("-", "‑")  # keep words like U-Boot on one line
            pg.set_content(fill(OG_HTML, fonts=font_css(), series=esc(series), title=title, chain=chain))
            pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(300)
            pg.screenshot(path=str(ROOT / "blog" / p["slug"] / "og.png"))
        b.close()

def main():
    posts = sorted((parse(f) for f in (ROOT / "posts").glob("*.md")), key=lambda p: p["date_obj"], reverse=True)
    want_og = "--og" in sys.argv
    for p in posts:
        build_post(p, want_og or (ROOT / "blog" / p["slug"] / "og.png").exists())
    if want_og:
        build_og(posts)
    build_index(posts)
    print(f"built {len(posts)} post(s)")

if __name__ == "__main__":
    main()
