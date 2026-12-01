// Measuring controls before the next visitor action preserves their first-impression placement.
() => {
  const view = {width: innerWidth, height: innerHeight};
  const resolveColor = css => {
    const m = css.match(/^rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?\)$/);
    return m ? [+m[1], +m[2], +m[3], +(m[4] ?? 1)] : null;
  };
  const mix = (fg, bg) => fg.slice(0, 3).map((v, i) => fg[3]*v+(1-fg[3])*bg[i]);
  function surface(el) {
    const layers = [];
    for (let e=el; e; e=e.parentElement) {
      const s = getComputedStyle(e), color = resolveColor(s.backgroundColor);
      if (!color || s.backgroundImage !== 'none' || s.mixBlendMode !== 'normal' || +s.opacity !== 1 || s.filter !== 'none') return null;
      layers.push(color);
      if (color[3]===1) break;
    }
    return layers.reverse().reduce((back,front)=>mix(front,back), [255,255,255]);
  }
  const luminance = c => c.map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
  const contrast = (a,b) => {
    if (!a || !b) return null;
    const y1=luminance(a), y2=luminance(b);
    return +(((Math.max(y1,y2)+.05)/(Math.min(y1,y2)+.05)).toFixed(2));
  };
  const rows = [];
  const selector = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=switch],[role=radio],[role=checkbox],[role=link]';
  for (const e of document.querySelectorAll(selector)) {
    const r=e.getBoundingClientRect(), s=getComputedStyle(e);
    if (!r.width || !r.height || s.visibility==='hidden' || e.closest('[hidden],[aria-hidden=true],[inert]')) continue;
    const box = {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)};
    const onscreen = r.right>0 && r.bottom>0 && r.left<innerWidth && r.top<innerHeight;
    const x=Math.min(innerWidth-1,Math.max(0,(Math.max(0,r.left)+Math.min(innerWidth,r.right))/2));
    const y=Math.min(innerHeight-1,Math.max(0,(Math.max(0,r.top)+Math.min(innerHeight,r.bottom))/2));
    const hit=onscreen ? document.elementFromPoint(x,y) : null;
    const label=(e.getAttribute('aria-label')||Array.from(e.labels||[], l=>l.innerText).join(' ')||e.innerText||e.value||e.title||e.placeholder||'').replace(/\s+/g,' ').trim().slice(0,190);
    const fg=resolveColor(s.color), bg=surface(e), outer=surface(e.parentElement);
    const nearby=e.closest('label,li,fieldset,article,[role=dialog],dialog,section,aside,form')||e.parentElement;
    rows.push({label,tag:e.tagName.toLowerCase(),type:e.type||e.getAttribute('role'),box, onscreen,
      hit_center:hit ? hit===e || e.contains(hit) || hit.control===e || e.control===hit : null,
      text_contrast_flat:contrast(fg&&bg?mix(fg,bg):null,bg), fill_contrast_flat:contrast(bg,outer),
      font_px:parseFloat(s.fontSize), weight:s.fontWeight, background:s.backgroundColor,
      border:s.borderTopColor, opacity:s.opacity,
      checked:e.checked??e.getAttribute('aria-checked'), disabled:e.disabled??false,
      context:(nearby?.innerText||'').replace(/\s+/g,' ').slice(0,300)});
  }
  return {viewport:view,scroll:[scrollX,scrollY],items:rows.slice(0,100),omitted:Math.max(0,rows.length-100)};
}
