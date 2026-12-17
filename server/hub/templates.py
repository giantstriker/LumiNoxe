from __future__ import annotations

import html
import json
from typing import Any

from i18n import LANG_SWITCHER_CSS, LANG_SWITCHER_JS, format_duration_i18n, render_lang_switcher, tr
from storage import format_bytes

LANDSCAPE = '''<svg class="landscape" aria-hidden="true" viewBox="0 0 460 116" preserveAspectRatio="xMidYMax slice">
  <defs>
    <pattern id="hatch" width="4" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(34)">
      <path d="M0 0V5" stroke="#927658" stroke-width=".85"/>
    </pattern>
    <path id="ridge" d="M0 42Q26 46 52 62T108 78Q139 79 174 92T246 116H0Z"/>
  </defs>
  <circle cx="305" cy="52" r="30" fill="#d97757"/>
  <path d="M0 80L59 43L78 49L124 28L181 63L206 55L259 83L325 60L343 65L413 34L460 67V116H0Z" fill="#e5daca"/>
  <path d="M0 82Q49 54 96 60T192 83T294 76T384 61T460 34V116H0Z" fill="#c7c8b6"/>
  <path d="M460 52Q413 57 370 80T243 94T130 116H460Z" fill="#8c9984"/>
  <use href="#ridge" fill="#f1e1cb"/><use href="#ridge" fill="url(#hatch)"/>
  <path d="M460 80Q414 72 356 93T245 116H460Z" fill="#56685b"/>
  <path d="M0 82Q43 74 90 94T188 116H0Z" fill="#ad7154"/>
  <path d="M178 28q7 0 10 5q3-7 10-8m7 16q5-1 8 3q2-5 8-6m-11-22q4 0 6 3q1-4 6-5" fill="none" stroke="#635745" stroke-linecap="round" stroke-width="1.5"/>
</svg>'''

UI_HEAD = """
<script>
function setTheme(mode){
  document.documentElement.dataset.theme=mode;
  try {localStorage.setItem("lp_theme",mode)} catch {}
}
try {setTheme(localStorage.getItem("lp_theme") || "light")} catch {}
</script>
<style>
:root[data-theme=dark]{
 color-scheme:dark;--lp-paper:#14191e;--lp-oat:#29323b;--lp-card:#1e252c;--lp-line:#414c57;
 --lp-ink:#f5efe6;--lp-muted:#bbc2ca;--lp-clay:#f09b78;--lp-rust:#ffad89
}
[data-theme=dark] :is(.box input,.tok,.token-val,.panel input,.btn-ghost,.btn-lan,.btn-sm,.token-bar,th){
 background:var(--lp-oat);color:var(--lp-ink);border-color:var(--lp-line)
}
[data-theme=dark] .landscape{filter:brightness(.67) saturate(.85)}
body :is(.submit-btn,.btn-primary,.btn-enter,.act-btn){background:#ae472a;color:white}
body :is(.danger,.btn-del,[data-act=disable],form[action$=logout] button){
 color:var(--lp-rust);background:transparent;border:1px solid currentColor;border-radius:9px
}
#theme{border:1px solid var(--lp-line);background:var(--lp-card);color:var(--lp-ink);border-radius:12px;min-height:38px;padding:0 14px;cursor:pointer}
.fixed-tr #theme{margin-right:12px}
button:hover,a:hover{filter:brightness(.92)}
button:active{filter:brightness(.82)}
button:disabled{opacity:.55;cursor:wait}
button[aria-busy=true]::after{content:" …"}
body .hdr-actions details{position:relative}
body .hdr-actions summary{cursor:pointer;min-width:44px;min-height:44px;display:grid;place-items:center}
body .hdr-actions details form{position:absolute;z-index:10;right:0;background:var(--lp-card);padding:12px;border-radius:12px;box-shadow:0 6px 20px #0002;white-space:nowrap}
body :focus-visible{outline:3px solid var(--lp-clay)!important;outline-offset:3px}
#ask{background:var(--lp-card);color:var(--lp-ink);border:1px solid var(--lp-line);border-radius:18px;padding:24px;width:min(420px,94vw)}
#ask::backdrop{background:#10151c99}
#ask p{white-space:pre-line;overflow-wrap:anywhere;margin:0 0 24px}
#ask form{display:flex;justify-content:flex-end;gap:12px}
#ask button{border-radius:10px;padding:10px 18px;cursor:pointer;background:var(--lp-oat);color:var(--lp-ink);border:1px solid var(--lp-line)}
#ask button:last-child{color:var(--lp-rust);border-color:currentColor;background:transparent}
body .btns a.go{background:var(--lp-oat);color:var(--lp-ink);border:1px solid var(--lp-line)}
#mobile-nav{display:none}
body .hdr-actions,body .card-actions,body .gen-row{gap:10px;flex-wrap:wrap}
.lp-tab-page{display:block}
#lp-page-settings{display:none}
.lp-mobile-only{display:none!important}
@media(max-width:760px),html.lp-apk{
 .lp-mobile-only{display:inline-flex!important}
 body{padding:14px 12px 24px!important}
 body :is(button,.btn-enter,.btn-lan,.btn-relay,.btn-ghost,.lang-opt,#theme){min-height:40px;min-width:40px}
 #ask{margin:auto 0 0;width:100%;max-width:none;border-radius:20px 20px 0 0;padding-bottom:calc(20px + env(safe-area-inset-bottom))}
 #ask button{flex:1}
 .box form .submit-btn{position:sticky;bottom:calc(12px + env(safe-area-inset-bottom));width:100%}
 body .gen-row .btn-primary{width:100%}
 body .panel td button{margin-block:6px}
 body:has(#mobile-nav){padding-bottom:calc(84px + env(safe-area-inset-bottom))!important}
 html.lp-apk #mobile-nav{display:none!important}
 html.lp-apk body{padding-bottom:20px!important}
 .lp-tab-page{display:none!important}
 .lp-tab-page.lp-tab-active{display:block!important}
 body .grid{grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:10px!important}
 body .grid .card{padding:11px!important;min-width:0;border-radius:12px!important;gap:5px!important}
 body .grid .card .name{font-size:14px!important;gap:5px!important}
 body .grid .card .meta{font-size:10.5px!important;line-height:1.35}
 body .grid .card-actions{display:grid!important;grid-template-columns:1fr;gap:6px!important;margin-top:6px!important}
 body .grid .card :is(.btn-enter,.btn-lan,.btn-relay){min-height:32px!important;min-width:0!important;padding:6px 8px!important;font-size:11.5px!important;border-radius:8px!important}
 body .grid .card :is(.btn-del,.btn-rename){min-height:24px!important;min-width:0!important;padding:2px 6px!important;font-size:10.5px!important}
 #mobile-nav{position:fixed;inset:auto 0 0;z-index:20;display:flex;gap:8px;background:var(--lp-card);border-top:1px solid var(--lp-line);padding:8px 12px calc(8px + env(safe-area-inset-bottom))}
 #mobile-nav a,#mobile-nav button{flex:1;display:grid;place-items:center;text-decoration:none;color:var(--lp-muted);background:transparent;border:0;min-height:42px;border-radius:11px;font-size:13px;font-weight:600;cursor:pointer}
 #mobile-nav a[aria-current],#mobile-nav button[aria-current]{color:var(--lp-rust);background:var(--lp-peachy, #faece4)}
 .wrap :is(.grid,.empty,.panel,.token-bar){scroll-margin-block:16px 100px}
 body .wrap{padding-bottom:12px}
}
</style>
"""

UI_BODY = """
<dialog id="ask" aria-labelledby="question"><p id="question"></p><form method="dialog">
<button autofocus value="no"></button><button value="yes"></button></form></dialog>
<script>
const rootEl=document.documentElement;
if(window.LumiNoxeAndroid)rootEl.classList.add("lp-apk");
const words=({"zh-CN":["取消","确认","明亮","暗色"],"zh-TW":["取消","確認","明亮","暗色"],ja:["キャンセル","確認","ライト","ダーク"]})[rootEl.lang]||["Cancel","Confirm","Light","Dark"];
const askBox=document.getElementById("ask");
askBox.querySelectorAll("button").forEach((b,i)=>b.textContent=words[i]);
async function runOnce(button,action){
 if(button.disabled)return;
 button.disabled=true;
 button.setAttribute("aria-busy","true");
 try {await action()} finally {button.disabled=false;button.removeAttribute("aria-busy")}
}
document.getElementById("invNote")?.addEventListener("keydown",e=>{
 if(e.key==="Enter" && !e.isComposing)document.querySelector(".btn-primary")?.click();
});
function ask(message){
 if(!askBox || typeof askBox.showModal!=="function")return Promise.resolve(window.confirm(message));
 if(askBox.open)return Promise.resolve(false);
 askBox.returnValue="";
 document.getElementById("question").textContent=message;
 return new Promise(resolve=>{
   askBox.addEventListener("close",()=>resolve(askBox.returnValue==="yes"),{once:true});
   try { askBox.showModal(); } catch { resolve(window.confirm(message)); }
 });
}
const portalPages={
 overview:document.getElementById("lp-page-overview"),
 devices:document.getElementById("lp-page-devices"),
 settings:document.getElementById("lp-page-settings")
};
const hasRealPortalTabs=!!(portalPages.overview && portalPages.devices && portalPages.settings);
window.__LP_SET_PORTAL_TAB__=function(tabKey){
 if(!hasRealPortalTabs)return false;
 const key=(tabKey==="devices"||tabKey==="settings")?tabKey:"overview";
 Object.entries(portalPages).forEach(([k,el])=>{
   if(el)el.classList.toggle("lp-tab-active",k===key);
 });
 const navEl=document.getElementById("mobile-nav");
 if(navEl){
   navEl.querySelectorAll("[data-tab]").forEach(btn=>{
     if(btn.dataset.tab===key)btn.setAttribute("aria-current","location");
     else btn.removeAttribute("aria-current");
   });
 }
 try{window.scrollTo(0,0)}catch(_){}
 return true;
};
const panels=Array.from(document.querySelectorAll(".wrap .panel"));
if(hasRealPortalTabs){
 if(!window.LumiNoxeAndroid){
   const nav=document.createElement("nav");
   nav.id="mobile-nav";
   const tabLabels=window.__LP_TAB_LABELS__||(["zh-CN","zh-TW"].includes(rootEl.lang)?["概览","设备","设置"]:(rootEl.lang==="ja"?["概要","端末","設定"]:["Overview","Devices","Settings"]));
   [["overview",tabLabels[0]],["devices",tabLabels[1]],["settings",tabLabels[2]]].forEach(([key,lbl],idx)=>{
     const b=document.createElement("button");
     b.type="button";
     b.dataset.tab=key;
     b.textContent=lbl;
     if(idx===0)b.setAttribute("aria-current","location");
     b.onclick=()=>window.__LP_SET_PORTAL_TAB__(key);
     nav.append(b);
   });
   document.body.append(nav);
 }
}else if(panels.length>=2){
 const nav=document.createElement("nav");
 nav.id="mobile-nav";
 const targets=[document.querySelector("header"),...panels].filter(Boolean);
 const names=({"zh-CN":["概览","设备","设置"],"zh-TW":["概覽","裝置","設定"],ja:["概要","端末","設定"]})[rootEl.lang]||["Overview","Devices","Settings"];
 targets.forEach((target,i)=>{
   const a=document.createElement("a");
   target.id ||= "section-"+i;
   a.href="#"+target.id;
   const heading=(i>0) ? (target.querySelector("h2,h3")?.textContent||"").trim() : "";
   a.textContent=heading ? (heading.length>8 ? heading.slice(0,8) : heading) : (names[i]||("Section "+(i+1)));
   if(!i)a.setAttribute("aria-current","location");
   a.onclick=()=>{
     nav.querySelector("[aria-current]")?.removeAttribute("aria-current");
     a.setAttribute("aria-current","location");
   };
   nav.append(a);
 });
 if(targets.length>=2)document.body.append(nav);
}
const theme=document.createElement("button");
theme.type="button";theme.id="theme";
function paintTheme(){theme.textContent=rootEl.dataset.theme==="dark"?"☀ "+words[2]:"☾ "+words[3]}
theme.onclick=()=>{setTheme(rootEl.dataset.theme==="dark"?"light":"dark");paintTheme()};
paintTheme();
window.__LP_PORTAL_ACTIONS__={
 toggleTheme:()=>{theme.click();return rootEl.dataset.theme==="dark"},
 isDark:()=>rootEl.dataset.theme==="dark",
 logout:()=>{const f=document.querySelector('form[action$="/logout"]');if(f)f.requestSubmit?f.requestSubmit():f.submit();},
 hasAdmin:()=>!!document.querySelector('a[href="/admin"]')
};
const themeSlot=document.getElementById("lp-settings-theme-slot");
if(themeSlot && (window.LumiNoxeAndroid || matchMedia("(max-width:760px)").matches)){
 themeSlot.append(theme);
}else{
 const langBox=document.querySelector(".lang-wrap");
 if(langBox?.classList.contains("fixed-tr"))langBox.prepend(theme);
 else if(langBox)langBox.before(theme);
 else document.body.prepend(theme);
}
document.addEventListener("submit",async e=>{
 const form=e.target;
 if(form===askBox.querySelector("form"))return;
 if(form.action.endsWith("/logout")){
   e.preventDefault();
   if(!await ask(form.innerText.trim()+"？"))return;
   form.submit();
 }
 if(!e.defaultPrevented && e.submitter)e.submitter.disabled=true;
});
window.addEventListener("pageshow",()=>document.querySelectorAll("button[type=submit]:disabled").forEach(b=>b.disabled=false));
</script>
"""

EDITORIAL_CSS = """
  :root {
    --lp-paper:#f9f8f5; --lp-oat:#f0eee6; --lp-card:#fffefa; --lp-line:#e5e3db;
    --lp-ink:#292824; --lp-muted:#706e65; --lp-clay:#d97757; --lp-rust:#ad4f32;
    --lp-serif:Georgia,"Noto Serif SC","Songti SC",SimSun,"Yu Mincho",serif;
  }
  h1,h2,.name { font-family:var(--lp-serif); text-wrap:balance; overflow-wrap:anywhere }
  button,input { font-family:inherit }
  a,button,input { transition:background-color .16s,border-color .16s,box-shadow .16s }
  :focus-visible { outline:2px solid var(--lp-clay); outline-offset:3px }
  .lang-box-btn,.lang-menu,.lang-opt { background:var(--lp-card); border-color:var(--lp-line); color:var(--lp-ink); box-shadow:none }
  .lang-menu { box-shadow:0 8px 24px #33250d12 }
  .lang-box-btn:hover,.lang-opt:hover,.lang-opt.active { background:var(--lp-oat); color:var(--lp-rust); border-color:#d9c4b6 }
  body:has(>.box) { padding:68px 16px 32px }
  body .box { max-width:460px; padding:32px 38px; border-radius:22px }
  .landscape { display:block; width:100%; pointer-events:none }
  .box .landscape { margin:-32px -38px 28px; width:calc(100% + 76px); border-radius:21px 21px 0 0; background:#f6efe3 }
  .box h1 { font-size:clamp(22px,4vw,27px); letter-spacing:-.025em }
  .box p.sub,.note,.foot { line-height:1.75 }
  .box label { margin:17px 0 7px; font-weight:600 }
  .box input,.tok { color:var(--lp-ink); background:#fbfaf7; border-color:#dad7cd }
  .box input { min-height:44px }
  .box input:focus { outline:none; border-color:var(--lp-clay); box-shadow:0 0 0 3px #d977571c }
  .cap-row input::placeholder { text-overflow:ellipsis }
  .box .cap-img { width:min(40%,156px); height:44px }
  .box .submit-btn { min-height:46px; margin-top:24px; border-radius:12px }
  .submit-btn:after { content:" →"; margin-left:8px }
  .wrap { overflow-wrap:anywhere }
  .wrap header { padding:24px 0; margin-bottom:24px; gap:18px }
  .wrap h1 { font-size:clamp(25px,3vw,36px); letter-spacing:-.025em }
  .wrap h2 { font-size:20px; color:var(--lp-ink) }
  .wrap .stats { margin-top:10px; line-height:1.7 }
  .wrap .token-bar { padding:14px 18px; margin-bottom:24px; border-color:transparent }
  .wrap .token-val { display:inline-block; background:#fffaf3; margin:3px }
  .wrap .grid { gap:20px; grid-template-columns:repeat(auto-fill,minmax(min(100%,296px),1fr)) }
  .grid .card { padding:22px; border-radius:18px; box-shadow:0 4px 18px #33250d05; gap:7px }
  .grid .offline { opacity:1; background:#f4f3ef; color:#66645d }
  .card .name { font-size:22px; margin:14px 0 4px }
  .name svg { width:24px; vertical-align:-4px; margin-right:10px; color:var(--lp-rust) }
  .offline .name svg { color:var(--lp-muted) }
  .card .meta { line-height:1.6; overflow-wrap:anywhere }
  .card .card-actions { margin-top:auto; padding-top:16px; flex-wrap:wrap }
  .card .btn-lan { white-space:normal }
  .btn-del { flex-shrink:0 }
  .wrap .panel { overflow-x:auto; padding:22px }
  .wrap th { background:var(--lp-oat) }
  .wrap .empty { padding:0 0 40px; overflow:hidden; background:var(--lp-card); border:1px solid var(--lp-line) }
  .empty .landscape { max-width:460px; margin:0 auto 28px; mask-image:linear-gradient(90deg,transparent,#000 22%,#000 78%,transparent) }
  .empty-sub { padding:0 16px }
  @media(max-width:540px) {
    body .box { padding:24px 20px }
    .box .landscape { margin:-24px -20px 22px; width:calc(100% + 40px) }
    .wrap header { padding:8px 0 18px }
    .wrap .hdr-actions { gap:6px }
    .wrap .panel { padding:14px }
  }
"""

BASE_CSS = (
    """
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei", "Meiryo", sans-serif;
    background: var(--lp-paper); color: var(--lp-ink); min-height: 100vh;
  }
  a { color: #923f28; }
"""
    + LANG_SWITCHER_CSS
)


def _effective_title(title: str, lang: str) -> str:
    # If using the built-in Chinese default title, localize it automatically per selected language
    if not title or title in ("LumiNoxe 私有云串流中心", "LumiNoxe Cloud Streaming Hub"):
        return tr(lang, "default_title")
    return title


def _captcha_css() -> str:
    return """
  .cap-row { display: flex; align-items: center; gap: 8px; }
  .cap-row input { flex: 1; min-width: 0; }
  .cap-img {
    flex: 0 0 auto; width: 156px; height: 42px; border-radius: 9px; overflow: hidden;
    border: 1px solid var(--lp-line); background: var(--lp-card); cursor: pointer;
    display: flex; align-items: center; justify-content: center;
  }
  .cap-img svg { width: 100%; height: 100%; display: block; }
  .cap-img:hover { border-color: #923f28; }
"""


def _captcha_html(captcha: dict[str, str] | None, lang: str) -> str:
    if not captcha:
        return ""
    cid = html.escape(captcha.get("id", ""))
    mode = captcha.get("mode", "intl")
    ph_key = "cap_ph_cn" if mode == "cn" else "cap_ph_intl"
    svg = captcha.get("svg", "")
    tip = html.escape(tr(lang, "cap_refresh"))
    return (
        f'<label for="capAns">{html.escape(tr(lang, "cap_lbl"))}</label>'
        f'<input type="hidden" id="capId" name="captcha_id" value="{cid}">'
        '<div class="cap-row">'
        f'<input id="capAns" name="captcha_answer" type="text" autocomplete="off" '
        f'placeholder="{html.escape(tr(lang, ph_key))}" required>'
        f'<div id="capBox" class="cap-img" title="{tip}" role="button" tabindex="0">{svg}</div>'
        '</div>'
    )


def _captcha_js(lang: str) -> str:
    cfg = json.dumps(
        {
            "phCn": tr(lang, "cap_ph_cn"),
            "phIntl": tr(lang, "cap_ph_intl"),
        },
        ensure_ascii=False,
    )
    return (
        "<script>(function(){"
        f"const C={cfg};"
        "const box=document.getElementById('capBox');"
        "const idEl=document.getElementById('capId');"
        "const ansEl=document.getElementById('capAns');"
        "if(!box||!idEl) return;"
        "async function refreshCap(){"
        "  try{"
        "    const r=await fetch('/lp-auth/captcha/new',{cache:'no-store'});"
        "    if(!r.ok) return;"
        "    const d=await r.json();"
        "    idEl.value=d.id||'';"
        "    box.innerHTML=d.svg||'';"
        "    if(ansEl){ ansEl.value=''; ansEl.placeholder=(d.mode==='cn')?C.phCn:C.phIntl; ansEl.focus(); }"
        "  }catch(e){}"
        "}"
        "box.addEventListener('click',refreshCap);"
        "box.addEventListener('keydown',function(ev){ if(ev.key==='Enter'||ev.key===' '){ ev.preventDefault(); refreshCap(); } });"
        "})();</script>"
    )


def render_login(
    title: str,
    error: str = "",
    info: str = "",
    next_url: str = "/",
    lang: str = "zh-CN",
    captcha: dict[str, str] | None = None,
) -> str:
    safe_title = html.escape(_effective_title(title, lang))
    safe_next = html.escape(next_url or "/")
    err_html = f'<div class="err">{html.escape(error)}</div>' if error else ""
    info_html = f'<div class="info">{html.escape(info)}</div>' if info else ""
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title} · {html.escape(tr(lang, "login_title"))}</title>
<style>
  {BASE_CSS}
  body {{ display: flex; align-items: center; justify-content: center; padding: 16px; }}
  .box {{
    width: 100%; max-width: 390px; background: var(--lp-card); border: 1px solid var(--lp-line);
    border-radius: 16px; padding: 28px 26px; box-shadow: 0 12px 42px rgba(65,49,26,.06);
  }}
  h1 {{ margin: 0 0 6px; font-size: 22px; }}
  p.sub {{ margin: 0 0 20px; color: var(--lp-muted); font-size: 13px; }}
  label {{ display: block; font-size: 13px; color: var(--lp-ink); margin: 12px 0 6px; }}
  input {{
    width: 100%; padding: 11px 13px; border-radius: 10px; border: 1px solid var(--lp-line);
    background: var(--lp-card); color: var(--lp-ink); font-size: 14px; outline: none;
  }}
  input:focus {{ border-color: var(--lp-clay); }}
  button.submit-btn {{
    margin-top: 20px; width: 100%; padding: 11px; border: 0; border-radius: 10px;
    background: var(--lp-rust); color: #fff; font-size: 15px; font-weight: 600; cursor: pointer;
  }}
  button.submit-btn:hover {{ background: #923f28; }}
  .err {{ margin-bottom: 14px; padding: 10px 12px; border-radius: 8px; background: rgba(192,72,53,.15); border: 1px solid rgba(192,72,53,.4); color: #992f29; font-size: 13px; }}
  .info {{ margin-bottom: 14px; padding: 10px 12px; border-radius: 8px; background: rgba(61,130,93,.14); border: 1px solid rgba(61,130,93,.4); color: #28644b; font-size: 13px; }}
  .foot {{ margin-top: 16px; text-align: center; font-size: 13px; color: var(--lp-muted); }}
  {_captcha_css()}
  {EDITORIAL_CSS}
</style>
{UI_HEAD}
</head>
<body>
  {render_lang_switcher(lang, fixed=True)}
  <form class="box" method="post" action="/lp-auth/login">
    {LANDSCAPE}
    <h1>{safe_title}</h1>
    <p class="sub">{html.escape(tr(lang, "login_sub"))}</p>
    {err_html}{info_html}
    <input type="hidden" name="next" value="{safe_next}">
    <label for="user">{html.escape(tr(lang, "login_user_lbl"))}</label>
    <input id="user" name="username" type="text" placeholder="{html.escape(tr(lang, "login_user_ph"))}" required autofocus>
    <label for="pw">{html.escape(tr(lang, "login_pw_lbl"))}</label>
    <input id="pw" name="password" type="password" placeholder="{html.escape(tr(lang, "login_pw_ph"))}" required>
    {_captcha_html(captcha, lang)}
    <button class="submit-btn" type="submit">{html.escape(tr(lang, "login_btn"))}</button>
    <div class="foot">{html.escape(tr(lang, "login_foot_pre"))} <a href="/lp-auth/register">{html.escape(tr(lang, "login_foot_link"))}</a></div>
  </form>
  {_captcha_js(lang)}
  {LANG_SWITCHER_JS}
{UI_BODY}
</body>
</html>"""


def _pw_strength_css() -> str:
    return """
  .pw-meter { margin-top: 8px; padding: 9px 11px; border-radius: 9px; background: var(--lp-card); border: 1px solid var(--lp-line); }
  .pw-bars { display: flex; gap: 5px; margin-bottom: 6px; }
  .pw-bar { flex: 1; height: 5px; border-radius: 99px; background: var(--lp-line); transition: background .2s; }
  .pw-row { display: flex; justify-content: space-between; align-items: center; font-size: 12px; margin-bottom: 6px; color: var(--lp-muted); }
  .pw-lvl { font-weight: 600; }
  .pw-rules { display: flex; flex-wrap: wrap; gap: 6px 10px; font-size: 11px; color: var(--lp-muted); }
  .pw-rule { display: inline-flex; align-items: center; gap: 3px; }
  .pw-rule.ok { color: #28644b; }
  .pw-rule.bad { color: #992f29; }
  .pw-match { margin-top: 5px; font-size: 12px; min-height: 16px; }
  .pw-match.ok { color: #28644b; }
  .pw-match.bad { color: #992f29; }
"""


def _pw_strength_html(lang: str) -> str:
    return (
        '<div class="pw-meter" id="pwMeter">'
        '<div class="pw-bars">'
        '<div class="pw-bar" id="pwb1"></div>'
        '<div class="pw-bar" id="pwb2"></div>'
        '<div class="pw-bar" id="pwb3"></div>'
        '<div class="pw-bar" id="pwb4"></div>'
        '</div>'
        f'<div class="pw-row"><span>{html.escape(tr(lang, "pw_str_label"))}<span id="pwLvl" class="pw-lvl">{html.escape(tr(lang, "pw_str_empty"))}</span></span></div>'
        '<div class="pw-rules">'
        f'<span class="pw-rule" id="pwrLen">○ {html.escape(tr(lang, "pw_rule_len"))}</span>'
        f'<span class="pw-rule" id="pwrUp">○ {html.escape(tr(lang, "pw_rule_upper"))}</span>'
        f'<span class="pw-rule" id="pwrLo">○ {html.escape(tr(lang, "pw_rule_lower"))}</span>'
        '</div>'
        '</div>'
    )


def _pw_strength_js(lang: str) -> str:
    cfg = json.dumps(
        {
            "empty": tr(lang, "pw_str_empty"),
            "weak": tr(lang, "pw_str_weak"),
            "medium": tr(lang, "pw_str_medium"),
            "strong": tr(lang, "pw_str_strong"),
            "vstrong": tr(lang, "pw_str_very_strong"),
            "rLen": tr(lang, "pw_rule_len"),
            "rUp": tr(lang, "pw_rule_upper"),
            "rLo": tr(lang, "pw_rule_lower"),
            "match": tr(lang, "pw_rule_match"),
            "mismatch": tr(lang, "pw_rule_mismatch"),
            "errPolicy": tr(lang, "err_pw_short"),
            "errMismatch": tr(lang, "err_pw_mismatch"),
        },
        ensure_ascii=False,
    )
    return (
        "<script>(function(){"
        f"const S={cfg};"
        "const pw=document.getElementById('pw');"
        "const pw2=document.getElementById('pw2');"
        "const bars=[document.getElementById('pwb1'),document.getElementById('pwb2'),document.getElementById('pwb3'),document.getElementById('pwb4')];"
        "const lvl=document.getElementById('pwLvl');"
        "const rLen=document.getElementById('pwrLen');"
        "const rUp=document.getElementById('pwrUp');"
        "const rLo=document.getElementById('pwrLo');"
        "const mEl=document.getElementById('pwMatch');"
        "const form=pw?pw.closest('form'):null;"
        "function evalPw(v){"
        "  const hasLen=v.length>=8, hasUp=/[A-Z]/.test(v), hasLo=/[a-z]/.test(v);"
        "  const hasDig=/[0-9]/.test(v), hasSym=/[^A-Za-z0-9]/.test(v);"
        "  const ok=hasLen&&hasUp&&hasLo;"
        "  let score=0, label=S.empty, color='var(--lp-muted)';"
        "  if(v.length>0){"
        "    if(!ok){ score=1; label=S.weak; color='#b54533'; }"
        "    else if(v.length>=12 && hasDig && hasSym){ score=4; label=S.vstrong; color='#146444'; }"
        "    else if(v.length>=12 || (hasDig && hasSym) || (v.length>=10 && (hasDig||hasSym))){ score=3; label=S.strong; color='#28644b'; }"
        "    else { score=2; label=S.medium; color='#965412'; }"
        "  }"
        "  return {hasLen,hasUp,hasLo,ok,score,label,color};"
        "}"
        "function setRule(el,ok,txt,typed){"
        "  el.textContent=(ok?'✓ ':'○ ')+txt;"
        "  el.className='pw-rule'+(ok?' ok':(typed?' bad':''));"
        "}"
        "function update(){"
        "  const v=pw.value||'';"
        "  const st=evalPw(v);"
        "  const typed=v.length>0;"
        "  bars.forEach(function(b,i){ b.style.background=(i<st.score)?st.color:'var(--lp-line)'; });"
        "  lvl.textContent=st.label; lvl.style.color=st.color;"
        "  setRule(rLen,st.hasLen,S.rLen,typed);"
        "  setRule(rUp,st.hasUp,S.rUp,typed);"
        "  setRule(rLo,st.hasLo,S.rLo,typed);"
        "  if(pw2 && mEl){"
        "    const v2=pw2.value||'';"
        "    if(!v2){ mEl.textContent=''; mEl.className='pw-match'; }"
        "    else if(v===v2){ mEl.textContent='✓ '+S.match; mEl.className='pw-match ok'; }"
        "    else { mEl.textContent='✕ '+S.mismatch; mEl.className='pw-match bad'; }"
        "  }"
        "}"
        "if(pw){ pw.addEventListener('input',update); }"
        "if(pw2){ pw2.addEventListener('input',update); }"
        "if(form){ form.addEventListener('submit',function(ev){"
        "  const st=evalPw(pw.value||'');"
        "  if(!st.ok){ ev.preventDefault(); update(); pw.focus(); alert(S.errPolicy); return; }"
        "  if(pw2 && pw.value!==pw2.value){ ev.preventDefault(); update(); pw2.focus(); alert(S.errMismatch); }"
        "}); }"
        "update();"
        "})();</script>"
    )


def render_register(
    title: str,
    error: str = "",
    prefill_code: str = "",
    lang: str = "zh-CN",
    captcha: dict[str, str] | None = None,
) -> str:
    safe_title = html.escape(_effective_title(title, lang))
    safe_code = html.escape(prefill_code)
    err_html = f'<div class="err">{html.escape(error)}</div>' if error else ""
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title} · {html.escape(tr(lang, "reg_title"))}</title>
<style>
  {BASE_CSS}
  body {{ display: flex; align-items: center; justify-content: center; padding: 16px; }}
  .box {{
    width: 100%; max-width: 420px; background: var(--lp-card); border: 1px solid var(--lp-line);
    border-radius: 16px; padding: 28px 26px; box-shadow: 0 12px 42px rgba(65,49,26,.06);
  }}
  h1 {{ margin: 0 0 6px; font-size: 21px; }}
  p.sub {{ margin: 0 0 18px; color: var(--lp-muted); font-size: 13px; line-height: 1.5; }}
  label {{ display: block; font-size: 13px; color: var(--lp-ink); margin: 11px 0 5px; }}
  input {{
    width: 100%; padding: 10px 13px; border-radius: 10px; border: 1px solid var(--lp-line);
    background: var(--lp-card); color: var(--lp-ink); font-size: 14px; outline: none;
  }}
  input:focus {{ border-color: var(--lp-clay); }}
  button.submit-btn {{
    margin-top: 20px; width: 100%; padding: 11px; border: 0; border-radius: 10px;
    background: var(--lp-rust); color: #fff; font-size: 15px; font-weight: 600; cursor: pointer;
  }}
  button.submit-btn:hover {{ background: #923f28; }}
  .err {{ margin-bottom: 14px; padding: 10px 12px; border-radius: 8px; background: rgba(192,72,53,.15); border: 1px solid rgba(192,72,53,.4); color: #992f29; font-size: 13px; }}
  .foot {{ margin-top: 16px; text-align: center; font-size: 13px; color: var(--lp-muted); }}
  {_pw_strength_css()}
  {_captcha_css()}
  {EDITORIAL_CSS}
</style>
{UI_HEAD}
</head>
<body>
  {render_lang_switcher(lang, fixed=True)}
  <form class="box" method="post" action="/lp-auth/register">
    {LANDSCAPE}
    <h1>{html.escape(tr(lang, "reg_heading"))}</h1>
    <p class="sub">{tr(lang, "reg_sub")}</p>
    {err_html}
    <label for="code">{html.escape(tr(lang, "reg_code_lbl"))}</label>
    <input id="code" name="invite_code" type="text" value="{safe_code}" placeholder="{html.escape(tr(lang, "reg_code_ph"))}" required autofocus>
    <label for="user">{html.escape(tr(lang, "reg_user_lbl"))}</label>
    <input id="user" name="username" type="text" placeholder="{html.escape(tr(lang, "reg_user_ph"))}" required>
    <label for="pw">{html.escape(tr(lang, "reg_pw_lbl"))}</label>
    <input id="pw" name="password" type="password" placeholder="{html.escape(tr(lang, "reg_pw_ph"))}" required>
    {_pw_strength_html(lang)}
    <label for="pw2">{html.escape(tr(lang, "reg_pw2_lbl"))}</label>
    <input id="pw2" name="password2" type="password" placeholder="{html.escape(tr(lang, "reg_pw2_ph"))}" required>
    <div id="pwMatch" class="pw-match"></div>
    {_captcha_html(captcha, lang)}
    <button class="submit-btn" type="submit">{html.escape(tr(lang, "reg_btn"))}</button>
    <div class="foot">{html.escape(tr(lang, "reg_foot_pre"))} <a href="/lp-auth/login">{html.escape(tr(lang, "reg_foot_link"))}</a></div>
  </form>
  {_pw_strength_js(lang)}
  {_captcha_js(lang)}
  {LANG_SWITCHER_JS}
{UI_BODY}
</body>
</html>"""


def render_setup(title: str, error: str = "", lang: str = "zh-CN") -> str:
    safe_title = html.escape(_effective_title(title, lang))
    err_html = f'<div class="err">{html.escape(error)}</div>' if error else ""
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title} · {html.escape(tr(lang, "setup_title"))}</title>
<style>
  {BASE_CSS}
  body {{ display: flex; align-items: center; justify-content: center; padding: 16px; }}
  .box {{
    width: 100%; max-width: 440px; background: var(--lp-card); border: 1px solid var(--lp-line);
    border-radius: 16px; padding: 28px 26px; box-shadow: 0 12px 42px rgba(65,49,26,.06);
  }}
  .badge {{
    display: inline-block; font-size: 12px; font-weight: 600; color: #923f28;
    background: var(--lp-oat); border: 1px solid var(--lp-line);
    padding: 3px 10px; border-radius: 999px; margin-bottom: 10px;
  }}
  h1 {{ margin: 0 0 8px; font-size: 21px; }}
  p.sub {{ margin: 0 0 16px; color: var(--lp-muted); font-size: 13px; line-height: 1.6; }}
  .tip {{
    margin: 0 0 16px; padding: 10px 12px; border-radius: 8px;
    background: rgba(61,130,93,.1); border: 1px solid rgba(61,130,93,.3);
    color: #28644b; font-size: 12px; line-height: 1.55;
  }}
  label {{ display: block; font-size: 13px; color: var(--lp-ink); margin: 11px 0 5px; }}
  input {{
    width: 100%; padding: 10px 13px; border-radius: 10px; border: 1px solid var(--lp-line);
    background: var(--lp-card); color: var(--lp-ink); font-size: 14px; outline: none;
  }}
  input:focus {{ border-color: var(--lp-clay); }}
  button.submit-btn {{
    margin-top: 20px; width: 100%; padding: 11px; border: 0; border-radius: 10px;
    background: var(--lp-rust); color: #fff; font-size: 15px; font-weight: 600; cursor: pointer;
  }}
  button.submit-btn:hover {{ background: #923f28; }}
  .err {{ margin-bottom: 14px; padding: 10px 12px; border-radius: 8px; background: rgba(192,72,53,.15); border: 1px solid rgba(192,72,53,.4); color: #992f29; font-size: 13px; }}
  {_pw_strength_css()}
  {EDITORIAL_CSS}
</style>
{UI_HEAD}
</head>
<body>
  {render_lang_switcher(lang, fixed=True)}
  <form class="box" method="post" action="/setup">
    {LANDSCAPE}
    <div class="badge">{html.escape(tr(lang, "setup_badge"))}</div>
    <h1>{html.escape(tr(lang, "setup_heading"))}</h1>
    <p class="sub">{html.escape(tr(lang, "setup_sub"))}</p>
    <div class="tip">{tr(lang, "setup_tip")}</div>
    {err_html}
    <label for="user">{html.escape(tr(lang, "setup_user_lbl"))}</label>
    <input id="user" name="username" type="text" placeholder="{html.escape(tr(lang, "setup_user_ph"))}" required autofocus>
    <label for="pw">{html.escape(tr(lang, "setup_pw_lbl"))}</label>
    <input id="pw" name="password" type="password" placeholder="{html.escape(tr(lang, "setup_pw_ph"))}" required>
    {_pw_strength_html(lang)}
    <label for="pw2">{html.escape(tr(lang, "setup_pw2_lbl"))}</label>
    <input id="pw2" name="password2" type="password" placeholder="{html.escape(tr(lang, "setup_pw2_ph"))}" required>
    <div id="pwMatch" class="pw-match"></div>
    <button class="submit-btn" type="submit">{html.escape(tr(lang, "setup_btn"))}</button>
  </form>
  {_pw_strength_js(lang)}
  {LANG_SWITCHER_JS}
{UI_BODY}
</body>
</html>"""


def render_token_once(title: str, username: str, plain_token: str, is_admin: bool = False, lang: str = "zh-CN") -> str:
    safe_title = html.escape(_effective_title(title, lang))
    safe_user = html.escape(username)
    safe_tok = html.escape(plain_token)
    heading = tr(lang, "tok_heading_admin" if is_admin else "tok_heading_user", user=safe_user)
    admin_link = (
        f'<a class="go admin" href="/admin">{html.escape(tr(lang, "tok_go_admin"))}</a>' if is_admin else ""
    )
    js_cfg = json.dumps(
        {
            "tok": plain_token,
            "copied": tr(lang, "tok_copied"),
            "fallback": tr(lang, "copy_fallback"),
        },
        ensure_ascii=False,
    )
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title} · {html.escape(tr(lang, "tok_title"))}</title>
<style>
  {BASE_CSS}
  body {{ display: flex; align-items: center; justify-content: center; padding: 16px; }}
  .box {{
    width: 100%; max-width: 520px; background: var(--lp-card); border: 1px solid #28644b;
    border-radius: 16px; padding: 28px 26px; box-shadow: 0 12px 42px rgba(65,49,26,.06);
  }}
  h1 {{ margin: 0 0 8px; font-size: 21px; color: #28644b; }}
  p {{ margin: 0 0 14px; color: var(--lp-ink); font-size: 13px; line-height: 1.6; }}
  .tok {{
    background: var(--lp-oat); border: 1px solid var(--lp-line); border-radius: 10px; padding: 14px;
    font-family: Consolas, monospace; font-size: 15px; color: #fff; word-break: break-all; margin-bottom: 16px;
  }}
  .btns {{ display: flex; gap: 10px; flex-wrap: wrap; }}
  button.act-btn, a.go {{
    flex: 1; min-width: 140px; text-align: center; padding: 11px; border: 0; border-radius: 10px;
    font-size: 14px; font-weight: 600; cursor: pointer; text-decoration: none;
  }}
  button.act-btn {{ background: #28644b; color: #fff; }}
  a.go {{ background: var(--lp-rust); color: #fff; }}
  a.go.admin {{ background: var(--lp-rust); color: #fff; }}
  {EDITORIAL_CSS}
</style>
{UI_HEAD}
</head>
<body>
  {render_lang_switcher(lang, fixed=True)}
  <div class="box">
    {LANDSCAPE}
    <h1>{heading}</h1>
    <p>{tr(lang, "tok_desc")}</p>
    <div id="tok" class="tok">{safe_tok}</div>
    <div class="btns">
      <button type="button" class="act-btn" onclick="copyIt()">{html.escape(tr(lang, "tok_copy_btn"))}</button>
      {admin_link}
      <a class="go" href="/">{html.escape(tr(lang, "tok_go_portal"))}</a>
    </div>
  </div>
<script>
const LP_TOK = {js_cfg};
async function copyIt() {{
  try {{ await navigator.clipboard.writeText(LP_TOK.tok); alert(LP_TOK.copied); }}
  catch(e) {{ prompt(LP_TOK.fallback, LP_TOK.tok); }}
}}
</script>
{LANG_SWITCHER_JS}
{UI_BODY}
</body>
</html>"""


def render_portal(
    title: str,
    user: dict[str, Any],
    nodes: list[dict[str, Any]],
    lang: str = "zh-CN",
    self_node_id: str = "",
) -> str:
    safe_title = html.escape(_effective_title(title, lang))
    uname = html.escape(user["username"])
    is_admin = user.get("role") == "admin"
    tok_preview = html.escape(user.get("token_preview") or "••••••••••••")
    online_cnt = sum(1 for n in nodes if n.get("online"))

    admin_btn = (
        f'<a class="btn-admin" href="/admin">{html.escape(tr(lang, "portal_admin_btn"))}</a>' if is_admin else ""
    )

    cards_html = []
    for n in nodes:
        nid = html.escape(n["node_id"])
        name = html.escape(n.get("display_name") or nid)
        online = bool(n.get("online"))
        seen = html.escape(n.get("updated_at", ""))
        badge_cls = "on" if online else "off"
        badge_txt = html.escape(tr(lang, "portal_online" if online else "portal_offline"))
        card_cls = "card" if online else "card offline"
        href = f"/n/{nid}/"
        lan_url = html.escape(n.get("lan_url") or "")
        lan_ip = html.escape(n.get("lan_ip") or "")
        same_lan = "1" if n.get("same_lan_hint") else "0"
        bridge_port = int(n.get("bridge_port") or 0)
        is_self = bool(self_node_id and self_node_id == n["node_id"])
        cver = str(n.get("client_version") or "").strip()
        orev = int(n.get("overlay_rev") or 0)
        if online:
            if cver:
                ver_txt = f"v{html.escape(cver)}" + (f" · r{orev}" if orev > 0 else "")
                ver_badge = f'<span class="ver-pill">{ver_txt}</span>'
            else:
                ver_badge = f'<span class="ver-pill legacy">{html.escape(tr(lang, "portal_ver_legacy"))}</span>'
        else:
            ver_badge = ""
        self_badge = (
            f'<span class="self-pill">{html.escape(tr(lang, "portal_self_badge"))}</span>'
            if is_self
            else ""
        )
        if is_self:
            card_cls = f"{card_cls} self-host"
            enter_btn = (
                f'<span class="btn-enter disabled self-blocked" title="{html.escape(tr(lang, "portal_self_title"))}">'
                f'{html.escape(tr(lang, "portal_self_blocked"))}</span>'
            )
        elif online:
            enter_btn = (
                f'<a class="btn-enter" href="{href}">{html.escape(tr(lang, "portal_enter"))}</a>'
                f'<a class="btn-lan" href="{lan_url}" data-lan-url="{lan_url}" data-lan-ip="{lan_ip}" data-same-lan="{same_lan}" target="_blank" rel="noopener">{html.escape(tr(lang, "portal_enter_lan"))}</a>'
                f'<a class="btn-relay" href="{href}?lp_relay=1">{html.escape(tr(lang, "portal_enter_relay"))}</a>'
            )
        else:
            enter_btn = f'<a class="btn-enter disabled" aria-disabled="true">{html.escape(tr(lang, "portal_dev_offline"))}</a>'
        cards_html.append(f"""
        <div class="{card_cls}" data-node-id="{nid}" data-bridge-port="{bridge_port}">
          <div class="card-top">
            <div class="card-badges" style="display:flex;align-items:center;gap:4px;flex-wrap:wrap">
              <span class="dot {badge_cls}">● {badge_txt}</span>
              {ver_badge}
              {self_badge}
            </div>
            <div style="display:flex;align-items:center;gap:4px;flex-shrink:0">
              <button class="btn-rename" type="button" onclick="toggleRename('{nid}')">{html.escape(tr(lang, "portal_rename"))}</button>
              <button class="btn-del" type="button" title="{html.escape(tr(lang, "portal_remove_title"))}" data-id="{nid}" data-name="{name}" onclick="runOnce(this,()=>delNode(this))">{html.escape(tr(lang, "portal_remove"))}</button>
            </div>
          </div>
          <div class="name"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="2" y="3" width="20" height="14" rx="3"/><path d="M12 17v4m-5 0h10"/></svg><span id="lp-node-name-{nid}">{name}</span></div>
          <div class="rename-box" id="lp-rename-box-{nid}">
            <input type="text" id="lp-rename-inp-{nid}" value="{name}" maxlength="48">
            <div class="rename-btns">
              <button type="button" class="btn-sm btn-save-name" onclick="saveRename(this,'{nid}')">{html.escape(tr(lang, "portal_rename_save"))}</button>
              <button type="button" class="btn-sm" onclick="toggleRename('{nid}', false)">{html.escape(tr(lang, "portal_rename_cancel"))}</button>
            </div>
          </div>
          <div class="meta id-chip">ID: {nid}</div>
          <div class="meta">{html.escape(tr(lang, "portal_last_seen", seen=seen))}</div>
          <div class="card-actions">{enter_btn}</div>
        </div>""")

    if not cards_html:
        grid_body = f"""
        <div class="empty">
          {LANDSCAPE}
          <div class="empty-title">{html.escape(tr(lang, "portal_empty_title"))}</div>
          <div class="empty-sub">{tr(lang, "portal_empty_sub")}</div>
        </div>"""
    else:
        grid_body = f'<div class="grid">{"".join(cards_html)}</div>'

    js_i18n = json.dumps(
        {
            "copied": tr(lang, "js_copied"),
            "fallback": tr(lang, "copy_fallback"),
            "resetConfirm": tr(lang, "js_reset_confirm"),
            "resetFail": tr(lang, "js_reset_fail"),
            "resetOnceHdr": tr(lang, "js_reset_once_hdr"),
            "copyNewTok": tr(lang, "js_copy_new_tok"),
            "delNodeConfirm": tr(lang, "js_del_node_confirm"),
            "delFail": tr(lang, "js_del_fail"),
            "selfBadge": tr(lang, "portal_self_badge"),
            "selfBlocked": tr(lang, "portal_self_blocked"),
            "selfTitle": tr(lang, "portal_self_title"),
        },
        ensure_ascii=False,
    )

    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title}</title>
<style>
  {BASE_CSS}
  body {{ padding: 24px 16px 48px; }}
  .wrap {{ max-width: 960px; margin: 0 auto; }}
  header {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px; margin-bottom: 18px; padding-bottom: 14px; border-bottom: 1px solid var(--lp-line);
  }}
  h1 {{ margin: 0; font-size: 23px; }}
  .stats {{ color: var(--lp-muted); font-size: 13px; margin-top: 4px; }}
  .hdr-actions {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
  .btn-ghost {{
    background: var(--lp-card); color: var(--lp-ink); border: 1px solid var(--lp-line);
    padding: 7px 12px; border-radius: 9px; cursor: pointer; font-size: 13px; text-decoration: none;
  }}
  .btn-ghost:hover {{ border-color: var(--lp-clay); color: var(--lp-rust); }}
  .btn-admin {{
    background: #f9ece4; color: #923f28; border: 1px solid var(--lp-clay);
    padding: 7px 12px; border-radius: 9px; font-size: 13px; text-decoration: none; font-weight: 600;
  }}
  .token-bar {{
    background: var(--lp-oat); border: 1px solid var(--lp-line); border-radius: 12px;
    padding: 12px 16px; margin-bottom: 14px; display: flex; flex-wrap: wrap;
    align-items: center; justify-content: space-between; gap: 10px;
  }}
  .token-left {{ font-size: 13px; color: var(--lp-muted); }}
  .token-val {{ font-family: Consolas, monospace; color: var(--lp-ink); background: var(--lp-oat); padding: 4px 10px; border-radius: 7px; margin-left: 6px; }}
  .new-secret {{
    display: none; background: rgba(61,130,93,.12); border: 1px solid rgba(61,130,93,.45);
    border-radius: 12px; padding: 12px 16px; margin-bottom: 18px; font-size: 13px; color: #28644b;
  }}
  .btn-sm {{
    background: var(--lp-card); color: var(--lp-ink); border: 1px solid var(--lp-line);
    padding: 6px 11px; border-radius: 7px; cursor: pointer; font-size: 12px;
  }}
  .btn-sm.danger {{ background: #f9ece4; border-color: #e9c7bc; color: #992f29; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 16px; }}
  .card {{
    background: var(--lp-card); border: 1px solid var(--lp-line); border-radius: 14px; padding: 18px;
    display: flex; flex-direction: column; gap: 8px; transition: border-color .15s, transform .15s;
  }}
  .card:hover {{ border-color: var(--lp-clay); transform: translateY(-2px); }}
  .card.offline {{ opacity: .68; border-color: var(--lp-line); }}
  .card-top {{ display: flex; align-items: center; justify-content: space-between; }}
  .dot {{ font-size: 12px; font-weight: 600; padding: 3px 9px; border-radius: 999px; }}
  .dot.on {{ background: rgba(61,130,93,.16); color: #28644b; }}
  .dot.off {{ background: rgba(148,163,184,.14); color: var(--lp-muted); }}
  .ver-pill {{
    font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 999px;
    background: rgba(183,92,57,.14); border: 1px solid rgba(183,92,57,.32);
    color: #923f28; font-family: ui-monospace, Consolas, monospace;
  }}
  .ver-pill.legacy {{
    background: rgba(245,158,11,.14); border-color: rgba(245,158,11,.32); color: #875612;
  }}
  .self-pill {{
    font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 999px;
    background: rgba(192,72,53,.16); border: 1px solid rgba(192,72,53,.42); color: #992f29;
  }}
  .card.self-host {{ border-color: rgba(192,72,53,.45); }}
  .btn-enter.self-blocked {{ cursor: not-allowed; background: #f9ece4; border: 1px solid #e9c7bc; color: #992f29; }}
  .card.self-host .btn-lan {{ display: none !important; }}
  .btn-rename {{
    background: var(--lp-oat); border: 1px solid var(--lp-line); color: var(--lp-ink);
    border-radius: 7px; cursor: pointer; font-size: 11px; padding: 2px 7px; font-weight: 600;
  }}
  .btn-rename:hover {{ border-color: var(--lp-clay); color: var(--lp-rust); }}
  .rename-box {{ display: none; flex-direction: column; gap: 6px; padding: 8px; background: var(--lp-oat); border-radius: 9px; border: 1px solid var(--lp-line); }}
  .rename-box.open {{ display: flex; }}
  .rename-box input {{ width: 100%; box-sizing: border-box; padding: 5px 8px; border-radius: 7px; border: 1px solid var(--lp-line); background: var(--lp-card); color: var(--lp-ink); font-size: 12px; }}
  .rename-btns {{ display: flex; gap: 6px; }}
  .btn-save-name {{ background: #d97757 !important; color: #fffefa !important; border-color: #d97757 !important; }}
  .id-chip {{ font-family: ui-monospace, Consolas, monospace; background: var(--lp-oat); padding: 2px 7px; border-radius: 6px; display: inline-block; align-self: flex-start; }}
  .btn-del {{ background: transparent; border: 0; color: var(--lp-muted); cursor: pointer; font-size: 12px; padding: 2px 6px; }}
  .btn-del:hover {{ color: #992f29; }}
  .name {{ font-size: 18px; font-weight: 700; margin-top: 2px; word-break: break-word; display: flex; align-items: center; gap: 6px; }}
  .name svg {{ width: 16px; height: 16px; flex-shrink: 0; }}
  .meta {{ font-size: 12px; color: var(--lp-muted); }}
  .card-actions {{ margin-top: 8px; display: flex; flex-direction: row; flex-wrap: wrap; align-items: stretch; gap: 7px; }}
  .btn-enter, .btn-lan {{
    flex: 1 1 auto; display: inline-flex; align-items: center; justify-content: center;
    text-align: center; padding: 8px 10px; border-radius: 9px;
    background: #d97757; color: #fffefa; text-decoration: none; font-weight: 700; font-size: 13px; border: 0;
  }}
  .btn-enter:hover, .btn-lan:hover {{ background: #c86747; color: #fffefa; }}
  .btn-lan {{ display: none; }}
  .btn-lan.show {{ display: inline-flex; }}
  .btn-relay {{
    flex: 1 1 auto; display: inline-flex; align-items: center; justify-content: center;
    text-align: center; padding: 8px 10px; border-radius: 9px;
    background: #8f6450; color: #fffefa; text-decoration: none; font-weight: 600; font-size: 12.5px; border: 0;
  }}
  .btn-relay:hover {{ background: #7a5442; color: #fffefa; }}
  .btn-enter.disabled {{ background: #8e8981; color: #fffefa; pointer-events: none; }}
  .btn-enter.self-blocked {{ cursor: not-allowed; background: #fcecea; border: 1px solid #e8b9b3; color: #9f3d31; }}
  .card.self-host .btn-lan, .card.self-host .btn-relay {{ display: none !important; }}
  .settings-card {{
    background: var(--lp-card); border: 1px solid var(--lp-line); border-radius: 14px;
    padding: 16px; display: flex; flex-direction: column; gap: 12px;
  }}
  .settings-row {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  .empty {{
    text-align: center; padding: 52px 20px; background: var(--lp-card);
    border: 1px dashed var(--lp-line); border-radius: 16px;
  }}
  .empty-title {{ font-size: 18px; font-weight: 600; margin-bottom: 10px; }}
  .empty-sub {{ font-size: 13px; color: var(--lp-muted); line-height: 1.7; }}
  {EDITORIAL_CSS}
</style>
{UI_HEAD}
</head>
<body>
  <div class="wrap">
    <div id="lp-page-overview" class="lp-tab-page lp-tab-active">
      <div class="token-bar">
        <div class="token-left">
          {html.escape(tr(lang, "portal_tok_lbl"))}
          <span class="token-val">{tok_preview}</span>
        </div>
        <div>
          <button type="button" class="btn-sm danger" onclick="runOnce(this,()=>resetTok())">{html.escape(tr(lang, "portal_tok_reset_btn"))}</button>
        </div>
      </div>

      <div id="newTokBox" class="new-secret"></div>

      <header>
        <div>
          <h1>{safe_title}</h1>
          <div class="stats">{tr(lang, "portal_stats", user=uname, total=len(nodes), online=online_cnt)}</div>
        </div>
        <div class="hdr-actions">
          {admin_btn}
          <a class="btn-ghost" href="/">{html.escape(tr(lang, "portal_refresh"))}</a>
          <button type="button" class="btn-enter lp-mobile-only" style="flex:0 0 auto;padding:7px 14px;font-size:13px" onclick="window.__LP_SET_PORTAL_TAB__&&window.__LP_SET_PORTAL_TAB__('devices')">{html.escape(tr(lang, "portal_tab_devices"))} ({len(nodes)})</button>
          <details><summary title="{html.escape(tr(lang, 'portal_logout'))}">⋯</summary>
          <form method="post" action="/lp-auth/logout" style="margin:0">
            <button class="btn-ghost" type="submit">{html.escape(tr(lang, "portal_logout"))}</button>
          </form></details>
          {render_lang_switcher(lang, fixed=False)}
        </div>
      </header>
    </div>

    <div id="lp-page-devices" class="lp-tab-page">
      {grid_body}
    </div>

    <div id="lp-page-settings" class="lp-tab-page">
      <div class="settings-card">
        <div>
          <h2 style="margin:0 0 4px;font-size:18px">{html.escape(tr(lang, "portal_settings_title"))}</h2>
          <div class="meta">{html.escape(tr(lang, "portal_settings_sub"))}</div>
        </div>
        <div class="settings-row" id="lp-settings-theme-slot"></div>
        <div class="settings-row">
          {admin_btn}
          <a class="btn-ghost" href="/">{html.escape(tr(lang, "portal_refresh"))}</a>
          <form method="post" action="/lp-auth/logout" style="margin:0">
            <button class="btn-ghost" type="submit">{html.escape(tr(lang, "portal_logout"))}</button>
          </form>
        </div>
      </div>
    </div>
  </div>
<script>
const L = {js_i18n};
window.__LP_TAB_LABELS__ = [{json.dumps(tr(lang, "portal_tab_overview"), ensure_ascii=False)}, {json.dumps(tr(lang, "portal_tab_devices"), ensure_ascii=False)}, {json.dumps(tr(lang, "portal_tab_settings"), ensure_ascii=False)}];
function toggleRename(nid, forceOpen) {{
  const box = document.getElementById('lp-rename-box-' + nid);
  if (!box) return;
  const next = typeof forceOpen === 'boolean' ? forceOpen : !box.classList.contains('open');
  box.classList.toggle('open', next);
  if (next) {{
    const inp = document.getElementById('lp-rename-inp-' + nid);
    if (inp) {{ inp.focus(); inp.select?.(); }}
  }}
}}
async function saveRename(btn, nid) {{
  const inp = document.getElementById('lp-rename-inp-' + nid);
  const name = (inp?.value || '').trim();
  if (!name) return;
  btn.disabled = true;
  try {{
    const r = await fetch('/lp-api/nodes/' + encodeURIComponent(nid) + '/rename', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ display_name: name }})
    }});
    if (r.ok) {{
      const d = await r.json();
      const lbl = document.getElementById('lp-node-name-' + nid);
      if (lbl && d.display_name) lbl.textContent = d.display_name;
      toggleRename(nid, false);
    }} else {{
      alert('Rename failed: HTTP ' + r.status);
    }}
  }} finally {{
    btn.disabled = false;
  }}
}}
async function copyText(t) {{
  try {{ await navigator.clipboard.writeText(t); alert(L.copied); }}
  catch(e) {{ prompt(L.fallback, t); }}
}}
async function resetTok() {{
  if (!await ask(L.resetConfirm)) return;
  const r = await fetch('/lp-api/me/reset-token', {{ method: 'POST' }});
  if (!r.ok) {{ alert(L.resetFail + r.status); return; }}
  const d = await r.json();
  const box = document.getElementById('newTokBox');
  box.textContent = '';
  box.style.display = 'block';
  const title = document.createElement('strong');
  title.textContent = L.resetOnceHdr;
  const br = document.createElement('br');
  const codeEl = document.createElement('code');
  codeEl.style.cssText = 'font-size:14px;display:inline-block;margin:8px 8px 0 0';
  codeEl.textContent = d.join_token;
  const btn = document.createElement('button');
  btn.className = 'btn-sm';
  btn.type = 'button';
  btn.textContent = L.copyNewTok;
  btn.addEventListener('click', () => copyText(d.join_token));
  box.append(title, br, codeEl, btn);
}}
async function delNode(btn) {{
  const id = btn.dataset.id;
  const name = btn.dataset.name;
  const msg = L.delNodeConfirm.replace('{{name}}', name).replace('{{id}}', id);
  if (!await ask(msg)) return;
  const r = await fetch('/lp-api/nodes/' + encodeURIComponent(id) + '/delete', {{ method: 'POST' }});
  if (r.ok) location.reload();
  else alert(L.delFail + r.status);
}}

// Dual-layer LAN verification:
// 1. Server MUST confirm same router public IP (or same LAN subnet when Hub is self-hosted on LAN) — prevents false matches between two different 192.168.x.x LANs!
// 2. If browser exposes local private IPv4, /24 subnet MUST ALSO match (AND, not OR).
// 3. Perform a real reachability ping probe to lanUrl before showing "· LAN" (rejects unreachable/AP-isolated hosts).
(function initLanAutoSwitch() {{
  const btns = Array.from(document.querySelectorAll('a.btn-lan[data-lan-url]')).filter(b => b.dataset.lanUrl);
  if (!btns.length) return;
  function same24(ipA, ipB) {{
    if (!ipA || !ipB) return false;
    const a = ipA.split('.'), b = ipB.split('.');
    return a.length === 4 && b.length === 4 && a[0] === b[0] && a[1] === b[1] && a[2] === b[2];
  }}
  async function pingLanUrl(url) {{
    const t0 = performance.now();
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const tid = ctrl ? setTimeout(() => ctrl.abort(), 900) : null;
    try {{
      await fetch(url, {{ mode: 'no-cors', cache: 'no-store', signal: ctrl ? ctrl.signal : undefined }});
      if (tid) clearTimeout(tid);
      return 'ok';
    }} catch (_err) {{
      if (tid) clearTimeout(tid);
      const dt = performance.now() - t0;
      // On HTTPS pages, browsers may synchronously block http:// mixed-content probes (<40ms) without sending packets
      if (location.protocol === 'https:' && dt < 40) return 'mixed_blocked';
      return 'unreachable';
    }}
  }}
  async function applyLan(viewerLanIps) {{
    for (const btn of btns) {{
      const card = btn.closest('.card');
      if (card && card.classList.contains('self-host')) continue;
      const lanIp = btn.dataset.lanIp || '';
      const lanUrl = btn.dataset.lanUrl || '';
      // Gate 1: Server must confirm same public IP / same router (NEVER match two different LANs that both use 192.168.1.x!)
      if (btn.dataset.sameLan !== '1' || !lanUrl) continue;
      // Gate 2: If browser exposed local IPv4(s), /24 subnet must ALSO match
      if (viewerLanIps.length > 0 && !viewerLanIps.some(vip => same24(vip, lanIp))) continue;
      // Gate 3: Active reachability ping check
      const pingRes = await pingLanUrl(lanUrl);
      if (pingRes === 'unreachable') continue;
      btn.href = lanUrl + (lanUrl.indexOf('?') === -1 ? '?' : '&') + 'lp_portal=' + encodeURIComponent(location.origin);
      btn.title = lanUrl;
      btn.classList.add('show');
    }}
  }}
  let done = false;
  const ips = [];
  const finish = () => {{ if (!done) {{ done = true; applyLan(ips); }} }};
  try {{
    const RTC = window.RTCPeerConnection || window.webkitRTCPeerConnection;
    if (RTC) {{
      const pc = new RTC({{ iceServers: [] }});
      pc.createDataChannel('lan');
      pc.onicecandidate = (ev) => {{
        if (!ev || !ev.candidate || !ev.candidate.candidate) {{ finish(); try {{ pc.close(); }} catch(_e) {{}} return; }}
        const m = ev.candidate.candidate.match(/\\b((?:192\\.168|10\\.\\d{{1,3}}|172\\.(?:1[6-9]|2\\d|3[01]))\\.\\d{{1,3}}\\.\\d{{1,3}})\\b/);
        if (m && !ips.includes(m[1])) ips.push(m[1]);
      }};
      pc.createOffer().then(o => pc.setLocalDescription(o)).catch(finish);
      setTimeout(() => {{ finish(); try {{ pc.close(); }} catch(_e) {{}} }}, 350);
    }} else {{
      finish();
    }}
  }} catch (_e) {{
    finish();
  }}
}})();

// Detect local LumiNoxeClient via loopback beacon -> cryptographically bind HttpOnly self-node cookie on Hub
// and disable self-streaming buttons (both Remote & LAN) on this host's own card.
(function initSelfHostGuard() {{
  const cards = Array.from(document.querySelectorAll('.card[data-node-id]'));
  if (!cards.length) return;
  const ports = new Set([47999]);
  for (const c of cards) {{
    const bp = parseInt(c.dataset.bridgePort || '0', 10);
    if (bp > 0 && bp <= 65535) ports.add(bp);
  }}
  async function probePort(p) {{
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const tid = ctrl ? setTimeout(() => ctrl.abort(), 600) : null;
    try {{
      const r = await fetch('http://127.0.0.1:' + p + '/lp-api/self-identity', {{
        mode: 'cors', cache: 'no-store', signal: ctrl ? ctrl.signal : undefined
      }});
      if (tid) clearTimeout(tid);
      if (!r.ok) return null;
      const d = await r.json();
      if (d && d.ok && d.is_same_host && d.node_id) return d;
    }} catch (_e) {{
      if (tid) clearTimeout(tid);
    }}
    return null;
  }}
  function lockCard(nodeId) {{
    for (const c of cards) {{
      if (c.dataset.nodeId !== nodeId) continue;
      c.classList.add('self-host');
      const badges = c.querySelector('.card-badges');
      if (badges && !badges.querySelector('.self-pill')) {{
        const sp = document.createElement('span');
        sp.className = 'self-pill';
        sp.textContent = L.selfBadge;
        badges.appendChild(sp);
      }}
      const act = c.querySelector('.card-actions');
      if (act) {{
        act.textContent = '';
        const span = document.createElement('span');
        span.className = 'btn-enter disabled self-blocked';
        span.title = L.selfTitle;
        span.textContent = L.selfBlocked;
        act.appendChild(span);
      }}
    }}
  }}
  Promise.all(Array.from(ports).map(probePort)).then((results) => {{
    const hit = results.find(Boolean);
    if (!hit) return;
    lockCard(hit.node_id);
    if (hit.self_proof && hit.bucket) {{
      fetch('/lp-api/self-guard/bind', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'application/json' }},
        body: JSON.stringify({{
          node_id: hit.node_id,
          self_proof: hit.self_proof,
          bucket: hit.bucket,
        }}),
      }}).catch(() => {{}});
    }}
  }});
}})();
</script>
{LANG_SWITCHER_JS}
{UI_BODY}
</body>
</html>"""


def render_admin(
    title: str,
    admin_user: str,
    users_stats: list[dict[str, Any]],
    invites: list[dict[str, Any]],
    lang: str = "zh-CN",
    total_active_invites: int | None = None,
) -> str:
    safe_title = html.escape(_effective_title(title, lang))
    user_rows = []
    for u in users_stats:
        uname = html.escape(u["username"])
        role = html.escape(tr(lang, "role_admin" if u.get("role") == "admin" else "role_user"))
        inv_prev = html.escape(u.get("invite_preview") or "")
        inv_note = html.escape(u.get("invite_note") or "")
        if inv_prev:
            inv_cell = f"<code>{inv_prev}</code>" + (f' <span class="muted">({inv_note})</span>' if inv_note else "")
        else:
            inv_cell = '<span class="muted">-</span>'
        disabled = bool(u.get("disabled"))
        st_html = (
            f'<span class="tag red">{html.escape(tr(lang, "st_disabled"))}</span>'
            if disabled
            else f'<span class="tag green">{html.escape(tr(lang, "st_normal"))}</span>'
        )
        ip = html.escape(u.get("last_ip") or "-")
        online_dev = f'{u.get("online_devices", 0)} / {u.get("total_devices", 0)}'
        dur = html.escape(format_duration_i18n(int(u.get("effective_online_secs", 0)), lang))
        traffic = html.escape(format_bytes(int(u.get("effective_bytes", 0))))
        if u.get("role") == "admin":
            ops = '<span class="muted">-</span>'
        else:
            toggle_txt = html.escape(tr(lang, "act_enable" if disabled else "act_disable"))
            toggle_act = "enable" if disabled else "disable"
            ops = (
                f'<button class="btn-sm" type="button" data-user="{uname}" data-act="{toggle_act}" onclick="runOnce(this,()=>userAct(this))">{toggle_txt}</button> '
                f'<button class="btn-sm danger" type="button" data-user="{uname}" data-act="delete" onclick="runOnce(this,()=>userAct(this))">{html.escape(tr(lang, "act_delete"))}</button>'
            )
        user_rows.append(
            f"<tr><td><strong>{uname}</strong></td><td>{role}</td><td>{inv_cell}</td><td>{st_html}</td>"
            f"<td>{online_dev}</td><td><code>{ip}</code></td><td>{dur}</td><td>{traffic}</td><td>{ops}</td></tr>"
        )

    inv_rows = []
    for inv in invites:
        inv_id = html.escape(inv["id"])
        preview = html.escape(inv.get("code_preview") or "••••••••")
        note = html.escape(inv.get("note") or "-")
        created = html.escape(inv.get("created_at") or "")
        att = int(inv.get("failed_attempts", 0))
        max_att = int(inv.get("max_attempts", 5))
        warn = tr(lang, "admin_inv_dup_warn", att=att, max_att=max_att) if att > 0 else ""
        st = f'<span class="tag green">{html.escape(tr(lang, "admin_inv_unused") + warn)}</span>'
        ops = f'<button class="btn-sm danger" type="button" data-inv="{inv_id}" onclick="runOnce(this,()=>revokeInv(this))">{html.escape(tr(lang, "admin_inv_revoke"))}</button>'
        inv_rows.append(f"<tr><td><code>{preview}</code></td><td>{note}</td><td>{st}</td><td>{created}</td><td>{ops}</td></tr>")

    total_act = total_active_invites if total_active_invites is not None else len(invites)
    more_inv_html = (
        f'<p class="note">{html.escape(tr(lang, "admin_inv_more", total=total_act, shown=len(invites)))}</p>'
        if total_act > len(invites)
        else ""
    )

    js_i18n = json.dumps(
        {
            "copied": tr(lang, "js_copied"),
            "fallback": tr(lang, "copy_fallback"),
            "genFail": tr(lang, "js_inv_gen_fail"),
            "invOnceHdr": tr(lang, "js_inv_once_hdr"),
            "invCodeLbl": tr(lang, "js_inv_code_lbl"),
            "copyCode": tr(lang, "js_copy_code"),
            "copyLink": tr(lang, "js_copy_link"),
            "reloadList": tr(lang, "js_reload_list"),
            "revokeConfirm": tr(lang, "js_revoke_confirm"),
            "revokeFail": tr(lang, "js_revoke_fail"),
            "userDelConfirm": tr(lang, "js_user_del_confirm"),
            "userActConfirm": tr(lang, "js_user_act_confirm"),
            "opFail": tr(lang, "js_op_fail"),
            "actLabels": {
                "enable": tr(lang, "act_enable"),
                "disable": tr(lang, "act_disable"),
                "delete": tr(lang, "act_delete"),
            },
        },
        ensure_ascii=False,
    )

    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title} · {html.escape(tr(lang, "admin_title"))}</title>
<style>
  {BASE_CSS}
  body {{ padding: 24px 16px 48px; }}
  .wrap {{ max-width: 1080px; margin: 0 auto; }}
  header {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px; margin-bottom: 22px; padding-bottom: 14px; border-bottom: 1px solid var(--lp-line);
  }}
  h1 {{ margin: 0; font-size: 22px; }}
  h2 {{ margin: 0 0 12px; font-size: 16px; color: #923f28; }}
  .panel {{
    background: var(--lp-card); border: 1px solid var(--lp-line); border-radius: 14px;
    padding: 18px; margin-bottom: 22px; overflow-x: auto;
  }}
  .note {{ font-size: 12px; color: var(--lp-muted); margin: 0 0 12px; }}
  .btn-ghost {{
    background: var(--lp-card); color: var(--lp-ink); border: 1px solid var(--lp-line);
    padding: 7px 12px; border-radius: 9px; cursor: pointer; font-size: 13px; text-decoration: none;
  }}
  .gen-row {{ display: flex; gap: 10px; flex-wrap: wrap; margin-bottom: 14px; }}
  input[type=text] {{
    padding: 8px 12px; border-radius: 8px; border: 1px solid var(--lp-line);
    background: var(--lp-card); color: var(--lp-ink); font-size: 13px; min-width: 220px;
  }}
  .btn-primary {{
    background: var(--lp-rust); color: #fff; border: 0; padding: 8px 14px; border-radius: 8px;
    cursor: pointer; font-size: 13px; font-weight: 600;
  }}
  .once-box {{
    display: none; background: rgba(61,130,93,.12); border: 1px solid rgba(61,130,93,.45);
    border-radius: 10px; padding: 12px 14px; margin-bottom: 14px; font-size: 13px; color: #28644b; line-height: 1.7;
  }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid var(--lp-line); white-space: nowrap; }}
  th {{ color: var(--lp-muted); font-weight: 600; }}
  .tag {{ padding: 2px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
  .tag.green {{ background: rgba(61,130,93,.16); color: #28644b; }}
  .tag.red {{ background: rgba(192,72,53,.16); color: #992f29; }}
  .tag.gray {{ background: rgba(148,163,184,.16); color: var(--lp-ink); }}
  .btn-sm {{ background: var(--lp-card); color: var(--lp-ink); border: 1px solid var(--lp-line); padding: 4px 9px; border-radius: 6px; cursor: pointer; font-size: 12px; }}
  .btn-sm.danger {{ background: #f9ece4; border-color: #e9c7bc; color: #992f29; }}
  .muted {{ color: var(--lp-muted); }}
  {EDITORIAL_CSS}
</style>
{UI_HEAD}
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>{html.escape(tr(lang, "admin_heading"))}</h1>
        <div class="note" style="margin:4px 0 0">{html.escape(tr(lang, "admin_sub", admin=admin_user))}</div>
      </div>
      <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap">
        <a class="btn-ghost" href="/">{html.escape(tr(lang, "admin_back"))}</a>
        <a class="btn-ghost" href="/admin">{html.escape(tr(lang, "admin_refresh"))}</a>
        {render_lang_switcher(lang, fixed=False)}
      </div>
    </header>

    <div class="panel">
      <h2>{html.escape(tr(lang, "admin_inv_title"))}</h2>
      <div class="gen-row">
        <input id="invNote" type="text" placeholder="{html.escape(tr(lang, "admin_inv_note_ph"))}">
        <button type="button" class="btn-primary" onclick="runOnce(this,()=>genInvite())">{html.escape(tr(lang, "admin_inv_gen_btn"))}</button>
      </div>
      <div id="onceInv" class="once-box"></div>
      {more_inv_html}
      <table>
        <thead><tr><th>{html.escape(tr(lang, "admin_th_mask"))}</th><th>{html.escape(tr(lang, "admin_th_note"))}</th><th>{html.escape(tr(lang, "admin_th_status"))}</th><th>{html.escape(tr(lang, "admin_th_created"))}</th><th>{html.escape(tr(lang, "admin_th_ops"))}</th></tr></thead>
        <tbody>{"".join(inv_rows) or f'<tr><td colspan="5" class="muted">{html.escape(tr(lang, "admin_inv_empty"))}</td></tr>'}</tbody>
      </table>
    </div>

    <div class="panel">
      <h2>{html.escape(tr(lang, "admin_users_title"))}</h2>
      <p class="note">{html.escape(tr(lang, "admin_users_note"))}</p>
      <table>
        <thead><tr><th>{html.escape(tr(lang, "admin_th_user"))}</th><th>{html.escape(tr(lang, "admin_th_role"))}</th><th>{html.escape(tr(lang, "admin_th_invite"))}</th><th>{html.escape(tr(lang, "admin_th_status"))}</th><th>{html.escape(tr(lang, "admin_th_dev"))}</th><th>{html.escape(tr(lang, "admin_th_ip"))}</th><th>{html.escape(tr(lang, "admin_th_dur"))}</th><th>{html.escape(tr(lang, "admin_th_traffic"))}</th><th>{html.escape(tr(lang, "admin_th_ops"))}</th></tr></thead>
        <tbody>{"".join(user_rows)}</tbody>
      </table>
    </div>
  </div>
<script>
const L = {js_i18n};
async function genInvite() {{
  const noteInput = document.getElementById('invNote');
  const note = noteInput.value;
  const r = await fetch('/lp-api/admin/invites', {{
    method: 'POST',
    headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify({{note}})
  }});
  if (!r.ok) {{ alert(L.genFail + r.status); return; }}
  const inv = await r.json();
  noteInput.value = '';
  const link = location.origin + '/lp-auth/register?code=' + encodeURIComponent(inv.code);
  const box = document.getElementById('onceInv');
  box.textContent = '';
  box.style.display = 'block';

  const hdr = document.createElement('strong');
  hdr.textContent = L.invOnceHdr;
  const br = document.createElement('br');
  const lbl = document.createTextNode(L.invCodeLbl);
  const codeEl = document.createElement('code');
  codeEl.style.cssText = 'font-size:15px;margin-right:10px';
  codeEl.textContent = inv.code;

  const btnCode = document.createElement('button');
  btnCode.className = 'btn-sm';
  btnCode.type = 'button';
  btnCode.textContent = L.copyCode;
  btnCode.style.marginRight = '6px';
  btnCode.addEventListener('click', () => copyText(inv.code));

  const btnLink = document.createElement('button');
  btnLink.className = 'btn-sm';
  btnLink.type = 'button';
  btnLink.textContent = L.copyLink;
  btnLink.style.marginRight = '6px';
  btnLink.addEventListener('click', () => copyText(link));

  const btnReload = document.createElement('button');
  btnReload.className = 'btn-sm';
  btnReload.type = 'button';
  btnReload.textContent = L.reloadList;
  btnReload.addEventListener('click', () => location.reload());

  box.append(hdr, br, lbl, codeEl, btnCode, btnLink, btnReload);
}}
async function copyText(t) {{
  try {{ await navigator.clipboard.writeText(t); alert(L.copied); }}
  catch(e) {{ prompt(L.fallback, t); }}
}}
async function revokeInv(btn) {{
  const id = btn.dataset.inv;
  if (!await ask(L.revokeConfirm)) return;
  const r = await fetch('/lp-api/admin/invites/' + encodeURIComponent(id) + '/revoke', {{ method: 'POST' }});
  if (r.ok) location.reload();
  else alert(L.revokeFail + r.status);
}}
async function userAct(btn) {{
  const uname = btn.dataset.user;
  const act = btn.dataset.act;
  const actName = (L.actLabels && L.actLabels[act]) || act;
  const msg = act === 'delete'
    ? L.userDelConfirm.replace('{{u}}', uname)
    : L.userActConfirm.replace('{{u}}', uname).replace('{{act}}', actName);
  if (!await ask(msg)) return;
  const r = await fetch('/lp-api/admin/users/' + encodeURIComponent(uname) + '/' + act, {{ method: 'POST' }});
  if (r.ok) location.reload();
  else alert(L.opFail + r.status);
}}
</script>
{LANG_SWITCHER_JS}
{UI_BODY}
</body>
</html>"""
