"""Safe HTML rendering and synchronized transcript/timeline behavior."""

import html

HEADER = """
<header class="moment-head">
 <div><h1>Find the Moment</h1>
 <p>Search speech and sounds. Play the exact clip.</p></div>
 <svg viewBox="0 0 300 74" aria-hidden="true" fill="none" stroke-linecap="round">
 <path stroke="#4b817e" stroke-width="3" d="M4 34v6m8-12v18m8-15v12m8-22v32m8-41v50m8-40v30m8-24v18m8-13v8m8-10v12m8-18v24m8-33v42m8-52v62m8-46v30m8-25v20m8-16v12m8-10v8"/>
 <rect x="132" width="79" height="74" fill="#194948" rx="10"/>
 <path stroke="#70e6c4" stroke-width="4" d="M140 29v16m8-24v32m8-40v48m8-52v56m8-43v30m8-26v22m8-29v36m8-25v14m8-11v8"/>
 <path stroke="#4b817e" stroke-width="3" d="M220 30v14m8-20v26m8-33v40m8-46v52m8-39v26m8-22v18m8-15v12m8-21v30m8-24v18m8-13v8"/>
 </svg>
</header>
"""

CSS = """
.timeline{position:relative}.timeline .playhead{position:absolute;height:32px;top:-4px;left:0;border-left:3px solid #f43f5e;pointer-events:none}
.seek-match[aria-current="true"]{outline:3px solid var(--body-text-color)}
.seek-match.saved{background:#99f6e4}
.moment-track{height:14px;position:relative}.moment-track span{position:absolute;height:6px;background:#e69b32;border-radius:3px}
.moment-track span.saved{top:7px;background:#0d9488}
.transcript-row:focus-visible,.seek-match:focus-visible,.chapter-bar:focus-visible{outline:3px solid #14b8a6}

.source-card,.result-card{border:1px solid var(--border-color-primary);border-radius:16px;padding:16px;background:var(--block-background-fill);gap:10px}
.source-card h3,.result-card h3{margin:4px 0;font-size:17px;overflow-wrap:anywhere}
.result-card.first{border-left:4px solid #0d9488}

.gradio-container{width:100%!important;max-width:1060px!important;min-width:0!important;margin:auto;padding:22px 28px 40px!important}
main.app{width:100%!important;min-width:0!important;padding:0!important;max-width:100%!important}
#moment-banner .html-container{padding:0!important}
body,.gradio-container{background:var(--body-background-fill)}
.moment-head{background:#102f33;display:flex;align-items:center;justify-content:space-between;gap:20px;border-radius:20px;padding:25px 30px}
.moment-head h1{font-size:clamp(25px,4vw,36px)!important;color:#fff!important;letter-spacing:-.045em;line-height:1.15;margin:0!important;font-weight:720}
.moment-head p{font-size:15px;color:#c3dfdb!important;margin:7px 0 0!important}
.moment-head svg{width:32%;max-width:300px}
.tab-nav{gap:6px;padding-bottom:6px;border-bottom:1px solid var(--border-color-primary)}
.tab-nav button{padding:9px 16px;border-radius:10px;font-weight:600;border:0}
.tab-nav button.selected{color:var(--body-text-color);background:var(--background-fill-secondary)}
.tabitem{border:0!important;padding:12px 0!important;background:transparent}
#search-panel{gap:12px;border:1px solid var(--border-color-primary);border-radius:16px;padding:18px;background:var(--block-background-fill)}
#search-panel span[data-testid="block-info"]{color:var(--body-text-color)!important}
#moment-query textarea{border:1px solid #94a9b8!important;border-radius:10px!important}
#moment-query textarea:focus{border-color:#08796e!important;box-shadow:0 0 0 2px #14b8a633!important}
#example-panel a{color:#08796e!important}
.dark #example-panel a{color:#70e6c4!important}
#example-panel p,.moment-card div{color:var(--body-text-color)!important}
#moment-query textarea{font-size:17px!important;line-height:1.45!important;padding:14px 16px!important}
#find-button{background:#08796e;color:white;font-weight:650;min-height:52px;border:none}
#find-button:hover{background:#056159}
#example-panel{padding:20px 22px;border-radius:16px;background:var(--background-fill-secondary);gap:11px}
#example-panel h3{font-size:15px;margin:0}
#example-panel p{font-size:12px;color:var(--body-text-color-subdued)}
.example-button{font-weight:550!important;background:var(--block-background-fill)!important;border:1px solid var(--border-color-primary)!important;box-shadow:none!important;padding:13px!important}
.example-button:hover{border-color:#0d9488!important;color:var(--link-text-color)!important}
#search-status p{font-size:14px;font-weight:550}
.moment-card{border-left:3px solid #14b8a6;padding:2px 17px;line-height:1.65}
.moment-card h3{font-size:17px;line-height:1.35;margin:0 0 6px}
.moment-card div{font-size:13px;font-variant-numeric:tabular-nums;color:var(--body-text-color-subdued)}
.moment-card p{max-height:245px;overflow:auto;margin-top:12px}
@media(max-width:650px){
div.gradio-container{padding:12px!important}
#moment-query{min-width:100%!important}#moment-query textarea{font-size:16px!important}
#search-panel{padding:12px}#search-panel .form{flex-direction:column!important}
#search-panel .form>div{width:100%!important;min-width:0!important}
#search-panel fieldset{min-width:0!important}
.tab-nav{flex-wrap:wrap!important;gap:1px}.moment-head{padding:22px 18px}.moment-head svg{display:none}
.moment-head p{font-size:13px}.tab-nav button{font-size:13px;padding:7px 6px}
#example-panel{padding:14px}.example-button{min-width:100%!important}#find-button{min-height:44px}}

.transcript-scroll{max-height:420px;overflow:auto;line-height:1.6}
.transcript-row{display:block;width:100%;text-align:left;border:0;background:transparent;padding:7px;border-radius:6px;cursor:pointer;color:inherit}
.transcript-row.active{background:#dbeafe;color:#172554}
.transcript-row.match{border-left:4px solid #f59e0b}
.chapter-bar{height:24px;border-radius:5px;background:#2563eb;border:0;cursor:pointer;min-width:2px}
.timeline{display:flex;gap:2px;width:100%;margin:10px 0}
.timeline-legend{font-size:12px;color:var(--body-text-color-subdued)}
.seek-match{background:#f59e0b;color:#111;padding:5px;border-radius:6px;margin:3px;border:0;cursor:pointer}
"""

JS = """() => {
  if(window.__momentSync) return;
  window.__momentSync=true;
  let lastActive=null;
  const bound=new WeakSet();
  // Gradio's waveform player can live inside an open shadow root.
  function players(selector='#clip-player,#clip-video,#result-video,#result-audio,#recording-player'){
    const media=[];
    for(const box of document.querySelectorAll(selector)){
      const add=root=>root.querySelectorAll('audio,video').forEach(player=>media.push({box,player}));
      add(box);
      box.querySelectorAll('*').forEach(child=>{if(child.shadowRoot)add(child.shadowRoot)});
    }
    return media;
  }
  window.momentPlayer=selector=>{
    const entries=players(selector);
    return entries.find(e=>e.player.currentSrc && e.player.readyState) || entries.find(e=>e.player.src);
  };
  function attach(){
    players().forEach(({box,player})=>{
      if(bound.has(player))return;bound.add(player);
      player.addEventListener('play',()=>{
        players().forEach(({player:other})=>{
          if(other!==player)other.pause();
        });
      });
      player.addEventListener('timeupdate',()=>{
        const offset=box.id!=='recording-player' ? Number(document.querySelector('#playback-offset')?.dataset.offset||0) : 0;
        const seconds=player.currentTime+offset;
        const cursor=document.querySelector('.playhead');
        if(cursor)cursor.style.left=Math.min(100,100*seconds/Number(cursor.dataset.duration))+'%';
        let active=null;
        document.querySelectorAll('.transcript-row').forEach(row=>{
          const yes=seconds>=Number(row.dataset.start)&&seconds<Number(row.dataset.end);
          row.classList.toggle('active',yes);if(yes)active=row;
        });
        if(active&&active!==lastActive){
          const box=active.closest('.transcript-scroll');
          if(box)box.scrollTop=Math.max(0,active.offsetTop-box.offsetTop-box.clientHeight/3);
          lastActive=active;
        }
      });
    });
  }
  document.addEventListener('click',event=>{
    const button=event.target.closest('[data-recording-seek]');
    if(!button)return;
    attach();
    const audio=window.momentPlayer('#recording-player')?.player;
    if(!audio)return;
    const seek=Number(button.dataset.recordingSeek);
    if(button.matches('.seek-match')){
      document.querySelectorAll('.seek-match').forEach(b=>b.setAttribute('aria-current',String(b===button)));
    }
    const go=()=>{audio.currentTime=seek;audio.play().catch(()=>{});};
    if(audio.readyState)go();else audio.addEventListener('loadedmetadata',go,{once:true});
  });
  new MutationObserver(attach).observe(document.body,{childList:true,subtree:true});
  attach();
}"""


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
            f"<strong>{segment['start'] / 60:.2f} min</strong> "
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
                f'<span class="{style}" style="left:{100 * start / duration:.3f}%;width:{100 * (item["end"] - start) / duration:.3f}%"></span>'
            )
    return (
        '<div class="timeline-legend">Chapters · amber matches · teal bookmarks</div>'
        + '<div class="timeline">'
        + "".join(bars)
        + f'<span class="playhead" data-duration="{duration}"></span></div>'
        + '<div class="moment-track">'
        + "".join(markers)
        + "</div>"
        + "".join(buttons)
    )
