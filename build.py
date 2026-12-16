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

Run:  python3 build.py            (pages + sitemap.xml + robots.txt)
      python3 build.py --og       (also the LinkedIn preview images, blog posts and /og.png for the main site; needs playwright)
Needs: pip install markdown pygments
"""
import datetime, html, json, os, pathlib, re, sys, urllib.parse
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

ICONS = {
    "in": '<svg viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M20.45 20.45h-3.56v-5.57c0-1.33-.03-3.04-1.85-3.04-1.86 0-2.14 1.45-2.14 2.94v5.67H9.35V9h3.41v1.56h.05c.48-.9 1.64-1.85 3.37-1.85 3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 1 1 0-4.13 2.06 2.06 0 0 1 0 4.13zM7.12 20.45H3.56V9h3.56v11.45z"/></svg>',
    "gh": '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg>',
    "mail": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M4 7l8 6 8-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>',
    "link": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 14a5 5 0 0 0 7.07 0l3-3a5 5 0 0 0-7.07-7.07l-1.5 1.5M14 10a5 5 0 0 0-7.07 0l-3 3a5 5 0 0 0 7.07 7.07l1.5-1.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    "up": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "list": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
    "clock": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 7v5l3 2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    "cal": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M3 10h18M8 3v4M16 3v4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
    "x": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
}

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
<meta name="theme-color" content="#07080c">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@500;600;700&family=Inter:wght@400;500;600&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<script>document.documentElement.classList.add("js")</script>
<script data-goatcounter="https://abdellatif.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
<style>
/* Same night palette as the main site, with the red and blue of the two capsules carried into the blog */
:root{color-scheme:dark;--bg:#07080c;--bg2:#0d0f15;--bg3:#141821;--line:#1f2430;--line2:#2a3040;--ink:#eeede8;--soft:#c9ccd4;--dim:#8f929d;--red:#ff3b4e;--blue:#3aa0ff;--violet:#b98bff;--mint:#2fd3a6;--amber:#ffb547;--grad:linear-gradient(90deg,var(--red),var(--violet),var(--blue))}
*{box-sizing:border-box;min-width:0}
html{scroll-padding-top:84px;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.75 Inter,system-ui,sans-serif;overflow-x:clip}
a{color:var(--blue)}
svg{display:block}
h1,h2,h3{font-family:"Chakra Petch",Inter,sans-serif;line-height:1.12;letter-spacing:-.01em;text-wrap:balance}
.nav{position:sticky;top:0;z-index:30;display:flex;gap:6px 22px;align-items:center;padding:12px max(4vw,16px);background:#07080cd9;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
.nav .me{white-space:nowrap;display:flex;align-items:center;gap:10px;font-family:"Chakra Petch",sans-serif;font-weight:700;font-size:17px;text-decoration:none;color:var(--ink);margin-right:auto}
.nav .me img{width:22px;height:22px}
.nav a.l{white-space:nowrap;text-decoration:none;color:var(--dim);font-size:15px;padding:8px 2px;position:relative}
.nav a.l:hover,.nav a.l.cur{color:var(--ink)}
.nav a.l.cur::after{content:"";position:absolute;left:0;right:0;bottom:2px;height:2px;border-radius:2px;background:var(--grad)}
.wrap{max-width:1440px;margin:0 auto;padding:0 max(4vw,16px)}
.nb{white-space:nowrap}
.tag{display:inline-block;font-size:13px;line-height:1.5;padding:2px 11px;border-radius:999px;margin:0 6px 6px 0;color:var(--c);background:color-mix(in srgb,var(--c) 12%,transparent);border:1px solid color-mix(in srgb,var(--c) 35%,transparent)}
.ico{display:inline-grid;place-items:center}
.ico svg{width:18px;height:18px}
/* animated backdrop used by both page headers */
.sky{position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:0}
.sky::before{content:"";position:absolute;inset:0;background-image:linear-gradient(#ffffff08 1px,transparent 1px),linear-gradient(90deg,#ffffff08 1px,transparent 1px);background-size:44px 44px;mask-image:radial-gradient(ellipse 80% 70% at 50% 40%,#000 20%,transparent 75%);-webkit-mask-image:radial-gradient(ellipse 80% 70% at 50% 40%,#000 20%,transparent 75%)}
.sky i{position:absolute;border-radius:50%;filter:blur(70px);opacity:.55;animation:drift 18s ease-in-out infinite alternate}
.sky i:nth-child(1){width:46vw;height:46vw;max-width:640px;max-height:640px;left:-12vw;top:-22vw;background:#7a0f22}
.sky i:nth-child(2){width:40vw;height:40vw;max-width:560px;max-height:560px;right:-10vw;bottom:-24vw;background:#0d3a7a;animation-delay:-6s}
.sky i:nth-child(3){width:22vw;height:22vw;max-width:320px;max-height:320px;left:45%;top:10%;background:#3b1f7a;opacity:.35;animation-delay:-12s}
@keyframes drift{to{transform:translate(6vw,4vw) scale(1.15)}}
/* footer */
.ft{position:relative;margin-top:96px;border-top:1px solid var(--line);background:linear-gradient(180deg,var(--bg2),var(--bg))}
.ft::before{content:"";position:absolute;left:0;right:0;top:-1px;height:2px;background:var(--grad);opacity:.8}
.ft-grid{display:grid;grid-template-columns:1.4fr 1fr 1fr 1.3fr;gap:40px;padding-block:56px 40px}
.ft-name{font:700 22px "Chakra Petch",sans-serif;color:var(--ink);text-decoration:none;display:inline-flex;align-items:center;gap:10px}
.ft-name img{width:26px;height:26px}
.ft-brand p{color:var(--dim);font-size:15px;line-height:1.6;margin:12px 0 18px;max-width:34ch}
.soc{display:flex;gap:10px}
.soc a{width:44px;height:44px;border-radius:12px;display:grid;place-items:center;color:var(--soft);background:var(--bg3);border:1px solid var(--line2);transition:transform .2s,color .2s,border-color .2s,background .2s}
.soc a svg{width:19px;height:19px}
.soc a:hover{transform:translateY(-3px);color:#fff}
.soc a.in:hover{background:#0a66c2;border-color:#0a66c2}
.soc a.gh:hover{background:#24292f;border-color:#6e7681}
.soc a.ml:hover{background:var(--red);border-color:var(--red)}
.ft-col b,.ft-new b{display:block;font:600 13px Inter,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--dim);margin-bottom:14px}
.ft-col a{display:flex;align-items:center;gap:8px;color:var(--soft);text-decoration:none;font-size:15px;padding:5px 0;transition:color .2s,transform .2s}
.ft-col a::before{content:"";width:6px;height:6px;border-radius:50%;background:var(--c,var(--line2));transition:background .2s}
.ft-col a:hover{color:#fff;transform:translateX(3px)}
.ft-col a:hover::before{background:var(--grad)}
.ft-new a{display:block;text-decoration:none;color:inherit;padding:16px;border-radius:14px;border:1px solid var(--line2);background:var(--bg3);transition:border-color .2s,transform .2s}
.ft-new a:hover{border-color:var(--violet);transform:translateY(-2px)}
.ft-new small{display:block;color:var(--red);font-size:12.5px;font-weight:600;margin-bottom:6px}
.ft-new span{display:block;font:600 16px/1.3 "Chakra Petch",sans-serif;color:var(--ink)}
.ft-bot{display:flex;flex-wrap:wrap;gap:10px 20px;justify-content:space-between;align-items:center;padding-block:20px 28px;border-top:1px solid var(--line);color:var(--dim);font-size:14px}
.ft-bot button{display:inline-flex;align-items:center;gap:8px;background:none;border:1px solid var(--line2);color:var(--soft);border-radius:999px;padding:6px 14px;font:500 14px Inter,sans-serif;cursor:pointer}
.ft-bot button:hover{color:#fff;border-color:var(--blue)}
.ft-bot button svg{width:15px;height:15px}
@media(max-width:900px){.ft-grid{grid-template-columns:1fr 1fr;gap:32px}.ft-brand,.ft-new{grid-column:1/-1}}
@media(max-width:420px){.nav{gap:14px}.nav a.l{font-size:14px}.nav .me img{display:none}}
@media(max-width:480px){.ft-grid{grid-template-columns:1fr 1fr;padding-block:40px 28px}}
/* gentle reveal on scroll (only when JS runs, so the page never hides text without it) */
.js .rv{opacity:0;transform:translateY(18px);transition:opacity .6s ease,transform .6s ease}
.js .rv.in{opacity:1;transform:none}
:focus-visible{outline:2px solid var(--ink);outline-offset:3px}
{extra_css}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}.js .rv{opacity:1;transform:none}}
</style>
</head>
<body>
<nav class="nav">
  <a class="me" href="/"><img src="/favicon.svg" alt="">A. Abdellatif</a>
  <a class="l" href="/#choose">About me</a>
  <a class="l cur" href="/blog/">Blog</a>
  <a class="l" href="/#contact">Contact</a>
</nav>
"""

FOOT = """<footer class="ft"><div class="wrap">
  <div class="ft-grid">
    <div class="ft-brand">
      <a class="ft-name" href="/"><img src="/favicon.svg" alt="">{author}</a>
      <p>Embedded Linux engineer in Lithuania. Bootloaders, kernels and Yocto on one side, robotics and ROS&nbsp;2 on the other.</p>
      <div class="soc">
        <a class="in" href="{linkedin}" target="_blank" rel="noopener" aria-label="LinkedIn" title="LinkedIn">{ic_in}</a>
        <a class="gh" href="https://github.com/Abdelrahman-Abdellatif" target="_blank" rel="noopener" aria-label="GitHub" title="GitHub">{ic_gh}</a>
        <a class="ml" href="mailto:{email}" aria-label="Email" title="Email">{ic_mail}</a>
      </div>
    </div>
    <nav class="ft-col" aria-label="Blog"><b>Blog</b><a href="/blog/" style="--c:var(--violet)">All posts</a>{series_links}</nav>
    <nav class="ft-col" aria-label="Site"><b>Site</b><a href="/#embedded" style="--c:var(--red)">Embedded world</a><a href="/#robotics" style="--c:var(--blue)">Robotics world</a><a href="/#choose" style="--c:var(--mint)">About me</a><a href="/#contact" style="--c:var(--amber)">Contact</a></nav>
    <div class="ft-new">{latest}</div>
  </div>
  <div class="ft-bot"><span>&copy; {year} {author} · Hand-made, hosted on GitHub Pages</span><button type="button" class="ft-top">{ic_up}Back to top</button></div>
</div></footer>
<script>
{
document.querySelector(".ft-top").addEventListener("click",()=>scrollTo({top:0,behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"}));
const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){e.target.classList.add("in");io.unobserve(e.target);}}),{rootMargin:"0px 0px -8% 0px"});
document.querySelectorAll(".rv").forEach(el=>io.observe(el));
}
</script>
{script}
</body>
</html>
"""

# ---------- the animated cover: the post's chain (or its tags) as a pipeline that lights up stage by stage ----------
COVER_CSS = """
.cover{position:relative;border-radius:22px;padding:26px 26px 22px;background:linear-gradient(160deg,#151824,#0b0d14 60%);border:1px solid var(--line2);box-shadow:0 30px 80px -30px #000,0 0 0 1px #ffffff06 inset;overflow:hidden;isolation:isolate}
.cover::before{content:"";position:absolute;inset:0;z-index:-1;background:radial-gradient(70% 60% at 0% 0%,#ff3b4e2e,transparent 70%),radial-gradient(70% 60% at 100% 100%,#3aa0ff2e,transparent 70%)}
.cover .big{position:absolute;right:14px;top:-6px;z-index:-1;font:700 130px/1 "Chakra Petch",sans-serif;color:transparent;-webkit-text-stroke:1px #ffffff14}
.cover .hd{display:flex;align-items:center;gap:8px;font:500 12.5px "JetBrains Mono",monospace;color:var(--dim);margin-bottom:18px;letter-spacing:.04em}
.cover .hd .led{width:8px;height:8px;border-radius:50%;background:var(--mint);box-shadow:0 0 10px var(--mint);animation:blink 1.6s steps(2) infinite}
@keyframes blink{50%{opacity:.25}}
.pipe{list-style:none;margin:0;padding:0;display:flex;flex-direction:column}
.pipe li{position:relative;display:flex;align-items:center;gap:14px;padding:0 0 18px}
.pipe li:last-child{padding-bottom:0}
.pipe li:not(:last-child)::before{content:"";position:absolute;left:15px;top:32px;bottom:2px;width:2px;background:var(--line2)}
.pipe li:not(:last-child)::after{content:"";position:absolute;left:15px;top:32px;width:2px;height:0;background:linear-gradient(var(--red),var(--blue));animation:flow var(--T) linear infinite;animation-delay:calc(var(--i) * var(--S))}
.pipe .n{flex:none;width:32px;height:32px;border-radius:10px;display:grid;place-items:center;font:700 13px "JetBrains Mono",monospace;color:var(--dim);background:var(--bg);border:1px solid var(--line2);animation:lit var(--T) ease infinite;animation-delay:calc(var(--i) * var(--S))}
.pipe b{font:600 17px "Chakra Petch",sans-serif;color:var(--soft);animation:txt var(--T) ease infinite;animation-delay:calc(var(--i) * var(--S))}
.pipe small{margin-left:auto;font:500 11.5px "JetBrains Mono",monospace;color:#5f6370;opacity:0;animation:ok var(--T) ease infinite;animation-delay:calc(var(--i) * var(--S))}
@keyframes lit{0%{color:var(--dim);background:var(--bg);border-color:var(--line2);box-shadow:none}4%,80%{color:#fff;background:linear-gradient(135deg,var(--red),var(--violet));border-color:transparent;box-shadow:0 0 18px #ff3b4e66}92%,100%{color:var(--dim);background:var(--bg);border-color:var(--line2);box-shadow:none}}
@keyframes txt{0%{color:var(--soft)}4%,80%{color:#fff}92%,100%{color:var(--soft)}}
@keyframes ok{0%,3%{opacity:0}6%,80%{opacity:1;color:var(--mint)}92%,100%{opacity:0}}
@keyframes flow{0%{height:0;opacity:1}8%,80%{height:calc(100% - 34px);opacity:1}92%,100%{height:calc(100% - 34px);opacity:0}}
.cover .ft2{display:flex;justify-content:space-between;gap:10px;margin-top:20px;padding-top:14px;border-top:1px dashed var(--line2);font:500 12px "JetBrains Mono",monospace;color:#6c707c}
.cover .ft2 span:last-child{color:var(--mint)}
"""

def cover_html(p, idx=None):
    steps = [t.strip() for t in p.get("chain", "").split(",") if t.strip()] or p["tags"][:5]
    n = len(steps)
    label = "boot chain" if p.get("chain") else "topics"
    big = f"{int(p['part']):02d}" if str(p.get("part", "")).isdigit() else ""
    items = "".join(f'<li style="--i:{i}"><span class="n">{i + 1:02d}</span><b>{esc(s)}</b><small>OK</small></li>' for i, s in enumerate(steps))
    hd_text = f"{esc(p['series'])}" if p.get("series") else label
    return (f'<div class="cover" aria-hidden="true" style="--S:.7s;--T:{n * 0.7 + 2.2:.1f}s">'
            f'{f"<span class=big>{big}</span>" if big else ""}'
            f'<div class="hd"><span class="led"></span>{hd_text}</div>'
            f'<ol class="pipe">{items}</ol>'
            f'<div class="ft2"><span>{n} stages · {esc(label)}</span><span>ready ▍</span></div></div>')

POST_CSS = COVER_CSS + """
.progress{position:fixed;top:0;left:0;height:3px;width:0;z-index:40;background:var(--grad);box-shadow:0 0 12px #b98bff99}
.hero{position:relative;padding:clamp(40px,6vw,88px) 0 clamp(36px,5vw,64px);border-bottom:1px solid var(--line)}
.hero::after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:2px;background:var(--grad)}
.hero .wrap{position:relative;z-index:1;display:grid;grid-template-columns:minmax(0,1.5fr) minmax(320px,1fr);gap:clamp(32px,5vw,80px);align-items:center}
.series{display:inline-flex;align-items:center;gap:8px;font-size:13.5px;font-weight:600;color:#fff;background:linear-gradient(90deg,#c41a2e,#6b3bd6);border-radius:999px;padding:5px 14px;text-decoration:none}
.hero h1{font-size:clamp(32px,4.4vw,62px);margin:18px 0 16px}
.hero h1 .gr{background:var(--grad);-webkit-background-clip:text;background-clip:text;color:transparent}
.hero .desc{font-size:clamp(17px,1.4vw,20px);color:var(--soft);max-width:60ch;margin:0 0 26px;line-height:1.65}
.byline{display:flex;flex-wrap:wrap;align-items:center;gap:12px 16px;color:var(--dim);font-size:15px}
.byline .av{width:42px;height:42px;border-radius:50%;display:grid;place-items:center;font:700 15px "Chakra Petch",sans-serif;color:#fff;background:linear-gradient(135deg,var(--red),var(--blue))}
.byline .who{display:flex;flex-direction:column;line-height:1.35}
.byline .who b{color:var(--ink);font-weight:600}
.byline .meta{display:flex;gap:14px}
.byline .meta span{display:inline-flex;align-items:center;gap:6px}
.byline .meta svg{width:15px;height:15px}
.byline .sep{width:1px;height:28px;background:var(--line2)}
.share{display:flex;gap:8px}
.share a,.share button{width:42px;height:42px;display:grid;place-items:center;border-radius:12px;border:1px solid var(--line2);background:#0d0f15b3;color:var(--soft);cursor:pointer;transition:all .2s;position:relative}
.share svg{width:18px;height:18px}
.share a:hover{background:#0a66c2;border-color:#0a66c2;color:#fff}
.share button:hover{border-color:var(--blue);color:#fff}
.share button.ok{border-color:var(--mint);color:var(--mint)}
/* body: contents on the left, the article in the middle, reading progress on the right */
.wrap.layout{max-width:1640px}
.layout{display:grid;grid-template-columns:250px minmax(0,820px) 220px;justify-content:center;gap:clamp(32px,3.5vw,64px);align-items:start;padding-top:48px}
.toc{position:sticky;top:92px;max-height:calc(100vh - 116px);overflow:auto;scrollbar-width:thin;font-size:14px;padding-right:6px}
.toc b{display:block;font:600 12.5px Inter,sans-serif;letter-spacing:.12em;text-transform:uppercase;color:var(--dim);margin:0 0 12px 12px}
.toc a{display:flex;gap:10px;align-items:baseline;color:var(--dim);text-decoration:none;padding:6px 10px;line-height:1.35;border-radius:9px;transition:color .2s,background .2s}
.toc a:hover{color:var(--ink);background:var(--bg2)}
.toc a .k{flex:none;width:22px;height:22px;border-radius:7px;display:grid;place-items:center;font:600 11px "JetBrains Mono",monospace;background:var(--bg3);border:1px solid var(--line2);color:var(--dim);transform:translateY(-1px);transition:all .2s}
.toc a .k.d{width:22px;background:none;border:0;font-size:16px;line-height:1;color:var(--line2)}
.toc a.done{color:#6c707c}
.toc a.done .k{background:#2fd3a61f;border-color:#2fd3a655;color:var(--mint)}
.toc a.on{color:#fff;background:linear-gradient(90deg,#ff3b4e22,transparent)}
.toc a.on .k{background:linear-gradient(135deg,var(--red),var(--violet));border-color:transparent;color:#fff}
.toc a.on .k.d{background:none;color:var(--red)}
.rail{position:sticky;top:92px;display:flex;flex-direction:column;gap:16px}
.ring{padding:20px;border-radius:18px;border:1px solid var(--line);background:var(--bg2);text-align:center}
.ring svg{width:120px;height:120px;margin:0 auto 10px;transform:rotate(-90deg)}
.ring circle{fill:none;stroke-width:8}
.ring .bg{stroke:var(--bg3)}
.ring .fg{stroke:url(#rg);stroke-linecap:round;stroke-dasharray:314.16;stroke-dashoffset:314.16;transition:stroke-dashoffset .25s}
.ring .pct{position:relative;margin-top:-92px;height:82px;font:700 26px "Chakra Petch",sans-serif}
.ring .now{color:var(--dim);font-size:13.5px;line-height:1.4;min-height:38px}
.ring .now b{display:block;color:var(--ink);font-weight:600}
.rail .share{justify-content:center}
article{font-size:18px;line-height:1.8}
article>*:first-child{margin-top:0}
article h2{font-size:clamp(25px,2.4vw,32px);margin:72px 0 16px;scroll-margin-top:90px}
article h2.step{display:flex;align-items:center;gap:16px}
article h2 .num{flex:none;width:46px;height:46px;border-radius:14px;display:grid;place-items:center;font-size:20px;color:#fff;background:linear-gradient(135deg,var(--red),var(--violet));box-shadow:0 8px 24px -8px #ff3b4e88}
article h2 .of{display:block;font:500 13px Inter,sans-serif;letter-spacing:.1em;text-transform:uppercase;color:var(--dim);margin-bottom:4px}
article h3{font-size:21px;margin:40px 0 10px;color:#fff}
article p,article li{color:var(--soft)}
article strong{color:#fff}
article a{text-decoration-color:#3aa0ff66;text-underline-offset:3px}
article ul,article ol{padding-left:24px}
article li{margin-bottom:8px}
article li::marker{color:var(--red)}
article :not(pre)>code{font:.84em "JetBrains Mono",ui-monospace,monospace;background:#171a24;border:1px solid var(--line2);border-radius:6px;padding:2px 6px;color:#ffb3c0;overflow-wrap:anywhere}
.ar{font-size:28px;color:#fff;text-align:center;margin:0 0 32px;font-family:"Amiri","Noto Naskh Arabic","Geeza Pro",serif}
/* editor windows */
.win{margin:26px 0;border-radius:14px;overflow:hidden;background:#1e1f26;border:1px solid #2e303a;box-shadow:0 24px 50px -24px #000}
.win .bar{display:flex;align-items:center;gap:8px;padding:10px 12px;background:#2a2c35;border-bottom:1px solid #22242c}
.win .bar i{width:12px;height:12px;border-radius:50%;background:#ff5f57}
.win .bar i:nth-child(2){background:#febc2e}
.win .bar i:nth-child(3){background:#28c840}
.win .bar span{flex:1;text-align:center;color:#a7a9b4;font:500 13px Inter,sans-serif}
.win .copy{background:#383b46;border:0;color:#d6d8e0;border-radius:7px;padding:3px 10px;font:500 12.5px Inter,sans-serif;cursor:pointer;min-height:28px;transition:background .2s}
.win .copy:hover{background:#4a4e5c;color:#fff}
.win .copy.ok{background:#1f6f55;color:#fff}
.win pre{margin:0;padding:18px 20px;overflow-x:auto}
.win code{display:block;width:max-content;min-width:100%;font:14.5px/1.7 "JetBrains Mono",ui-monospace,monospace;color:#e6e6ea;white-space:pre}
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
.tbl{overflow-x:auto;margin:24px 0;border:1px solid var(--line);border-radius:14px}
table{border-collapse:collapse;width:100%;font-size:15.5px;line-height:1.6}
th,td{text-align:left;vertical-align:top;padding:12px 16px;border-bottom:1px solid var(--line)}
th{background:linear-gradient(90deg,#2a0d16,#101a33);color:#fff;font-weight:600;white-space:nowrap}
td{color:var(--soft)}
tbody tr:nth-child(even) td{background:#0c0e14}
tbody tr:hover td{background:#131722}
tr:last-child td{border-bottom:0}
blockquote{margin:24px 0;padding:16px 20px;border-left:4px solid var(--amber);background:#17140b;border-radius:0 14px 14px 0;color:var(--soft)}
blockquote p{margin:0}
.filed{margin-top:64px;padding-top:24px;border-top:1px solid var(--line);display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.filed span.l{color:var(--dim);font-size:14px;margin-right:6px}
.end{margin-top:28px;padding:clamp(22px,3vw,34px);border-radius:20px;background:linear-gradient(135deg,#1a0a10,#0a1426);border:1px solid var(--line2);display:grid;grid-template-columns:auto 1fr;gap:20px;align-items:center}
.end .av{width:64px;height:64px;border-radius:50%;display:grid;place-items:center;font:700 22px "Chakra Petch",sans-serif;color:#fff;background:linear-gradient(135deg,var(--red),var(--blue));box-shadow:0 0 0 4px #ffffff10}
.end b{font-family:"Chakra Petch",sans-serif;font-size:22px;display:block;margin-bottom:4px;color:#fff}
.end p{margin:0;color:var(--soft);font-size:16px;line-height:1.65}
.end .row{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:10px}
.end .row a{display:inline-flex;align-items:center;gap:9px;min-height:46px;padding:0 18px;border-radius:12px;text-decoration:none;font-weight:600;font-size:15px;color:#fff;background:var(--bg3);border:1px solid var(--line2);transition:transform .2s,border-color .2s}
.end .row a:hover{transform:translateY(-2px);border-color:var(--violet)}
.end .row a.pri{background:linear-gradient(90deg,var(--red),var(--violet));border:0}
.end .row svg{width:17px;height:17px}
/* phone and tablet: a floating "Contents" pill that opens a sheet */
.pill{display:none;position:fixed;left:50%;bottom:16px;transform:translate(-50%,120px);z-index:35;max-width:calc(100vw - 32px);align-items:center;gap:10px;padding:8px 16px 8px 8px;border-radius:999px;border:1px solid var(--line2);background:#141821eb;backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);color:var(--ink);font:500 14.5px Inter,sans-serif;cursor:pointer;box-shadow:0 12px 40px -10px #000;transition:transform .35s cubic-bezier(.2,.9,.3,1.2)}
.pill.show{transform:translate(-50%,0)}
.pill .pi{flex:none;width:34px;height:34px;border-radius:50%;display:grid;place-items:center;background:linear-gradient(135deg,var(--red),var(--violet))}
.pill .pi svg{width:16px;height:16px}
.pill .pt{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pill .pp{color:var(--dim);font-variant-numeric:tabular-nums}
.sheet{position:fixed;inset:0;z-index:50;display:none}
.sheet.open{display:block}
.sheet .dim{position:absolute;inset:0;background:#000a;animation:fade .25s}
.sheet .box{position:absolute;left:0;right:0;bottom:0;max-height:78vh;overflow:auto;background:var(--bg2);border-top:1px solid var(--line2);border-radius:22px 22px 0 0;padding:10px 14px calc(18px + env(safe-area-inset-bottom));animation:slide .3s cubic-bezier(.2,.9,.3,1)}
.sheet .grab{width:44px;height:5px;border-radius:5px;background:var(--line2);margin:4px auto 10px}
.sheet .hd2{position:sticky;top:-10px;z-index:1;background:var(--bg2);padding-top:6px!important;display:flex;justify-content:space-between;align-items:center;padding:0 6px 8px}
.sheet .hd2 b{font:700 18px "Chakra Petch",sans-serif}
.sheet .hd2 button{width:40px;height:40px;border-radius:12px;border:1px solid var(--line2);background:var(--bg3);color:var(--ink);display:grid;place-items:center;cursor:pointer}
.sheet .hd2 svg{width:18px;height:18px}
.sheet .toc{position:static;max-height:none;overflow:visible;font-size:15.5px}
.sheet .toc a{padding:10px}
.sheet .toc b{display:none}
@keyframes fade{from{opacity:0}}
@keyframes slide{from{transform:translateY(100%)}}
@media(max-width:1320px){.layout{grid-template-columns:240px minmax(0,820px)}.rail{display:none}}
@media(max-width:1040px){
  .layout{grid-template-columns:minmax(0,760px)}
  .layout>.toc{display:none}
  .pill{display:flex}
  .hero .wrap{grid-template-columns:1fr}
  .hero .cover{max-width:560px}
}
@media(max-width:640px){
  body{font-size:16px}
  article{font-size:17px;line-height:1.75}
  article h2{margin-top:56px}
  table{font-size:14px}th,td{padding:9px 11px}
  .win{margin-inline:-4px}.win pre{padding:14px}.win code{font-size:13px}
  article h2 .num{width:40px;height:40px;font-size:18px;border-radius:12px}
  .byline .sep{display:none}
  .cover{padding:20px 18px 16px}
  .cover .big{font-size:96px}
  .pipe li{padding-bottom:12px}
  .pipe b{font-size:15.5px}
  .end{grid-template-columns:1fr}
  .end .av{width:52px;height:52px;font-size:18px}
  .end .row a{flex:1 1 auto;justify-content:center}
}
"""

POST_JS = """<script>
{
const flash=(b,txt,back,cls)=>{b.classList.add(cls||"ok");const o=b.innerHTML;b.textContent=txt;setTimeout(()=>{b.innerHTML=o;b.classList.remove(cls||"ok")},1600);};
document.querySelectorAll(".copy").forEach(b=>b.addEventListener("click",async()=>{
  const t=b.closest(".win").querySelector("code").innerText;
  try{await navigator.clipboard.writeText(t);flash(b,"Copied ✓");}catch(e){flash(b,"Select it");}
}));
document.querySelectorAll(".copylink").forEach(b=>b.addEventListener("click",async()=>{
  try{await navigator.clipboard.writeText(location.href.split("#")[0]);flash(b,"✓");}catch(e){flash(b,"!");}
}));
const bar=document.querySelector(".progress"),art=document.querySelector("article"),pill=document.querySelector(".pill");
const fg=document.querySelector(".ring .fg"),pct=document.querySelector(".ring .pct"),now=document.querySelector(".ring .now");
const sheet=document.querySelector(".sheet");
const links=[...document.querySelectorAll(".toc a")];
const heads=[...new Set(links.map(a=>a.getAttribute("href")))].map(h=>document.getElementById(decodeURIComponent(h.slice(1)))).filter(Boolean);
let last=null;
const onScroll=()=>{
  const r=art.getBoundingClientRect(),h=r.height-innerHeight,p=Math.min(1,Math.max(0,(-r.top)/Math.max(1,h)));
  bar.style.width=p*100+"%";
  let cur=null;for(const x of heads){if(x.getBoundingClientRect().top<Math.min(260,innerHeight*.4))cur=x;}
  const ci=cur?heads.indexOf(cur):-1;
  links.forEach(a=>{const i=heads.findIndex(x=>"#"+x.id===a.getAttribute("href"));a.classList.toggle("on",i===ci);a.classList.toggle("done",i>-1&&i<ci);});
  const name=cur?cur.dataset.name:"Introduction";
  if(fg){fg.style.strokeDashoffset=314.16*(1-p);pct.textContent=Math.round(p*100)+"%";}
  if(name!==last){last=name;if(now)now.innerHTML="Now reading<b></b>",now.querySelector("b").textContent=name;
    if(pill)pill.querySelector(".pt").textContent=name;}
  if(pill){pill.querySelector(".pp").textContent=Math.round(p*100)+"%";pill.classList.toggle("show",r.top<0&&r.bottom>innerHeight*.6);}
};
addEventListener("scroll",onScroll,{passive:true});addEventListener("resize",onScroll);onScroll();
const close=()=>{sheet.classList.remove("open");document.body.style.overflow="";};
if(pill)pill.addEventListener("click",()=>{sheet.classList.add("open");document.body.style.overflow="hidden";const on=sheet.querySelector("a.on");if(on)on.scrollIntoView({block:"nearest"});});
sheet.querySelector(".dim").addEventListener("click",close);
sheet.querySelector(".x").addEventListener("click",close);
sheet.querySelectorAll("a").forEach(a=>a.addEventListener("click",close));
addEventListener("keydown",e=>{if(e.key==="Escape")close();});
}
</script>"""

INDEX_CSS = COVER_CSS + """
.hero{position:relative;padding:clamp(48px,7vw,104px) 0 clamp(40px,5vw,64px);border-bottom:1px solid var(--line)}
.hero .wrap{position:relative;z-index:1}
.hero .kick{font:500 13px "JetBrains Mono",monospace;color:var(--dim);letter-spacing:.06em}
.hero .kick b{color:var(--mint);font-weight:500}
.hero h1{font-size:clamp(44px,7vw,88px);margin:10px 0 16px}
.hero h1 span{background:var(--grad);background-size:200% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;animation:sheen 8s ease-in-out infinite alternate}
@keyframes sheen{to{background-position:100% 0}}
.hero p{font-size:clamp(17px,1.5vw,20px);color:var(--soft);max-width:58ch;margin:0}
.bar2{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:14px 24px;margin:36px 0 26px}
.filters{display:flex;flex-wrap:wrap;gap:8px}
.filters button{display:inline-flex;align-items:center;gap:8px;min-height:40px;padding:0 8px 0 16px;border-radius:999px;border:1px solid var(--line2);background:var(--bg2);color:var(--soft);font:500 14.5px Inter,sans-serif;cursor:pointer;transition:all .2s}
.filters button:hover{border-color:var(--violet);color:#fff}
.filters button i{font-style:normal;min-width:24px;height:24px;padding:0 7px;border-radius:999px;display:grid;place-items:center;font-size:12px;background:var(--bg3);color:var(--dim)}
.filters button[aria-pressed=true]{color:#fff;border-color:transparent;background:linear-gradient(90deg,var(--red),var(--violet))}
.filters button[aria-pressed=true] i{background:#ffffff30;color:#fff}
.count{color:var(--dim);font-size:14.5px}
.count b{color:var(--ink)}
.posts{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,420px),1fr));gap:24px}
.post{position:relative;display:flex;flex-direction:column;border:1px solid var(--line);border-radius:22px;overflow:hidden;background:var(--bg2);text-decoration:none;color:inherit;transition:border-color .25s,transform .25s,box-shadow .25s}
.post[hidden]{display:none}
.post.pop{animation:pop .45s cubic-bezier(.2,.9,.3,1.2)}
@keyframes pop{from{opacity:0;transform:translateY(14px) scale(.98)}}
.post:hover{border-color:#b98bff88;transform:translateY(-4px);box-shadow:0 30px 60px -30px #000,0 0 0 1px #b98bff33}
.post .art{padding:22px;background:radial-gradient(80% 80% at 0% 0%,#3a081233,transparent),var(--bg)}
.post .art .cover{box-shadow:none}
.post .in{padding:24px 26px 26px;display:flex;flex-direction:column;gap:12px;flex:1}
.post .when{display:flex;flex-wrap:wrap;gap:6px 14px;color:var(--dim);font-size:14px}
.post .when b{color:var(--red);font-weight:600}
.post .when span{display:inline-flex;align-items:center;gap:6px}
.post .when svg{width:14px;height:14px}
.post h2{font-size:clamp(23px,2.2vw,30px);margin:0}
.post p{color:var(--soft);margin:0}
.post .go{margin-top:auto;display:inline-flex;align-items:center;gap:8px;color:#fff;font-weight:600;font-size:15px}
.post .go em{font-style:normal;display:inline-block;transition:transform .25s}
.post:hover .go em{transform:translateX(5px)}
.post .new{position:absolute;top:16px;right:16px;z-index:2;font:700 11.5px Inter,sans-serif;letter-spacing:.1em;padding:5px 10px;border-radius:999px;color:#07080c;background:var(--mint)}
/* the newest post is shown wide on laptops */
@media(min-width:1000px){
  .post.feat{grid-column:1/-1;flex-direction:row}
  .post.feat .art{flex:0 0 46%;display:flex;align-items:center;padding:36px;border-right:1px solid var(--line)}
  .post.feat .art .cover{width:100%}
  .post.feat .in{padding:44px 48px;justify-content:center;gap:16px}
  .post.feat h2{font-size:clamp(30px,2.8vw,42px)}
  .post.feat p{font-size:18px}
}
.empty{color:var(--dim);padding:24px 0}
"""

INDEX_JS = """<script>
{
const btns=[...document.querySelectorAll(".filters button")],cards=[...document.querySelectorAll(".post")],cnt=document.querySelector(".count");
document.querySelector(".filters").addEventListener("click",e=>{
  const b=e.target.closest("button");if(!b)return;
  btns.forEach(x=>x.setAttribute("aria-pressed",x===b));
  const t=b.dataset.t;let n=0;
  cards.forEach(c=>{const on=t==="All"||c.dataset.tags.split("|").includes(t);c.hidden=!on;n+=on;c.classList.remove("pop");if(on){void c.offsetWidth;c.classList.add("pop");}});
  cnt.innerHTML=`Showing <b>${n}</b> ${n===1?"post":"posts"}`+(t==="All"?"":` about <b></b>`);
  if(t!=="All")cnt.querySelectorAll("b")[1].textContent=t;
  document.querySelector(".empty").hidden=n>0;
});
}
</script>"""

SKY = '<div class="sky" aria-hidden="true"><i></i><i></i><i></i></div>'

def page_head(title, desc, url, ogtype, ogtitle, ogimg, css):
    og = (f'<meta property="og:image" content="{esc(ogimg)}">\n<meta property="og:image:width" content="1200">\n'
          f'<meta property="og:image:height" content="630">') if ogimg else ""
    return fill(HEAD, extra_css=css, title=esc(title), desc=esc(desc), author=esc(AUTHOR),
                url=esc(url), ogtype=ogtype, ogtitle=esc(ogtitle), ogimage=og)

def foot(script, posts):
    series = sorted({p["series"] for p in posts if p.get("series")})
    series_links = "".join(f'<a href="/blog/" style="--c:var(--red)">{esc(s)}</a>' for s in series)
    p = posts[0] if posts else None
    latest = (f'<b>Latest post</b><a href="/blog/{esc(p["slug"])}/"><small>{nice_date(p["date_obj"])}</small>'
              f'<span>{nb(esc(p["title"]))}</span></a>') if p else ""
    return fill(FOOT, year=datetime.date.today().year, author=esc(AUTHOR), linkedin=LINKEDIN, email=EMAIL,
                ic_in=ICONS["in"], ic_gh=ICONS["gh"], ic_mail=ICONS["mail"], ic_up=ICONS["up"],
                series_links=series_links, latest=latest, script=script)

def toc_html(p):
    out = ""
    for t in p["toc"]:
        m = re.match(r"Step (\d+): (.*)", t["name"])
        k = f'<span class="k">{m.group(1)}</span>' if m else '<span class="k d">·</span>'
        out += f'<a href="#{esc(t["id"])}">{k}<span>{esc(m.group(2) if m else t["name"])}</span></a>'
    return out

def gradient_title(title):
    # colour the part after the last comma (e.g. "ROM Code to U-Boot") with the red-to-blue gradient
    t = esc(title)
    if ", " in t:
        a, b = t.rsplit(", ", 1)
        return f'{nb(a)}, <span class="gr">{nb(b)}</span>'
    return nb(t)

def build_post(p, has_og, posts):
    url = f"{SITE}/blog/{p['slug']}/"
    series = f"{p['series']} · Part {p['part']}" if p.get("series") else ""
    toc = toc_html(p)
    share = "https://www.linkedin.com/sharing/share-offsite/?url=" + urllib.parse.quote(url, safe="")
    share_html = (f'<div class="share"><a href="{esc(share)}" target="_blank" rel="noopener" aria-label="Share on LinkedIn" title="Share on LinkedIn">{ICONS["in"]}</a>'
                  f'<button class="copylink" type="button" aria-label="Copy link" title="Copy link">{ICONS["link"]}</button></div>')
    steps_total = sum(1 for t in p["toc"] if re.match(r"Step \d+:", t["name"]))
    body = p["html"]
    # name each h2 for the "Now reading" labels, and say "Step N of M" above step headings
    names = {t["id"]: re.sub(r"^Step \d+: ", "", t["name"]) for t in p["toc"]}
    body = re.sub(r'<h2 id="([^"]+)"', lambda m: f'<h2 id="{m.group(1)}" data-name="{esc(names.get(m.group(1), ""))}"', body)
    if steps_total:
        body = re.sub(r'(<h2 id="[^"]+" data-name="[^"]*" class="step"><span class="num">(\d+)</span>)(.*?)</h2>',
                      lambda m: f'{m.group(1)}<span><span class="of">Step {m.group(2)} of {steps_total}</span>{m.group(3)}</span></h2>', body)
    # soft reveal for headings, code windows and tables
    body = body.replace('<div class="win ', '<div class="rv win ').replace('<div class="tbl">', '<div class="rv tbl">')
    ld = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": p["title"],
          "datePublished": p["date"], "author": {"@type": "Person", "name": AUTHOR, "url": SITE},
          "description": p["description"], "url": url}
    out = page_head(f'{p["title"]} | {AUTHOR}', p["description"], url, "article", p["title"],
                    f"{url}og.png" if has_og else "", POST_CSS)
    out += f"""<div class="progress" aria-hidden="true"></div>
<header class="hero">{SKY}<div class="wrap">
  <div>
    {f'<a class="series" href="/blog/">{esc(series)}</a>' if series else ""}
    <h1>{gradient_title(p["title"])}</h1>
    <p class="desc">{nb(esc(p["description"]))}</p>
    <div class="byline"><span class="av">AA</span><span class="who"><b>{esc(AUTHOR)}</b><span class="meta"><span>{ICONS["cal"]}{nice_date(p["date_obj"])}</span><span>{ICONS["clock"]}{p["minutes"]} min read</span></span></span><span class="sep"></span>{share_html}</div>
  </div>
  {cover_html(p)}
</div></header>
<div class="wrap layout">
<nav class="toc" aria-label="On this page"><b>On this page</b>{toc}</nav>
<article>
{body}
<div class="filed"><span class="l">Filed under</span>{tag_html(p["tags"])}</div>
<div class="end rv"><span class="av">AA</span><div><b>Thanks for reading</b><p>I'm an embedded Linux engineer in Lithuania, working with Yocto, BSPs, kernels and bootloaders on STM32MP2 and i.MX93. Questions, corrections or ideas for the next part are welcome.</p></div>
<div class="row"><a class="pri" href="{LINKEDIN}" target="_blank" rel="noopener">{ICONS["in"]}Connect on LinkedIn</a><a href="mailto:{EMAIL}">{ICONS["mail"]}Email me</a><a href="/blog/">{ICONS["list"]}More posts</a></div></div>
</article>
<aside class="rail">
  <div class="ring"><svg viewBox="0 0 120 120" aria-hidden="true"><defs><linearGradient id="rg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff3b4e"/><stop offset=".5" stop-color="#b98bff"/><stop offset="1" stop-color="#3aa0ff"/></linearGradient></defs><circle class="bg" cx="60" cy="60" r="50"/><circle class="fg" cx="60" cy="60" r="50"/></svg><div class="pct">0%</div><div class="now">Now reading<b>Introduction</b></div></div>
  {share_html}
</aside>
</div>
<button class="pill" type="button" aria-label="Open contents"><span class="pi">{ICONS["list"]}</span><span class="pt">Introduction</span><span class="pp">0%</span></button>
<div class="sheet" role="dialog" aria-label="Contents"><div class="dim"></div><div class="box"><div class="grab"></div><div class="hd2"><b>Contents</b><button class="x" type="button" aria-label="Close">{ICONS["x"]}</button></div><nav class="toc">{toc}</nav></div></div>
<script type="application/ld+json">{json.dumps(ld)}</script>
"""
    out += foot(POST_JS, posts)
    d = ROOT / "blog" / p["slug"]; d.mkdir(parents=True, exist_ok=True)
    (d / "index.html").write_text(out, encoding="utf-8")

def build_index(posts):
    url = f"{SITE}/blog/"
    desc = "Hands-on write-ups on embedded Linux, bootloaders, Yocto and robotics, with every command and the real problems I hit."
    out = page_head(f"Blog | {AUTHOR}", desc, url, "website", f"Blog | {AUTHOR}", "", INDEX_CSS)
    counts = {}
    for p in posts:
        for t in p["tags"]:
            counts[t] = counts.get(t, 0) + 1
    tags = ["All"] + sorted(counts)
    counts["All"] = len(posts)
    items = ""
    for i, p in enumerate(posts):
        series = f"<b>{esc(p['series'])} · Part {esc(p['part'])}</b>" if p.get("series") else ""
        items += f"""<a class="post rv{' feat' if i == 0 else ''}" href="/blog/{esc(p['slug'])}/" data-tags="{esc('|'.join(p['tags']))}">
  {'<span class="new">NEW</span>' if i == 0 else ''}
  <div class="art">{cover_html(p)}</div>
  <div class="in"><div class="when">{series}<span>{ICONS["cal"]}{nice_date(p['date_obj'])}</span><span>{ICONS["clock"]}{p['minutes']} min read</span></div>
  <h2>{nb(esc(p['title']))}</h2><p>{nb(esc(p['description']))}</p><div>{tag_html(p['tags'])}</div><span class="go">Read the post <em>→</em></span></div>
</a>"""
    filters = "".join(f'<button type="button" data-t="{esc(t)}" aria-pressed="{str(t == "All").lower()}">{esc(t)}<i>{counts[t]}</i></button>' for t in tags)
    n = len(posts)
    out += f"""<header class="hero">{SKY}<div class="wrap"><div class="kick"><b>$</b> ls ~/blog</div><h1><span>Blog</span></h1><p>{esc(desc)}</p></div></header>
<main class="wrap">
<div class="bar2"><div class="filters" role="group" aria-label="Filter by topic">{filters}</div><div class="count" aria-live="polite">Showing <b>{n}</b> {"post" if n == 1 else "posts"}</div></div>
<div class="posts">{items}</div>
<p class="empty" hidden>No posts with this tag yet.</p>
</main>
"""
    out += foot(INDEX_JS, posts)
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


HOME_OG = """<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
{fonts}
*{box-sizing:border-box}body{margin:0;width:1200px;height:630px;background:#07080c;color:#eeede8;font-family:Inter,sans-serif;position:relative;overflow:hidden}
.glow{position:absolute;inset:0;background:radial-gradient(55% 90% at 0% 0%,#40091a 0%,transparent 70%),radial-gradient(50% 90% at 100% 100%,#0a2a55 0%,transparent 70%)}
.grid{position:absolute;inset:0;background-image:linear-gradient(#ffffff0a 1px,transparent 1px),linear-gradient(90deg,#ffffff0a 1px,transparent 1px);background-size:48px 48px;-webkit-mask-image:radial-gradient(ellipse 70% 70% at 50% 45%,#000 10%,transparent 75%)}
.line{position:absolute;left:0;right:0;bottom:0;height:8px;background:linear-gradient(90deg,#ff3b4e,#b98bff,#3aa0ff)}
h1{position:absolute;left:0;right:0;top:58px;text-align:center;font-family:"Chakra Petch",sans-serif;font-size:72px;line-height:1;margin:0;letter-spacing:-.01em}
.sub{position:absolute;left:0;right:0;top:146px;text-align:center;font-size:27px;color:#c9ccd4}
.caps{position:absolute;left:70px;right:70px;top:200px;display:grid;grid-template-columns:1fr 1fr;gap:40px}
.cap{display:flex;flex-direction:column;align-items:center}
.cap svg{width:430px;height:auto}
.cap b{font-family:"Chakra Petch",sans-serif;font-size:36px;margin-top:-6px}
.cap span{font-size:21px;color:#9a9ca6;margin-top:4px}
.r b{color:#ff3b4e}.b b{color:#3aa0ff}
.url{position:absolute;right:56px;bottom:30px;color:#9a9ca6;font-size:20px}
</style></head><body><div class="glow"></div><div class="grid"></div><div class="line"></div>
<h1>Abdelrahman Abdellatif</h1><div class="sub">Embedded Linux engineer · Lithuania</div>
<div class="caps"><div class="cap r">{red}<b>Go deep</b><span>Embedded Systems &amp; Embedded Linux</span></div>
<div class="cap b">{blue}<b>Make it move</b><span>Robotics &amp; ROS 2</span></div></div>
<div class="url">abdelrahman-abdellatif.github.io</div>
</body></html>"""

def build_home_og(pg):
    # the two capsule drawings are taken straight from index.html, so the picture always matches the site
    page = (ROOT / "index.html").read_text(encoding="utf-8")
    svgs = re.findall(r'<svg viewBox="0 0 340 170".*?</svg>', page, re.S)
    if len(svgs) < 2:
        print("home preview skipped: capsules not found in index.html"); return
    pg.set_content(fill(HOME_OG, fonts=font_css(), red=svgs[0], blue=svgs[1]))
    pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(300)
    pg.screenshot(path=str(ROOT / "og.png"))

def write_sitemap(posts):
    urls = [(f"{SITE}/", None), (f"{SITE}/blog/", posts[0]["date"] if posts else None)]
    urls += [(f"{SITE}/blog/{p['slug']}/", p["date"]) for p in posts]
    body = "".join(f"  <url><loc>{esc(u)}</loc>{f'<lastmod>{d}</lastmod>' if d else ''}</url>\n" for u, d in urls)
    (ROOT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + body + "</urlset>\n", encoding="utf-8")
    (ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE}/sitemap.xml\n", encoding="utf-8")

def build_og(posts):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(**({"executable_path": os.environ["CHROME"]} if os.environ.get("CHROME") else {}))
        pg = b.new_page(viewport={"width": 1200, "height": 630})
        for p in posts:
            series = f"{p['series']} · Part {p['part']}" if p.get("series") else "Blog"
            steps = [t.strip() for t in p.get("chain", "").split(",") if t.strip()] or p["tags"][:4]
            chain = '<i>→</i>'.join(f"<span>{esc(t)}</span>" for t in steps)
            title = esc(p["title"]).replace("-", "‑")  # keep words like U-Boot on one line
            pg.set_content(fill(OG_HTML, fonts=font_css(), series=esc(series), title=title, chain=chain))
            pg.evaluate("document.fonts.ready"); pg.wait_for_timeout(300)
            pg.screenshot(path=str(ROOT / "blog" / p["slug"] / "og.png"))
        build_home_og(pg)
        b.close()

def main():
    posts = sorted((parse(f) for f in (ROOT / "posts").glob("*.md")), key=lambda p: p["date_obj"], reverse=True)
    want_og = "--og" in sys.argv
    for p in posts:
        build_post(p, want_og or (ROOT / "blog" / p["slug"] / "og.png").exists(), posts)
    if want_og:
        build_og(posts)
    build_index(posts)
    write_sitemap(posts)
    print(f"built {len(posts)} post(s)")

if __name__ == "__main__":
    main()
