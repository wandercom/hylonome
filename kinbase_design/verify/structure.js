() => {
  // Every construct on the page with the slots that belong to it, in document order.
  const describe = e => e.tagName.toLowerCase();
  const controls = e => [...e.querySelectorAll('input,textarea,select,button,img,[role="img"]')].map(describe);
  const roots=[...document.querySelectorAll('[data-kd-construct]')];
  const constructs=roots.map(root => ({
    construct:root.dataset.kdConstruct, state:root.dataset.kdState||null, tag:describe(root),
    slots:[...root.querySelectorAll('[data-kd-slot]')].filter(e => e.closest('[data-kd-construct]')===root)
      .map(e => ({slot:e.dataset.kdSlot, tag:describe(e), contains:controls(e)}))}));
  const orphans=[...document.querySelectorAll('[data-kd-slot]')].filter(e => !e.closest('[data-kd-construct]')).map(e => e.dataset.kdSlot);
  if(!document.body)return {constructs,orphans};

  // Capture the initial layout before the keyboard audit can scroll the page.
  const viewport={width:innerWidth,height:innerHeight};
  const toggles='button,input[type="button"],input[type="checkbox"],input[type="radio"],[role~="button" i],[role~="switch" i],'+
    '[role~="checkbox" i],[role~="radio" i],[role~="tab" i]';
  const action=toggles+',a[href],input:not([type="hidden"]),select,textarea,summary,[role~="link" i],'+
    '[role~="menuitem" i],[role~="slider" i],[role~="combobox" i],[role~="textbox" i]';
  const media='img,svg,canvas,video,audio[controls],iframe,object,embed,[role~="img" i]';
  const result='article,table,ul,ol,output,[role~="article" i],[role~="table" i],[role~="list" i],'+
    '[role~="grid" i],[role~="feed" i],[role~="status" i]';
  const header='header,[role~="banner" i]',nav='nav,[role~="navigation" i]';
  const toolbar='[role~="toolbar" i],[role~="menubar" i],[role~="tablist" i]';
  const unique=new Map();
  for(const e of document.querySelectorAll('[id]')){
    const id=e.getAttribute('id');
    unique.set(id,!unique.has(id));
  }
  // Long rows need a path for every item. Index siblings once per parent.
  const positions=new Map();
  const position=e=>{
    if(!e.parentElement)return '';
    if(!positions.has(e)){
      const types=new Map();
      for(const child of e.parentElement.children){
        if(!types.has(child.tagName))types.set(child.tagName,[]);
        types.get(child.tagName).push(child);
      }
      for(const same of types.values())same.forEach((child,i)=>positions.set(child,same.length>1?':nth-of-type('+(i+1)+')':''));
    }
    return positions.get(e);
  };
  const path=e=>{
    const parts=[];
    for(let p=e;p&&p!==document.body;p=p.parentElement){
      const id=p.getAttribute('id');
      if(id&&unique.get(id)){parts.unshift(describe(p)+'#'+CSS.escape(id));break;}
      parts.unshift(describe(p)+position(p));
    }
    return parts.join(' > ')||'body';
  };
  const item=(e,role,r=e.getBoundingClientRect())=>{
    const implicit=e.matches('a[href]')?'link':e.matches('input')?e.type:describe(e);
    return {element:path(e),role:role||e.getAttribute('role')?.trim().toLowerCase()||implicit,box:[r.x,r.y,r.width,r.height]};
  };

  // Keep content below the fold, but discard hidden or clipped ink. A wrapper's
  // own width says nothing about how much of a line its text occupies.
  const visible=(e,r,{text=false,clip=true}={})=>{
    let {left,right,top,bottom}=r;
    if(clip){left=Math.max(0,left);right=Math.min(innerWidth,right);top=Math.max(0,top);}
    if(!(right>left&&bottom>top)||getComputedStyle(e).visibility!=='visible')return null;
    for(let p=e;p;p=p.parentElement){
      const s=getComputedStyle(p);
      if(s.display==='none'||parseFloat(s.opacity)===0||s.contentVisibility==='hidden')return null;
      if(!clip||(p===e&&!text)||p===document.body||p===document.documentElement||s.display==='contents')continue;
      if(s.overflowX==='visible'&&s.overflowY==='visible')continue;
      const box=p.getBoundingClientRect();
      if(s.overflowX!=='visible'){left=Math.max(left,box.left);right=Math.min(right,box.right);}
      if(s.overflowY!=='visible'){top=Math.max(top,box.top);bottom=Math.min(bottom,box.bottom);}
    }
    return right>left&&bottom>top?{left,right,top,bottom}:null;
  };
  const boxes=new Map();
  const shown=e=>{
    if(!boxes.has(e))boxes.set(e,visible(e,e.getBoundingClientRect()));
    return boxes.get(e);
  };
  const select=selector=>[...document.querySelectorAll(selector)].filter(shown);
  const actions=select(action),pictures=select(media);
  const marks=[...actions,...pictures].map(e=>({e,rect:shown(e)}));
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  for(let node=walker.nextNode();node;node=walker.nextNode()){
    const e=node.parentElement,text=node.textContent;
    if(!text.trim()||e.closest('script,style'))continue;
    const owner=e.closest(action+','+media);
    if(owner&&shown(owner))continue;
    const style=getComputedStyle(e);
    if(/^rgba\(.*, 0\)$/.test(style.webkitTextFillColor||style.color)&&style.textShadow==='none')continue;
    const range=document.createRange();
    range.setStart(node,text.length-text.trimStart().length);
    range.setEnd(node,text.trimEnd().length);
    for(const line of range.getClientRects()){
      const rect=visible(e,line,{text:true});
      if(rect)marks.push({e,rect,line});
    }
  }

  // A region or a label strip can have visible children but no box of its own
  // (display: contents). Index those ancestors once for the grouping below.
  const occupied=new Set(),prose=new Set();
  for(const {e,line} of marks){
    for(let p=e;p&&!occupied.has(p);p=p.parentElement)occupied.add(p);
    if(line&&!e.closest('label,legend'))for(let p=e;p&&!prose.has(p);p=p.parentElement)prose.add(p);
  }
  const regions=[...document.querySelectorAll('main,[role~="main" i]')];
  const main=regions.find(e=>occupied.has(e))||regions.find(shown)||document.body;
  const bands=new Map();
  for(const e of document.querySelectorAll(header))bands.set(e,e.matches('header')?'header':'banner');
  for(const e of document.querySelectorAll(nav))bands.set(e,'navigation');
  for(const e of document.querySelectorAll(toolbar))bands.set(e,'toolbar');
  const title=[...document.querySelectorAll('h1,hgroup,[role~="heading" i][aria-level="1"]')]
    .find(e=>occupied.has(e)&&!e.closest(header+','+nav+','+toolbar));
  if(title){
    // Look through title-only wrappers for the row with the tools. Stop
    // before including the body copy, a result or the main region itself.
    let block=title;
    for(let row=title.parentElement;row&&row!==document.body&&!row.contains(main);row=row.parentElement){
      if(row.querySelector(result))break;
      const others=marks.filter(m=>row.contains(m.e)&&!title.contains(m.e));
      if(others.some(m=>m.line&&!m.e.closest(nav+','+toolbar)))break;
      if(!shown(row))continue;
      block=row;
      if(others.length)break;
    }
    bands.set(block,'title');
  }

  // Count the common ancestors of unmarked controls. Multiple rows can
  // belong to one toolbar, but a block with its own prose is not a toolbar.
  const groups=new Map();
  for(const e of actions){
    if(e.closest(header+','+nav+','+toolbar)||!e.matches(toggles))continue;
    for(let p=e.parentElement;p&&p!==main&&p!==document.body;p=p.parentElement)
      if(p.childElementCount>1)groups.set(p,(groups.get(p)||0)+1);
  }
  for(const [group,count] of groups){
    if(count<2||bands.has(group)||group.contains(main)||prose.has(group)||group.querySelector(result))continue;
    if([...group.children].every(c=>!occupied.has(c)||c.matches('label,legend,'+action)||c.querySelector(action)))
      bands.set(group,'toolbar');
  }
  // A neighbouring strip that repeats the controls' names is still labelling
  // the tools. Do not discard an unrelated paragraph just because it follows.
  const normalize=text=>text.normalize().toLowerCase().replace(/[^\p{L}\p{N}\p{M}]/gu,'');
  const referenced=e=>(e.getAttribute('aria-labelledby')||'').split(/\s+/).map(id=>document.getElementById(id)?.textContent);
  const name=e=>referenced(e).join('')||e.getAttribute('aria-label')||[...e.labels||[]].map(l=>l.textContent).join('')||
    e.textContent||e.getAttribute('title');
  const neighbours=group=>['previousElementSibling','nextElementSibling'].map(side=>{
    let strip=group[side];
    while(strip&&!occupied.has(strip))strip=strip[side];
    return strip;
  }).filter(strip=>strip&&!strip.matches(action+','+media)&&!strip.querySelector(action+','+media));
  for(const [group,role] of bands){
    if(role!=='toolbar')continue;
    const items=[...group.querySelectorAll(action)].filter(shown);
    if(!items.length)continue;
    const names=normalize(items.map(name).join(''));
    for(const strip of neighbours(group)){
      if(bands.has(strip))continue;
      const labels=normalize(strip.textContent);
      if(labels&&(labels===names||labels===normalize(group.textContent)))bands.set(strip,'labels');
    }
  }

  // A clipped control still takes up space in its row. Keep the whole target,
  // including a checkbox's clickable label, even past the edge of the viewport.
  const laidOut=e=>visible(e,e.getBoundingClientRect(),{clip:false});
  const switches='input[type="checkbox"],input[type="radio"]';
  const choices=toggles+',a[href],[role~="link" i],input[type="submit"],input[type="reset"],input[type="image"]';
  const targets=new Map();
  for(const control of document.body.querySelectorAll(choices)){
    const associated=control.closest('label')?.control;
    if(associated&&associated!==control&&associated.matches(switches))continue;
    const labels=control.matches(switches)?[...control.labels||[]].filter(laidOut):[];
    // An external label strip names the inputs without moving their boxes.
    const local=labels.find(e=>e.contains(control))||labels.find(e=>e.parentElement===control.parentElement);
    const target=local||(laidOut(control)?control:labels[0]);
    if(!target||target.parentElement?.closest(choices))continue;
    targets.set(target,{target,control,labels});
  }
  // Assign each target to its nearest shared box. Single-control wrappers
  // disappear, but neighbouring toolbars never become one larger row.
  const counts=new Map(),rows=new Map();
  for(const e of targets.keys()){
    for(let p=e.parentElement;p&&p!==document.documentElement;p=p.parentElement)
      counts.set(p,(counts.get(p)||0)+1);
  }
  for(const member of targets.values()){
    let group=member.target.parentElement;
    while(group&&((counts.get(group)||0)<2||getComputedStyle(group).display==='contents'))group=group.parentElement;
    if(!group)continue;
    if(!rows.has(group))rows.set(group,[]);
    rows.get(group).push(member);
  }
  const state=e=>{
    if(e.matches(switches))return e.indeterminate?'mixed':e.checked?'on':'off';
    for(const attr of ['aria-checked','aria-pressed','aria-selected']){
      const value=e.getAttribute(attr)?.trim().toLowerCase();
      if(value==='true'||value==='false')return value==='true'?'on':'off';
      if(value==='mixed')return value;
    }
    return null;
  };
  const textOf=e=>(e.innerText||'').trim().replace(/\s+/g,' ');
  const caption=e=>referenced(e).join(' ').trim()||e.getAttribute('aria-label')?.trim()||e.getAttribute('title')?.trim()||'';
  const controlRows=[];
  for(const [group,members] of rows){
    const orientation=group.getAttribute('aria-orientation')?.trim().toLowerCase();
    if(members.length<2||!shown(group)||orientation==='vertical')continue;
    const s=getComputedStyle(group),flex=s.display.endsWith('flex'),horizontal=s.writingMode.startsWith('horizontal');
    if(flex&&s.flexDirection.startsWith('row')!==horizontal)continue;
    if(prose.has(group)&&!group.matches(toolbar+','+nav+',[role~="group" i]'))continue;
    // A grid with a prescribed number of columns places controls in tracks
    // by design. Auto-fit and auto-fill can break a row as space changes.
    const grid=s.display.endsWith('grid')&&orientation!=='horizontal'&&
      !/auto-(fit|fill)/.test(group.computedStyleMap?.().get('grid-template-columns'));
    const items=members.map(({target,control,labels})=>{
      const value=control.matches('input[type="button"],input[type="reset"],input[type="submit"]')?control.value:'';
      const label=textOf(target)||labels.map(textOf).join(' ').trim()||value?.trim()||
        control.getAttribute('alt')?.trim()||caption(control)||caption(target);
      const role=target===control?null:control.getAttribute('role')?.trim().toLowerCase()||control.type;
      const choice=item(target,role);
      if(target!==control)choice.control=path(control);
      return {...choice,label,state:state(control)};
    });
    const names=normalize(items.map(i=>i.label).join(''));
    const labelRows=[];
    for(let p=group;p&&counts.get(p)===members.length;p=p.parentElement){
      for(const e of neighbours(p)){
        const text=textOf(e);
        if(bands.get(e)==='labels'||names&&normalize(text)===names)
          labelRows.push({...item(e,'labels'),text,labels:[...e.children].filter(laidOut).map(textOf)});
      }
    }
    const r=group.getBoundingClientRect(),border=parseFloat(s.borderLeftWidth)+parseFloat(s.borderRightWidth);
    // clientWidth is rounded (and zero on inline boxes). Retain subpixel edges.
    const scrollbar=group.clientWidth&&group.offsetWidth?Math.max(0,group.offsetWidth-group.clientWidth-border):0;
    const rtl=horizontal?s.direction==='rtl':s.writingMode.endsWith('-rl');
    controlRows.push({...item(group),label:caption(group),items,label_rows:labelRows,
      from_right:rtl!==(flex&&s.flexDirection.endsWith('reverse')),wrap_reverse:flex&&s.flexWrap==='wrap-reverse',
      layout:flex?'flex':grid?'grid':'flow',inner_left:r.left+group.clientLeft,
      available_width:Math.max(0,r.width-border-scrollbar),scroll_width:group.scrollWidth,overflow_x:s.overflowX});
  }

  const excluded=e=>{
    for(let p=e;p;p=p.parentElement)if(bands.has(p))return true;
    return false;
  };
  let content=null;
  for(const {e,line} of marks){
    if(!main.contains(e)||excluded(e))continue;
    let block=e;
    while((line||e.matches('a[href]'))&&block!==main&&['inline','contents'].includes(getComputedStyle(block).display))
      block=block.parentElement;
    if(block===main&&!line)block=e;
    const r=line&&(block===main||!shown(block))?line:block.getBoundingClientRect();
    if(r.height>0&&(!content||r.top<content.box[1]))content=item(block,null,r);
  }
  const leading=[];
  for(const [e,role] of bands){
    const r=shown(e);
    if(!r||r.top>=innerHeight||(content&&r.top>content.box[1]))continue;
    if(role==='toolbar'&&bands.get(e.parentElement)==='toolbar')continue;
    const band=item(e,role);
    if(['header','banner','title'].includes(role)){
      const bottom=Math.min(r.bottom,innerHeight);
      band.bounds=[r.left,r.top,r.right,bottom];
      band.spans=marks.filter(m=>e.contains(m.e)&&m.rect.bottom>r.top&&m.rect.top<bottom)
        .map(({rect})=>[Math.max(rect.left,r.left),Math.min(rect.right,r.right)]).filter(([a,b])=>b>a);
    }
    leading.push(band);
  }
  leading.sort((a,b)=>a.box[1]-b.box[1]);
  // A long list below the fold need not be copied into every width's report.
  // If nothing of a kind is on screen, retain where it first appears.
  const initial=elements=>{
    const here=elements.filter(e=>shown(e).top<innerHeight);
    if(!here.length&&elements.length)here.push(elements.reduce((a,b)=>shown(a).top<=shown(b).top?a:b));
    return here.map(e=>item(e));
  };
  const results=select(result).filter(e=>main.contains(e)&&!excluded(e));
  const firstView={viewport,bands:leading,content,results:initial(results),actions:initial(actions)};
  return {constructs, orphans, firstView, controlRows};
}
