"""Safe HTML rendering and synchronized transcript/timeline behavior."""

import html

CSS = """
:root{--bg:#f6f7fb;
  --rail:#fff;
  --card:#fff;
  --hover:#efedf9;
  --accent:#7045cd;
  --ink:#181b26;
  --muted:#586478;
  --success:#087455;
  --line:#dde1eb;
  --onaccent:#fff;
  --soft:#eee8ff;
  --r:14px;
  --gap:16px}
.dark{--bg:#0D0F14;
  --rail:#12151C;
  --card:#191D26;
  --hover:#242936;
  --accent:#A78BFA;
  --ink:#F8FAFC;
  --muted:#94A3B8;
  --success:#34D399;
  --line:#2A3040;
  --onaccent:#150e28;
  --soft:#2a2240}
body,body .gradio-container{background:var(--bg)!important;color:var(--ink)}
body .gradio-container{
  --body-background-fill:var(--bg);
  --body-text-color:var(--ink);
  --body-text-color-subdued:var(--muted);
  --block-background-fill:var(--card);
  --background-fill-primary:var(--card);
  --background-fill-secondary:var(--rail);
  --border-color-primary:var(--line);
  --block-border-color:var(--line);
  --block-label-background-fill:transparent;
  --block-label-text-color:var(--muted);
  --block-label-text-weight:500;
  --input-background-fill:var(--card);
  --input-border-color:var(--line);
  --input-placeholder-color:var(--muted);
  --input-text-size:14px;
  --input-radius:10px;
  --input-shadow:none;
  --block-radius:12px;
  --button-secondary-background-fill:var(--card);
  --button-secondary-text-color:var(--ink);
  --button-secondary-background-fill-hover:var(--hover);
  --button-secondary-border-color:var(--line);
  --button-primary-background-fill:var(--accent);
  --button-primary-text-color:var(--onaccent);
  --button-primary-border-color:transparent;
  --color-accent:var(--accent);
  --link-text-color:var(--accent);
  --button-large-radius:10px;
  --button-small-radius:8px;
  --layout-gap:12px;
  --panel-background-fill:var(--rail);
  --checkbox-label-background-fill-selected:var(--soft);
  --checkbox-label-text-color-selected:var(--accent);
  --checkbox-label-border-color-selected:var(--accent);
  --checkbox-label-background-fill:transparent;
  --checkbox-label-text-color:var(--muted);
  --checkbox-label-border-color:transparent;
  --checkbox-label-shadow:none;
  --block-shadow:none;
  --shadow-drop:none;
  --button-shadow:none;
  --button-shadow-hover:none;
  --font:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;max-width:none!important;width:100%!important;padding:0!important;min-width:0!important}
main.app{padding:0!important;max-width:none!important;gap:0!important}
footer,#pages>.tab-wrapper,#pages>.tab-nav,#pages>[role=tablist],#pages>.tab-container{display:none!important}
#shell,#canvas,#pages{gap:0;min-width:0!important}
#shell{flex-wrap:nowrap;align-items:flex-start;min-height:100dvh}
#shell .tabitem{border:0;padding:0;background:transparent;min-width:0!important}
#pages>.tabitem:not(#page-search){margin:32px auto;width:calc(100% - 80px);max-width:1030px}
#shell button{transition:background .16s,border-color .16s,color .16s;box-shadow:none;font-weight:550}
#shell button:focus-visible,#shell input:focus-visible,#shell select:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
#shell h1,#shell h2,#shell h3{color:var(--ink);line-height:1.25;letter-spacing:-.025em;margin:0}
#shell h1{font-size:32px;font-weight:700;letter-spacing:-.045em}
#shell h2{font-size:23px;margin-bottom:12px}#shell h3{font-size:17px;font-weight:620}
#shell small,.intro p,#welcome p{color:var(--muted);line-height:1.5}
#shell small{font-size:12px}
#rail{flex:0 0 clamp(232px,19vw,294px)!important;position:sticky;top:0;height:100dvh;background:var(--rail);border-right:1px solid var(--line);padding:26px 16px;gap:4px;overflow-y:auto}
.brand{display:flex;gap:10px;align-items:center;font-size:18px;letter-spacing:-.7px;font-weight:700;padding:0 6px 20px}
.brand svg,.art svg{width:30px;stroke:var(--accent);stroke-width:3.5;fill:none;stroke-linecap:round;stroke-linejoin:round}
#shell #add-source,#shell #find-button,#shell #import-submit{background:var(--accent);color:var(--onaccent);border:none;border-radius:10px;font-weight:650}
#shell #add-source{margin-bottom:18px;min-height:42px}
#add-source:before{content:"+";font-size:21px;line-height:1;margin-right:6px;font-weight:400}
#shell #add-source:hover,#shell #find-button:hover,#shell #import-submit:hover{filter:brightness(1.09)}
#shell .nav-link,#shell .rail-source,#shell #rail-toggle,#shell #theme-toggle{justify-content:flex-start;text-align:left;gap:12px;padding:10px 12px;font-size:14px;border:0;color:var(--muted);background:transparent;border-radius:10px;line-height:20px;min-height:38px}
#shell .nav-link:hover,#shell .rail-source:hover,#shell #rail-toggle:hover,#shell #theme-toggle:hover{color:var(--ink);background:var(--hover)}
#shell .nav-link.active,#shell .rail-source.chosen{color:var(--accent);background:var(--soft)}
#shell .nav-link svg,#shell #rail-toggle svg,#shell #theme-toggle svg{width:18px;height:18px;stroke:currentColor;stroke-width:1.8;fill:none;stroke-linejoin:round;stroke-linecap:round}
.eyebrow{font-size:11px;font-weight:650;text-transform:uppercase;letter-spacing:.12em;color:var(--muted);margin:16px 4px 10px;padding:24px 6px 0;border-top:1px solid var(--line)}
#rail-filter textarea{font-size:13px;padding:10px 12px;min-height:38px}
#rail-list,#rail-list>div{gap:4px}
#shell .rail-source{display:block;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;font-size:13px}
.rail-source:before,.ready:before{content:"";display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--success);margin:0 9px 2px 3px}
.rail-source.waiting:before{background:#e9a73e}
.ready{color:var(--success);white-space:nowrap}
#topbar{height:64px;display:flex;align-items:center;flex-wrap:nowrap;gap:12px;padding:0 24px;border-bottom:1px solid var(--line)}
#location{min-width:0;flex:1;overflow:hidden}.crumb{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:13px;color:var(--muted);border-left:1px solid var(--line);padding-left:16px}
#shell #theme-toggle,#shell #rail-toggle{font-size:12px;gap:6px;padding:8px}
#workbench{gap:0;flex-wrap:nowrap;align-items:flex-start}
#main-search{flex:1!important;min-width:0!important;max-width:940px;margin:0 auto;padding:clamp(22px,3.3vw,56px);gap:16px}
.intro p{font-size:16px;margin:6px 0 10px}
#query-box{padding:8px;gap:8px;border:1px solid var(--line);border-radius:16px;box-shadow:0 5px 22px #0000000b;background:var(--card);align-items:center;flex-wrap:nowrap}
#query-box:focus-within,#query-box.dropping{border-color:var(--accent);box-shadow:0 0 0 3px var(--soft)}
#query-box:before{content:"";width:16px;height:16px;margin-left:10px;flex:none;background:var(--muted);mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2'%3E%3Ccircle cx='10' cy='10' r='8'/%3E%3Cpath d='m16 16 6 6'/%3E%3C/svg%3E") center/contain}
#moment-query,#moment-query input{border:0!important;box-shadow:none!important;background:transparent!important;min-width:0!important}
#moment-query input{padding:12px 4px;font-size:16px;white-space:nowrap}
#shell #find-button{min-height:44px;font-size:14px;white-space:nowrap;padding:0 19px}
#drop-shortcut{display:none!important}
#scope-options{margin-left:auto!important}
#search-mode .wrap{gap:3px!important}
#scope-controls{display:flex;flex-wrap:nowrap;gap:8px}
#scope-options{border:0;background:transparent;flex:0 1 auto!important;min-width:100px!important}
#scope-options:has([aria-expanded=true]){flex:1 1 100%!important}
#shell #rail-toggle,#shell #theme-toggle{display:flex;align-items:center;white-space:nowrap;flex-basis:auto!important}
#shell #player-nav button{flex:0 0 auto!important;white-space:nowrap}
#shell #player-nav>div:first-child{flex:auto!important;min-width:0}
#shell [data-testid=block-info],#shell .block-title{background:transparent!important;color:var(--muted)!important;font-size:13px;font-weight:500}
#shell .block:has(>button.label-wrap)>button{font-weight:500}
#shell .tile .html-container,#shell .source-card .html-container{padding:0}
#shell #regenerate,#shell .card-actions button,#shell .feedback button{white-space:normal}
#shell .feedback button:last-child{flex-grow:1.4!important}
#shell #synced{min-height:120px;overflow:visible}
#player #synced .transcript-scroll{max-height:clamp(164px,calc(100dvh - 655px),410px)}
#player>div{flex-shrink:0!important}
#main-search.submitting:after{content:"Working…";order:-1;padding:12px 16px;border-radius:12px;color:var(--muted);background:var(--hover);animation:pulse .9s infinite alternate}
#main-search.submitting #find-button{opacity:.65}
#shell .result-card .label-wrap{padding:4px 0!important}
#shell .result-card .feedback button{padding:4px;line-height:1.25}
#shell .result-card .card-actions button{padding:8px 4px}
#shell #scope-controls .form{background:transparent;border:none}
#shell #query-box:focus-within input{outline:none}
#shell .source-card .art svg{width:26px}
#shell #rail .brand{padding:0 4px 16px}
#shell #rail .html-container{padding:0}
#shell #player-nav{flex-wrap:nowrap}
#shell .transport{flex-wrap:wrap}
#shell #find-button{flex-basis:auto!important}
#shell #page-search .intro p{margin-bottom:2px}
#shell #page-search .intro h1{font-size:30px}
#shell #page-search .intro{padding-top:4px}
#scope-controls #scope-options{max-width:100%}
#scope-controls #scope-options:has(>button:not(.open)){min-width:104px!important}
#scope-controls #scope-options:has(>button.open){flex-basis:100%!important}
#shell #player-nav>div{min-width:0!important}
#page-search:has(#player) #main-search{padding-top:20px}
#shell #player .html-container{padding:0}
#shell .result-card .html-container{padding:0}
#player .transcript-scroll p{font-size:14px;padding:8px}
#shell .transport output{min-width:30px}
#shell #example-panel h3{font-size:14px;color:var(--muted)}
#shell .intro h1{letter-spacing:-.03em}
#shell .tile .source-info{padding-right:20px}
#shell .tile:after{position:absolute;content:"→";right:18px;top:calc(50% - 10px);color:var(--accent);pointer-events:none}
#shell #main-search{gap:14px}
#shell #query-box input[type=text]{display:block}
#shell #rail-filter{margin-bottom:6px}
#shell #player-nav button{padding:6px}
#shell #scope-controls #scope-options{width:auto}
#shell #clip-info{padding:0}
#shell .transport button{padding:6px;font-size:12px}
#shell .tabitem{padding-top:0!important}
#scope-options>button{color:var(--muted);padding:8px;font-size:13px}
#search-mode{flex:auto!important;max-width:max-content}
#search-mode label,#library-layout label,#import-kind label{padding:7px 12px;border-radius:9px;box-shadow:none;font-size:13px}
#search-mode input,#library-layout input,#import-kind input{position:absolute;opacity:0}
#search-mode label:focus-within,#library-layout label:focus-within,#import-kind label:focus-within{outline:2px solid var(--accent)}
#search-mode label:has(:checked),#library-layout label:has(:checked),#import-kind label:has(:checked){background:var(--soft);color:var(--accent);border-color:transparent}
#gallery,#gallery>div,#suggested,#discovery,#related,#ranked-cards>div{gap:12px}
#discovery{gap:24px}
#gallery h3{margin-top:4px}
.gallery-grid,.library-grid{display:grid!important;grid-template-columns:repeat(auto-fit,minmax(min(240px,100%),1fr));gap:14px!important}
.tile,.source-card,.result-card,#welcome,#import-panel{padding:18px;background:var(--card);border:1px solid var(--line);border-radius:var(--r);min-width:0!important;gap:12px}
.tile{position:relative;transition:background .15s,border-color .15s}
.tile:hover,.tile:focus-within,#shell .example-button:hover{background:var(--hover);border-color:var(--accent)}
#shell .tile-link{position:absolute;inset:0;opacity:0;width:100%;height:100%}
.source-info{display:flex;align-items:center;gap:16px;text-align:left}
.source-info>div:last-child{min-width:0}
#shell .source-info h3{font-size:15px;overflow-wrap:anywhere;margin-bottom:6px}
.art{display:grid;place-items:center;flex:none;width:64px;height:64px;background:#372a64;border-radius:12px}
.art svg{width:32px;stroke:#c4b5fd;stroke-width:1.6}
.art.text{background:#153d40}.art.text svg{stroke:#7be1cb}.art.podcast{background:#4b293e}.art.podcast svg{stroke:#fca9cc}
#shell .example-button{display:flex;align-items:center;justify-content:flex-start;gap:12px;text-align:left;background:var(--card);font-size:14px;line-height:1.45;color:var(--ink);border-radius:12px;padding:14px 16px;border:1px solid var(--line);font-weight:450;min-height:48px}
.example-button:before{content:"↗";color:var(--accent);font-size:17px}
#shell #regenerate{font-size:12px;background:transparent;color:var(--accent);border:0;padding:4px}
#suggested>.row{align-items:center}
#example-panel{gap:10px}#example-panel p{font-size:12px;color:var(--muted)}
#found:empty,#found:not(:has(p)),#ranked-cards:not(:has(.result-card)),#gallery:not(:has(.tile)),#topics:not(:has(button)),#notice:not(:has(p)),#offset-data{display:none}
#notice{position:fixed;bottom:18px;right:18px;width:auto;z-index:20;background:var(--hover);border-radius:10px;padding:12px 16px}
#found p{margin:0;color:var(--muted);font-size:14px}
#main-search:has(#found p) .intro{display:none}
#main-search:has(#found p){padding:24px;gap:12px}
#shell .result-card{padding:16px;gap:10px}
.result-title{display:flex;gap:10px;align-items:baseline;margin-bottom:6px}
.result-title span{color:var(--accent);font-size:13px;font-weight:650}
#shell .result-title h3{font-size:16px;overflow-wrap:anywhere}
.result-card p{font-size:14px;line-height:1.55;margin:10px 0 0}
mark{background:var(--soft);color:var(--accent);border-radius:3px}
.result-card.selected{border-color:var(--accent)}
.result-card.playing .result-title span{color:var(--success)}
.result-card.playing .result-title span:after{content:" · Playing"}
#shell .card-actions,#shell .feedback,#player-nav{gap:6px;align-items:center}
#shell .card-actions button,#shell .feedback button,#player-nav button{font-size:12px;min-width:0!important;padding:7px 8px;min-height:32px}
#shell .play-moment{background:var(--soft);color:var(--accent)}
#shell .feedback button,#player-nav button{border:0;background:transparent;color:var(--muted)}
#shell .feedback button:hover,#player-nav button:hover{background:var(--hover);color:var(--ink)}
#shell .result-card .block:has(>button){border:0;background:transparent}
#shell .result-card .block>button{padding:4px;font-size:12px;color:var(--muted)}
#player{position:sticky;top:0;min-height:calc(100dvh - 64px);max-height:100dvh;overflow:auto;padding:20px;flex:0 0 39%!important;background:var(--rail);border-left:1px solid var(--line);gap:12px}
#player-nav,#transcript-head{align-items:center;flex-wrap:nowrap}
#shell #player-nav h3,#shell #transcript-head h3{font-size:15px;white-space:nowrap}
#player .moment-card h3{font-size:16px;line-height:1.4;overflow-wrap:anywhere}
#player .moment-card div{color:var(--muted);font-size:13px;margin-top:4px}
#player .moment-card p{display:none}
#player:has([data-playable="0"]) :is(.transport,#save-moment,#recording-player){display:none!important}
#clip-video video{max-height:235px;object-fit:contain}
#recording-player{height:1px!important;min-height:1px!important;overflow:hidden;position:absolute;opacity:0;pointer-events:none}
.transport{display:flex;gap:8px;align-items:center;font-size:12px;font-variant-numeric:tabular-nums;color:var(--muted)}
.transport button,.transport select,.seek-match{padding:5px 8px;border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:8px;font-size:12px}
.transport input{min-width:36px;width:65px;accent-color:var(--accent);margin-left:auto}
.transcript-scroll{max-height:40vh;overflow:auto;line-height:1.55}
.transcript-row{display:flex;width:100%;gap:10px;text-align:left;border:0;background:transparent;padding:9px;border-radius:8px;cursor:pointer;color:var(--muted);font-size:13px}
#shell .transcript-row{font-weight:400}.transcript-row strong{color:var(--accent);font-variant-numeric:tabular-nums;font-weight:500}
.transcript-row:hover,.transcript-row.match{background:var(--hover);color:var(--ink)}
.transcript-row.active{background:var(--soft);color:var(--ink)}
.timeline{display:flex;gap:2px;width:100%;position:relative;margin:8px 0 4px}
.chapter-bar{height:14px;border-radius:4px;background:var(--accent);border:0;cursor:pointer;min-width:2px;opacity:.62}
.timeline-legend{font-size:11px;color:var(--muted)}
.timeline .playhead{position:absolute;height:26px;top:-2px;left:0;border-left:2px solid var(--ink);pointer-events:none}
.seek-match{margin:3px 4px 0 0;color:var(--accent);font-size:11px}
.seek-match[aria-current=true]{background:var(--soft);border-color:var(--accent)}
.seek-match.saved{color:var(--success)}
.moment-track{height:13px;position:relative}.moment-track span{position:absolute;height:4px;background:var(--accent);border-radius:3px}
.moment-track span.saved{top:5px;background:var(--success)}
#filters>div{min-width:130px!important}
.library-list{display:grid!important;grid-template-columns:100%}
.library-list .source-card{display:grid;grid-template-columns:1fr auto auto;align-items:center}
#shell .source-card h3{font-size:14px}.source-card .art{width:46px;height:46px}
#page-settings{max-width:760px!important}
#shell #import-panel{padding:20px;gap:8px;
  --layout-gap:8px}
#shell #import-panel .form{padding:0}
#shell #import-panel #preview-details{padding:0}
#shell #import-panel #import-submit{min-height:44px}
#player:not(:has([data-result])) :is(#next-moment,#previous-moment){display:none!important}
#shell .moment-track span.current{background:var(--ink);height:5px}
#shell #scope-controls:has(button.open){flex-wrap:wrap}
#shell #scope-controls #scope-options:has(>button:not(.open)){max-width:108px}
#shell #player-nav{display:grid;grid-template-columns:minmax(0,1fr) auto auto auto}
#shell .transport{gap:6px}
#shell .transport input{flex:1;max-width:72px}
#shell #player-nav button{padding-inline:4px}
#shell #player-nav h3{white-space:normal}
#shell .transport select{padding:4px;min-width:38px}
#shell #player #transcript-head{gap:6px}
#shell .source-card>.html-container{flex:1}
#preview-details{flex:3!important}
.preview-card{border:1px solid var(--line);border-radius:12px;background:var(--rail);padding:16px;overflow-wrap:anywhere}
.preview-card p{font-size:13px;color:var(--muted);margin:6px 0}
#shell .busy-placeholder{height:36px;border-radius:10px;background:var(--card);animation:pulse 1.2s ease-in-out infinite alternate}
@keyframes pulse{to{opacity:.45}}
@media(min-width:901px){#shell.narrow #rail{display:none}}
@media(max-width:1120px){#rail{flex-basis:204px!important;padding:20px 10px}#player{padding:14px;flex-basis:41%!important}#main-search:has(#found p){padding:16px}#shell .brand{font-size:16px}#shell #player-nav{flex-wrap:wrap}}
@media(max-width:900px){
#rail{display:none}#shell.drawer #rail{display:flex!important;position:fixed;inset:0 auto 0 0;width:min(80vw,300px);z-index:40;box-shadow:0 0 0 100vmax #0007}
#pages>.tabitem:not(#page-search){width:calc(100% - 32px);margin:16px auto}
#player:has([data-result]):not(.revealed){display:none!important}
#workbench{flex-direction:column}#main-search,#player{width:100%;padding:16px}
#player{position:relative;order:-1;max-height:none;min-height:0;border:0;border-bottom:1px solid var(--line)}
#topbar{padding:0 12px;height:54px;gap:4px}
#shell h1{font-size:26px}#shell .intro p{font-size:14px}
#query-box{padding:5px;gap:4px}#query-box:before{display:none}
#moment-query input{font-size:14px;padding-left:8px}
#shell #find-button{padding:0 10px;min-width:76px!important;font-size:13px}
#shell .library-list .source-card{display:flex}
#shell #scope-options{min-width:82px!important}
#shell #scope-options>button{padding-inline:3px}
#shell #search-mode label{padding:7px}
#shell #import-panel,#shell #welcome{padding:14px}
#shell .result-card{padding:12px}
}
/* Disclosure and empty states */
#shell #rail{padding:20px 14px;gap:2px}
#shell #rail-toggle{cursor:pointer}
#shell #rail-library{gap:4px;min-width:0}
#shell #rail .nav-link,#shell #rail .rail-source{padding:8px 12px;min-height:36px}
#shell #rail .brand{padding-bottom:12px}
#shell #rail .eyebrow{margin:10px 0 6px;padding-top:18px}
#shell #add-source{margin-bottom:12px}
#shell #rail-toggle,#shell #close-preview{width:36px;min-width:36px!important;min-height:36px;font-size:0;gap:0;padding:8px;justify-content:center}
#shell #rail-toggle svg,#shell #close-preview svg{flex:none;width:20px;height:20px}
#shell #main-search:has(#welcome){max-width:820px;min-height:calc(90dvh - 64px);justify-content:center;gap:20px}
#main-search:has(#welcome) .intro{text-align:center}
#main-search:has(#welcome) #discovery{display:none}
#shell #scope-controls{width:100%;align-items:center;justify-content:space-between}
#shell #scope-controls #search-mode{margin:0!important;flex:0 1 auto!important}
#shell #scope-controls #scope-options{margin:0 0 0 auto!important}
#shell #scope-controls:has(button.open){position:relative}
#shell #scope-controls:has(button.open) #search-mode{position:absolute;left:0;top:0;z-index:2}
#shell #scope-controls:has(button.open) #scope-options>button{width:max-content;margin-left:auto}
#shell #filters .form .block{padding-block:4px}
#shell #filters .form .wrap{min-height:32px}
#shell #filters .form input{padding-block:0}
#shell #filters .form label{padding-block:0}
#shell #filters .form .wrap-inner{padding-block:0}
#shell #welcome{background:none;border:0;padding:0;gap:12px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}
#shell #welcome button{display:flex;align-items:center;justify-content:center;gap:10px;min-height:78px;border-radius:14px;background:var(--card);border:1px solid var(--line);color:var(--ink);font-size:14px;transition:transform .15s}
#shell #welcome button:hover,.source-card:hover{border-color:var(--accent);background:var(--hover)}
#shell #welcome button:hover{transform:translateY(-2px)}
#welcome svg,#library-empty svg,#close-preview svg,#demo-cards svg{fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;width:22px;height:22px;color:var(--accent)}
#shell #library-empty{min-height:62vh;align-items:center;text-align:center;justify-content:center}
#shell #library-empty svg{width:52px;height:52px;background:var(--soft);padding:12px;border-radius:14px;margin:0 auto 20px}
#library-empty p{color:var(--muted);margin:8px auto}
#shell #library-empty button{max-width:160px;flex-grow:0}
#shell #scope-options{flex-grow:0!important;min-width:0!important}
#shell #scope-options>button{display:flex;justify-content:flex-end;align-items:center;gap:8px;min-height:36px}
#shell .label-wrap{align-items:center;gap:8px}
#shell .label-wrap>span:first-child{flex:1}
#shell #scope-options>button>span:first-child{flex:0}
#shell .label-wrap>.icon{display:none}
#shell button.label-wrap:after{content:"";display:inline-block;width:7px;height:7px;flex:none;border-right:1.5px solid currentColor;border-bottom:1.5px solid currentColor;transform:rotate(45deg);margin:-3px 5px 0 0}
#shell button.label-wrap.open:after{transform:rotate(225deg);margin-top:4px}
/* Recording covers and card selection */
#shell .art{position:relative;overflow:hidden;width:116px;height:78px;border-radius:10px;background:linear-gradient(140deg,#292050,#50388b)}
#shell .art.text{background:linear-gradient(140deg,#102e35,#175859)}
#shell .art.podcast{background:linear-gradient(140deg,#42213c,#8b415b)}
#shell .art img{width:100%;height:100%;object-fit:cover;position:absolute;inset:0;transition:transform .2s}
#shell .art.podcast img{object-fit:contain;background:#101722}
#shell :is(.source-card,.tile):hover img{transform:scale(1.04)}
#shell :is(.source-card,.tile) .art svg.wave{width:92%;stroke-width:2.5}
.duration{position:absolute;bottom:6px;right:6px;border-radius:6px;color:white;background:#080a11de;padding:2px 6px;font-variant-numeric:tabular-nums;font-size:11px;font-weight:600}
#shell .tile{padding:12px}
#shell .tile .source-info{gap:12px}
#shell .library-grid{grid-template-columns:repeat(auto-fill,minmax(min(288px,100%),1fr));align-items:start}
#shell .source-card{position:relative;gap:8px;padding:12px;transition:border-color .15s}
#shell .library-grid .source-info{display:block}
#shell .library-grid .art{width:100%;height:auto;aspect-ratio:16/8.5;margin-bottom:14px}
#shell .library-grid .source-info>div:last-child{min-height:84px;padding-inline:4px}
#shell .gallery-grid{align-items:stretch}
#shell .gallery-grid .tile{display:flex;justify-content:center}
#shell .source-card .pick-source{position:absolute;z-index:2;left:20px;top:20px;width:auto;min-width:0!important;background:#0d0f14de;border-radius:8px;overflow:hidden;padding:5px}
#shell .pick-source label{gap:0;padding:0}
#shell .pick-source span{position:absolute;clip-path:inset(100%)}
#shell .source-card:has(.pick-source input:checked){border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
#shell .pick-source:focus-within{outline:2px solid var(--accent)}
#shell .source-card>button{background:var(--soft);color:var(--accent);min-height:36px}
#shell .source-card button.label-wrap{padding:8px;color:var(--muted);font-size:13px}
#shell .library-list .source-card{grid-template-columns:auto 1fr auto minmax(140px,24%)}
#shell .library-list .pick-source{position:static}
#shell #filters{gap:12px;align-items:center}
#shell #filters>.form{flex:1;min-width:min(100%,480px)!important}
#shell #filters .block{padding:6px 10px}
#shell #filters input{min-height:32px;padding:4px}
#shell #filters #library-layout{flex:0 0 auto!important;width:auto;min-width:120px!important}
#shell #bulk{justify-content:flex-end}
#shell #bulk button{flex:0 0 auto!important;min-width:0!important;padding:8px 14px}
#shell #page-settings .form .block,#shell #import-panel .form .block{padding:8px 12px}
/* Modal and sample chooser */
#shell:has(#import-overlay){height:100dvh;overflow:hidden}
#shell #import-overlay{position:fixed;inset:0;z-index:100;display:grid;place-items:center;overflow:auto;padding:16px;background:#050611b8;backdrop-filter:blur(5px)}
#shell #import-panel{width:min(640px,calc(100vw - 32px));max-height:calc(100dvh - 32px);overflow:auto;gap:14px;padding:22px;box-shadow:0 24px 75px #0004}
#shell #import-panel>div{flex-shrink:0!important}
#shell #import-panel h2{margin:4px 0 0}
#shell #import-panel .html-container{padding:0}
#shell #close-preview{background:var(--hover);border:0;border-radius:50%}
#shell #close-preview svg{color:var(--muted)}
#shell #close-preview:hover svg{color:var(--ink)}
#shell #import-actions{justify-content:flex-end}
#shell #import-panel #import-submit{min-height:40px;flex:0 0 auto!important;font-size:14px;padding:8px 18px}
#shell #demo-cards .wrap{display:grid;grid-template-columns:1fr 1fr;gap:8px}
#shell #demo-cards label{border:1px solid var(--line);background:var(--rail);border-radius:12px;padding:12px;gap:12px;display:flex;align-items:center}
#shell #demo-cards label:hover{background:var(--hover)}
#shell #demo-cards label:has(:checked){border-color:var(--accent);background:var(--soft)}
#shell #demo-cards label:focus-within{outline:2px solid var(--accent);outline-offset:2px}
#demo-cards input{position:absolute;opacity:0}
#shell #demo-cards span{white-space:pre-line;color:var(--muted);font-size:12px;line-height:1.65}
#shell #demo-cards span::first-line{color:var(--ink);font-size:14px;font-weight:600}
#demo-cards svg{border-radius:10px;background:#154541;color:#82e5c2;width:40px;height:40px;padding:9px;flex:none}
#demo-cards label:nth-child(2) svg{background:#54243e;color:#fca9cc}
#demo-cards label:nth-child(3) svg{background:#1a3d62;color:#83caff}
#demo-cards label:nth-child(4) svg{background:#57371c;color:#ffcd88}
#demo-cards label:nth-child(5) svg{background:#382962;color:#c4b5fd}
#shell .demo-questions h3{font-size:14px;margin:4px 0 8px}
#shell .demo-questions li{font-size:14px;margin:4px 0 4px 18px;color:var(--muted);list-style:disc}
@media(max-width:650px){
 #shell #welcome,#shell #demo-cards .wrap{grid-template-columns:1fr}
 #shell #welcome button{min-height:56px}
 #shell #main-search:has(#welcome){min-height:calc(94dvh - 54px)}
 #shell #page-search .intro h1{font-size:24px}
 #shell #import-panel{padding:14px}
 #shell .library-list .source-card{display:flex}
 #shell .library-list .pick-source{position:absolute}
 #shell .tile .art{width:86px}
 #shell #filters>.form{display:grid;grid-template-columns:1fr 1fr}
}
#insight-dashboard{padding:0}
.insight-cards,.insight-grid{display:grid;gap:12px;grid-template-columns:repeat(5,minmax(0,1fr))}
.insight-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
#insight-dashboard article{border-radius:14px;background:var(--card);border:1px solid var(--line);padding:16px;min-width:0}
#insight-dashboard strong{display:block;color:var(--ink);font-size:24px;letter-spacing:-.03em;margin:6px 0}
#insight-dashboard p{color:var(--muted);font-size:13px;line-height:1.5;margin:12px 0}
#insight-dashboard .stat-row{display:grid;grid-template-columns:1fr auto auto;align-items:center;gap:5px 10px;margin:12px 0;font-size:13px;font-variant-numeric:tabular-nums}
.stat-row>div{height:5px;grid-column:1/-1;background:var(--line);border-radius:8px}
.stat-row i{display:block;height:100%;border-radius:8px;background:var(--accent)}
.insight-grid article:first-child i{background:var(--success)}
@media(max-width:1100px){.insight-cards{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:720px){.insight-cards{grid-template-columns:repeat(2,minmax(0,1fr))}.insight-grid{grid-template-columns:1fr}}

#discovery:has(#suggested .example-button) #example-panel .row,#discovery:has(#suggested .example-button) #example-panel h3{display:none}
#shell .transport #rate{min-width:64px;font-size:12px;height:30px}
#shell .transport #volume{min-width:32px}
#clip-player{position:absolute!important;opacity:0;pointer-events:none;min-height:0!important;height:1px;overflow:hidden}
#shell #clip-seek{width:100%;accent-color:var(--accent);cursor:pointer}
#player:not(:has(#clip-player)) #clip-seek{display:none}
@media(min-width:901px){
 #shell,#canvas,#pages,#page-search,#workbench{overflow:visible!important}
 #shell #player{position:sticky!important;top:0;align-self:flex-start;max-height:100dvh;overflow-y:auto}
}
@media(prefers-reduced-motion:reduce){#shell *{animation:none!important;transition:none!important}}
"""

JS = r"""() => {
 if(window.__ftm) return;
 window.__ftm=true;
 const $=s=>document.querySelector(s);
 const all=s=>Array.from(document.querySelectorAll(s));
 const query=()=>$('#moment-query input');
 const icons={
 'paste-shortcut':'M10 13a5 5 0 0 0 7 0l4-4a5 5 0 0 0-7-7l-2 2M14 11a5 5 0 0 0-7 0l-4 4a5 5 0 0 0 7 7l2-2',
 'upload-shortcut':'M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5',
 'demo-shortcut':'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M10 8l6 4-6 4Z',
 'close-preview':'M6 6l12 12M18 6 6 18',
 'nav-search':'M3 10 12 3l9 7v11h-6v-7H9v7H3Z',
 'nav-library':'M4 4v16M9 4v16m5-15 6 14',
 'nav-bookmarks':'M6 4Q6 3 7 3h10q1 0 1 1v17l-6-4-6 4Z',
 'nav-evaluation':'M4 20v-7m7 7V4m7 16V9',
 'nav-settings':'M3 7h4m4 0h10M3 17h10m4 0h4M7 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0m6 10a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
 'rail-toggle':'M3 6h18M3 12h18M3 18h18',
 'all-sources':'M3 7l9-4 9 4-9 4-9-4Zm0 5 9 4 9-4M3 17l9 4 9-4',
 'theme-toggle':'M12 7a5 5 0 1 0 0 10 5 5 0 1 0 0-10M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1'
 };
 const sidebar=()=>$('#shell').classList.remove('drawer');
 window.ftmFocus=()=>{sidebar();setTimeout(()=>{if(query()?.offsetWidth){query().focus({preventScroll:true});window.scrollTo(0,0)}},160)};
 const clip='#clip-video,#clip-player';
 const bound=new WeakSet();
 let active=null,last=null,playing=null;
 function media(selector=clip+',#recording-player,#library-audio'){
  const entries=[];
  for (const box of all(selector)){
   const add=root=>root.querySelectorAll('video,audio').forEach(player=>entries.push({box,player}));
   add(box);
   box.querySelectorAll('*').forEach(el=>{if(el.shadowRoot)add(el.shadowRoot)});
  }
  return entries;
 }
 const player=selector=>media(selector).find(e=>e.player.currentSrc||e.player.src)?.player;
 const current=()=>active?.isConnected ? active : player(clip);
 const offset=()=>Number($('#playback-offset')?.dataset.offset||0);
 const stamp=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
 function sync(seconds,root){
  const cursor=root?.querySelector('.playhead');
  if(cursor)cursor.style.left=Math.min(100,100*seconds/Number(cursor.dataset.duration))+'%';
  const seek=root?.querySelector('#clip-seek');
  if(seek&&current()?.duration){
   seek.max=current().duration;
   seek.value=current().currentTime;
  }
  const out=root?.querySelector('#elapsed');
  if(out && out.textContent!==stamp(seconds))out.textContent=stamp(seconds);
  root?.querySelectorAll('.transcript-row').forEach(row=>{
   const yes=seconds>=Number(row.dataset.start)&&seconds<Number(row.dataset.end);
   row.classList.toggle('active',yes);
   if(yes&&last!==row){
    const box=row.closest('.transcript-scroll');
    if(box&&$('#follow input')?.checked!==false)box.scrollTop+=row.getBoundingClientRect().top-box.getBoundingClientRect().top-box.clientHeight/3;
    last=row;
   }
  });
 }
 function mark(){
  const id=$('#clip-info [data-result]')?.dataset.result;
  for(const card of all('.result-card')){
   const yes=card.id==='hit-'+id;
   card.classList.toggle('selected',yes);card.classList.toggle('playing',yes&&!!playing&&!playing.paused);
  }
 }
 function searchLabel(){
   const btn=$('#find-button');
   const label=/^https?:\/\//i.test(query()?.value.trim())?'Preview source':'Search';
   if(btn && btn.textContent.trim()!==label)btn.textContent=label;
 }
 const demos=[
  'M12 22V10M12 14Q2 14 2 4Q12 4 12 14M12 11Q12 2 22 2Q22 11 12 11',
  'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 10v2a7 7 0 0 0 14 0v-2M12 19v3',
  'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
  'M3 4h18v13H3zM7 21l5-4 5 4M7 12l4-4 3 3 3-3',
  'M3 10v4M8 4v16M13 7v10M18 3v18M22 10v4'
 ];
 function icon(btn,d){
   if(btn&&d&&!btn.querySelector('svg'))btn.insertAdjacentHTML('afterbegin','<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+d+'"/></svg>');
 }
 let opener=null,modal=false;
 function dialog(){
   const panel=$('#import-panel');
   if(Boolean(panel)===modal)return;
   modal=Boolean(panel);
   if(panel)window.scrollTo(0,0);
   if(panel)opener=document.activeElement;
   for(const el of all('#rail,#canvas'))el.inert=modal;
   if(panel){
     panel.setAttribute('role','dialog');
     panel.setAttribute('aria-label','Add source');
     panel.setAttribute('aria-modal','true');
     requestAnimationFrame(()=>($('#link-entry input')||$('#link-entry textarea')||$('#close-preview'))?.focus());
   }else if(opener?.isConnected)opener.focus({preventScroll:true});
 }
 function attach(){
  searchLabel();
  dialog();
  // Gradio scopes app CSS inside this wrapper. Hidden overflow there traps sticky panels.
  const root=$('#shell')?.closest('.gradio-container');
  if(root&&root.style.overflow!=='clip')root.style.setProperty('overflow','clip','important');
  for(const [id,d] of Object.entries(icons))icon($('#'+id),d);
  for(const [id,label] of [['rail-toggle','Toggle sidebar'],['close-preview','Close dialog']]){
    const button=$('#'+id);
    if(button&&!button.title){button.title=label;button.setAttribute('aria-label',label)}
  }
  all('#demo-cards label').forEach((el,i)=>icon(el,demos[i]));
  for (const btn of all('.nav-link[id^="nav-"]')){
    const selected=!!$('#page-'+btn.id.slice(4))?.offsetWidth;
    btn.classList.toggle('active',selected);
    if(selected)btn.setAttribute('aria-current','page');else btn.removeAttribute('aria-current');
  }
  mark();
  for(const {box,player:el} of media()){
    if(bound.has(el))continue;
    bound.add(el);
    const library=box.id==='library-audio';
    const full=library||box.id==='recording-player';
    el.addEventListener('play',()=>{
      for(const e of media())if(e.player!==el)e.player.pause();
      if(!library){if($('#play-pause'))$('#play-pause').textContent='Pause';active=el;playing=full?null:el;el.playbackRate=Number($('#rate')?.value||1);el.volume=Number($('#volume')?.value||1);mark()}
    });
    el.addEventListener('pause',()=>{if(el===active&&$('#play-pause'))$('#play-pause').textContent='Play';if(playing===el){playing=null;mark()}});
    el.addEventListener('timeupdate',()=>{if(!el.paused||el===active)sync(el.currentTime+(full?0:offset()),$(library?'#page-library':'#player'))});
  }
  const audioBox=$('#clip-player');
  if(audioBox)audioBox.inert=true;
  const node=$('#playback-offset');
  if(node&&!node.dataset.init){node.dataset.init='1';active?.pause();active=null;if($('#play-pause'))$('#play-pause').textContent='Play';sync(offset(),$('#player'))}
 }
 for(const tab of all('#pages>.tabitem')){
   new MutationObserver(attach).observe(tab,{attributes:true,attributeFilter:['style']});
 }
 let scheduled=false;
 new MutationObserver(()=>{if(!scheduled){scheduled=true;requestAnimationFrame(()=>{scheduled=false;attach()})}}).observe(document.body,{childList:true,subtree:true});
 window.ftmDone=()=>{
   $('#player')?.classList.remove('revealed');
   $('#main-search')?.classList.remove('submitting');
   searchLabel();
 };
 window.ftmReveal=()=>{$('#player')?.classList.add('revealed');if(innerWidth<=900)$('#player')?.scrollIntoView({block:'start'})};
 window.ftmPlay=()=>{
   let left=45;
   const go=()=>{attach();const el=player(clip);
    if(!el&&left-->0)return setTimeout(go,100);
    if(el){
      window.ftmReveal();
      el.currentTime=0;
      el.play().catch(()=>$('#play-pause')?.focus());
    }
   };setTimeout(go,180)
 };
 document.addEventListener('input',e=>{
   if(e.target.id==='clip-seek'&&current())current().currentTime=Number(e.target.value);
   if(e.target.id==='volume'&&current())current().volume=Number(e.target.value);
   if(e.target.id==='rate'&&current())current().playbackRate=Number(e.target.value);
   if(e.target===query())searchLabel();
 });
 document.addEventListener('click',e=>{
   const btn=e.target.closest('button');
   if(!btn)return;
   if(btn.id==='play-pause'&&current()){const el=current();if(el.paused)el.play().catch(()=>{});else el.pause()}
   if(btn.matches('#suggested .example-button,#related .example-button')&&query())query().value=btn.textContent.trim().split(/\s+·\s+/).pop();
   if(btn.id==='find-button'||btn.matches('#suggested .example-button,#related .example-button'))$('#main-search')?.classList.add('submitting');
   if(btn.id==='rail-toggle'){
     $('#shell').classList.toggle(innerWidth<=900?'drawer':'narrow');
     if(innerWidth<=900)$('#add-source')?.focus();
   }
   if(btn.id==='theme-toggle')document.body.classList.toggle('dark');
   if(btn.closest('#rail')){sidebar();window.scrollTo(0,0)}
   if(btn.matches('.nav-link,#hide-player,.rail-source,#add-source,#next-moment,#previous-moment,.see-text,.play-moment'))media().forEach(({player})=>player.pause());
   if(btn.hasAttribute('data-jump')&&current())current().currentTime=Math.max(0,current().currentTime+Number(btn.dataset.jump));
   if(btn.matches('[data-recording-seek]')){
     attach();
     const library=btn.closest('#page-library');
     const seconds=Number(btn.dataset.recordingSeek);
     const el=player(clip);
     const within=el&&seconds>=offset()&&seconds<offset()+el.duration;
     const audio=library?player('#library-audio'):within?el:player('#recording-player');
     if(!audio)return;
     if(btn.matches('.seek-match'))btn.closest('.html-container')?.querySelectorAll('.seek-match').forEach(b=>b.setAttribute('aria-current',String(b===btn)));
     const go=()=>{audio.currentTime=seconds-(audio===el?offset():0);audio.play().catch(()=>{})};
     if(audio.readyState)go();else audio.addEventListener('loadedmetadata',go,{once:true});
   }
 });
 document.addEventListener('pointerdown',e=>{if($('#shell').classList.contains('drawer')&&!e.target.closest('#rail,#rail-toggle')){e.preventDefault();sidebar()}});
 document.addEventListener('keydown',e=>{
  if(e.target===query()&&e.key==='Enter')$('#main-search')?.classList.add('submitting');
  if(e.key==='Escape'){if($('#shell').classList.contains('drawer'))$('#rail-toggle').focus();sidebar();if($('#close-preview')?.offsetWidth)$('#close-preview').click();return}
  if(modal){
    if(e.key==='Tab'){
      const focusable=all('#import-panel :is(button,input,textarea,select,a[href])').filter(n=>!n.disabled&&n.offsetWidth&&n.tabIndex>=0&&(n.type!=='radio'||n.checked));
      const first=focusable[0],last=focusable.at(-1);
      if(e.shiftKey && e.target===first){e.preventDefault();last?.focus()}
      if(!e.shiftKey && e.target===last){e.preventDefault();first?.focus()}
    }
    return;
  }
  if(e.metaKey||e.ctrlKey){
   if(e.key.toLowerCase()==='k'){e.preventDefault();if(!query()?.offsetWidth)$('#nav-search').click();window.ftmFocus()}
   if(e.key==='Enter'&&query()?.offsetWidth&&(!e.target.matches('input,textarea,select')||e.target===query())){e.preventDefault();$('#find-button').click()}
   return;
  }
  if(e.target.closest('.result-card')&&['ArrowDown','ArrowUp'].includes(e.key)){
    const buttons=all('.result-card .see-text'),i=buttons.indexOf(e.target.closest('.result-card').querySelector('.see-text'));
    const dest=buttons[i+(e.key==='ArrowDown'?1:-1)];
    if(dest){e.preventDefault();dest.focus();dest.click()}
  }
 });
 for(const name of ['dragover','drop','dragleave'])document.addEventListener(name,e=>{
  const box=e.target.closest('#query-box');
  if(!box||!e.dataTransfer.types.includes('Files'))return;
  e.preventDefault();box.classList.toggle('dropping',name==='dragover');
  if(name!=='drop')return;
  const files=e.dataTransfer.files;
  const transfer=new DataTransfer();transfer.items.add(files[0]);
  $('#drop-shortcut').click();
  let count=40;
  function send(){
   const input=$('#media-upload input[type=file]');
   if(!input){const choice=all('#import-kind input').find(i=>i.value==='Upload file');if(choice&&!choice.checked)choice.click()}
   if(!input&&count-->0)return setTimeout(send,100);
   if(input){input.files=transfer.files;input.dispatchEvent(new Event('change',{bubbles:true}))}
  }setTimeout(send,160);
 });
 attach();
}
"""


def transcript_html(segments, hit=None, playable=True):
    rows = []
    for segment in segments:
        if not playable:
            label = "" if segment["start"] is None else f"{segment['start']:.1f}s · "
            text = html.escape(segment["text"])
            if hit and segment["text"] in hit["text"]:
                text = f"<mark>{text}</mark>"
            rows.append(f"<p>{label}{text}</p>")
            continue
        match = hit and segment["start"] < hit["end"] and segment["end"] > hit["start"]
        rows.append(
            f'<button type="button" class="transcript-row{" match" if match else ""}" '
            f'data-start="{segment["start"]:.3f}" data-end="{segment["end"]:.3f}" '
            f'data-recording-seek="{segment["start"]:.3f}">'
            f"<strong>{int(segment['start']) // 60}:{int(segment['start']) % 60:02}</strong> "
            f"{html.escape(segment['text'])}</button>"
        )
    return '<div class="transcript-scroll">' + "".join(rows) + "</div>"


def timeline_html(chapters, duration, hits=None, bookmarks=(), selected=None):
    if not duration:
        return ""
    bars = []
    position = 0
    for chapter in chapters:
        if chapter["start"] > position:
            bars.append(f'<div style="flex:{chapter["start"] - position}"></div>')
        title = html.escape(
            f"{chapter['title']} ({chapter['start']:.1f}–{chapter['end']:.1f}s)", quote=True
        )
        bars.append(
            f'<button type="button" class="chapter-bar" style="flex:{chapter["end"] - chapter["start"]}" '
            f'aria-label="{title}" title="{title}" data-recording-seek="{chapter["start"]}"></button>'
        )
        position = chapter["end"]
    if duration > position:
        bars.append(f'<div style="flex:{duration - position}"></div>')
    markers = []
    buttons = []
    for label, items, style in [("Match", hits or [], ""), ("Bookmark", bookmarks, "saved")]:
        for i, item in enumerate(items, 1):
            start = item["start"]
            preview = html.escape((item.get("text") or item.get("note") or label)[:180], quote=True)
            current = "true" if item is selected else "false"
            number = item.get("context", {}).get("result_rank", i)
            caption = f"{label} {number} · {int(start) // 60}:{int(start) % 60:02}"
            buttons.append(
                f'<button type="button" class="seek-match {style}" title="{preview}" aria-label="{caption} {preview}" aria-current="{current}" data-recording-seek="{start}">{caption}</button>'
            )
            markers.append(
                f'<span class="{style}{" current" if item is selected else ""}" style="left:{100 * start / duration:.3f}%;width:{100 * (item["end"] - start) / duration:.3f}%"></span>'
            )
    return (
        '<div class="timeline-legend">Chapters · Matches · Saved</div>'
        + '<div class="timeline">'
        + "".join(bars)
        + f'<span class="playhead" data-duration="{duration}"></span></div>'
        + '<div class="moment-track">'
        + "".join(markers)
        + "</div>"
        + "".join(buttons)
    )
