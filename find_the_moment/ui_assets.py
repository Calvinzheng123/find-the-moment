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
.timeline-legend{font-size:12px;color:#64748b}
.seek-match{background:#f59e0b;color:#111;padding:5px;border-radius:6px;margin:3px;border:0;cursor:pointer}
"""

JS = """() => {
  if(window.__momentSync) return;
  window.__momentSync=true;
  let lastActive=null;
  const bound=new WeakSet();
  const clipPlayers='#clip-player audio, #clip-video video';
  const syncedPlayers='#recording-player audio, '+clipPlayers;
  const players=syncedPlayers+', #result-video video, #result-audio audio';
  function attach(){
    document.querySelectorAll(players).forEach(player=>{
      if(bound.has(player))return;bound.add(player);
      player.addEventListener('play',()=>{
        document.querySelectorAll(players).forEach(other=>{
          if(other!==player)other.pause();
        });
      });
      if(!player.matches(syncedPlayers))return;
      player.addEventListener('timeupdate',()=>{
        const offset=player.matches(clipPlayers) ? Number(document.querySelector('#playback-offset')?.dataset.offset||0) : 0;
        const seconds=player.currentTime+offset;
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
    const audio=document.querySelector('#recording-player audio');
    if(!audio)return;
    const seek=Number(button.dataset.recordingSeek);
    const go=()=>{audio.currentTime=seek;audio.play().catch(()=>{});};
    if(audio.readyState)go();else audio.addEventListener('loadedmetadata',go,{once:true});
  });
  new MutationObserver(attach).observe(document.body,{childList:true,subtree:true});
  attach();
}"""


def transcript_html(segments, hit=None):
    rows = []
    for segment in segments:
        match = hit and segment["start"] < hit["end"] and segment["end"] > hit["start"]
        rows.append(
            f'<button type="button" class="transcript-row{" match" if match else ""}" '
            f'data-start="{segment["start"]:.3f}" data-end="{segment["end"]:.3f}" '
            f'data-recording-seek="{segment["start"]:.3f}">'
            f"<strong>{segment['start'] / 60:.2f} min</strong> "
            f"{html.escape(segment['text'])}</button>"
        )
    return '<div class="transcript-scroll">' + "".join(rows) + "</div>"


def timeline_html(chapters, duration, hits=None):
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
            f'title="{title}" data-recording-seek="{chapter["start"]}"></button>'
        )
        position = chapter["end"]
    if duration > position:
        bars.append(f'<div style="flex:{duration - position}"></div>')
    matches = "".join(
        f'<button type="button" class="seek-match" data-recording-seek="{p["start"]}">'
        f"Match {i + 1}: {p['start']:.1f}s</button>"
        for i, p in enumerate(hits or [])
    )
    return (
        '<div class="timeline-legend">Topic timeline · click a blue section to seek the full recording</div>'
        '<div class="timeline">' + "".join(bars) + "</div>" + matches
    )
