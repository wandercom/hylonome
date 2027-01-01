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
  const path=e=>{
    const parts=[];
    for(let p=e;p&&p!==document.body;p=p.parentElement){
      const id=p.getAttribute('id');
      if(id&&unique.get(id)){parts.unshift(describe(p)+'#'+CSS.escape(id));break;}
      const same=p.parentElement?[...p.parentElement.children].filter(c=>c.tagName===p.tagName):[];
      parts.unshift(describe(p)+(same.length>1?':nth-of-type('+(same.indexOf(p)+1)+')':''));
    }
    return parts.join(' > ')||'body';
  };
  const item=(e,role,r=e.getBoundingClientRect())=>{
    const implicit=e.matches('a[href]')?'link':e.matches('input')?e.type:describe(e);
    return {element:path(e),role:role||e.getAttribute('role')?.trim().toLowerCase()||implicit,box:[r.x,r.y,r.width,r.height]};
  };

  // Keep content below the fold, but discard hidden or clipped ink. A wrapper's
  // own width says nothing about how much of a line its text occupies.
  const visible=(e,r,text=false)=>{
    let left=Math.max(0,r.left),right=Math.min(innerWidth,r.right),top=Math.max(0,r.top),bottom=r.bottom;
    if(!(right>left&&bottom>top)||getComputedStyle(e).visibility!=='visible')return null;
    for(let p=e;p;p=p.parentElement){
      const s=getComputedStyle(p);
      if(s.display==='none'||parseFloat(s.opacity)===0||s.contentVisibility==='hidden')return null;
      if((p===e&&!text)||p===document.body||p===document.documentElement||s.display==='contents')continue;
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
      const rect=visible(e,line,true);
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
  const labelledBy=e=>(e.getAttribute('aria-labelledby')||'').split(/\s+/).map(id=>document.getElementById(id)?.textContent);
  const name=e=>labelledBy(e).join('')||e.getAttribute('aria-label')||[...e.labels||[]].map(l=>l.textContent).join('')||
    e.textContent||e.getAttribute('title');
  const labelStrips=(group,names)=>{
    const strips=[];
    for(const side of ['previousElementSibling','nextElementSibling']){
      let strip=group[side];
      while(strip&&!occupied.has(strip))strip=strip[side];
      if(!strip||(bands.has(strip)&&bands.get(strip)!=='labels')||strip.matches(action+','+media)||strip.querySelector(action+','+media))continue;
      const labels=normalize(strip.textContent);
      if(labels&&(labels===names||labels===normalize(group.textContent)))strips.push(strip);
    }
    return strips;
  };
  for(const [group,role] of bands){
    if(role!=='toolbar')continue;
    const items=[...group.querySelectorAll(action)].filter(shown);
    if(!items.length)continue;
    for(const strip of labelStrips(group,normalize(items.map(name).join(''))))bands.set(strip,'labels');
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
  // A control can be laid out entirely past a clipped edge. Keep its original
  // box for row geometry without counting it as visible ink above.
  const laidOut=e=>{
    const r=e.getBoundingClientRect();
    return r.width>0&&r.height>0&&e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
  };
  const rowControl=toggles+',a[href],[role~="link" i],input[type="submit"],input[type="reset"],input[type="image"]';
  const checkable='input[type="checkbox"],input[type="radio"]';
  const choices=new Map();
  for(const e of document.querySelectorAll(rowControl)){
    // A switch's label is often the flex item and the input just its indicator.
    const input=e.closest('label')?.control;
    if(input&&input!==e&&input.matches(rowControl)&&(e.matches('label')||e.matches(toggles)))continue;
    const labels=e.matches(checkable)?[...e.labels||[]].filter(laidOut):[];
    const box=labels.find(l=>l.contains(e))||labels[0]||e;
    if(laidOut(box))choices.set(box,e);
  }
  // Assign a choice only to its innermost shared layout container. Look
  // through single-control wrappers and boxless display:contents elements.
  const counts=new Map(),peers=new Map();
  for(const box of choices.keys()){
    for(let p=box.parentElement;p&&p!==document.documentElement;p=p.parentElement)
      counts.set(p,(counts.get(p)||0)+1);
  }
  for(const [box,control] of choices){
    let child=box;
    for(let p=box.parentElement;p&&p!==document.documentElement;p=p.parentElement){
      if(getComputedStyle(p).display==='contents')continue;
      if(counts.get(p)===1){child=p;continue;}
      const style=getComputedStyle(child);
      if(['absolute','fixed'].includes(style.position))break;
      if(!peers.has(p))peers.set(p,[]);
      peers.get(p).push({box,control,child,style});
      break;
    }
  }
  const clean=text=>(text||'').trim().replace(/\s+/g,' ');
  const pixels=value=>parseFloat(value)||0;
  const ariaName=e=>clean(labelledBy(e).join(' '))||clean(e.getAttribute('aria-label'));
  const checked=e=>{
    if(e.matches(checkable))return e.indeterminate?'mixed':e.checked;
    const state=clean(e.getAttribute('aria-checked')||e.getAttribute('aria-pressed')||e.getAttribute('aria-selected')).toLowerCase();
    if(state==='true'||state==='false')return state==='true';
    return state==='mixed'?state:null;
  };
  const choice=({box,control,child,style})=>{
    const entry=item(control,null,box.getBoundingClientRect());
    if(box!==control){
      entry.control=entry.element;
      entry.element=path(box);
    }
    const value=control.matches('input[type="button"],input[type="submit"],input[type="reset"]')?control.value:'';
    const text=clean(box.innerText)||clean(value)||clean(control.getAttribute('alt'));
    entry.name=ariaName(control)||ariaName(box)||text||clean(name(control));
    if(text&&text!==entry.name)entry.text=text;
    entry.checked=checked(control);
    entry.outer_width=child.getBoundingClientRect().width+pixels(style.marginLeft)+pixels(style.marginRight);
    return entry;
  };
  const rowEdges=(group,s,[x,,width])=>{
    const start=pixels(s.borderLeftWidth),end=pixels(s.borderRightWidth);
    // clientWidth rounds to an integer. Subtract just the reserved gutters
    // from the fractional border box, including any gutter on the left.
    const gutter=s.display==='inline'?0:Math.max(0,(group.offsetWidth||0)-group.clientWidth-start-end);
    const portLeft=x+(gutter?group.clientLeft:start);
    const portRight=portLeft+Math.max(0,width-start-end-gutter);
    const left=portLeft+pixels(s.paddingLeft),right=portRight-pixels(s.paddingRight);
    const clip=s.overflowX==='clip'?(s.overflowClipMargin||'').split(' '):[];
    const margin=pixels(clip.at(-1));
    const [clipLeft,clipRight]=clip.includes('content-box')?[left,right]:
      clip.includes('border-box')?[x,x+width]:[portLeft,portRight];
    return {inner_left:left,inner_width:Math.max(0,right-left),clip_left:clipLeft-margin,clip_right:clipRight+margin};
  };
  const fullWidth=({child,style},inner)=>{
    if(child.getBoundingClientRect().width<inner)return false;
    // A shorter basis can grow to fill its own line. Typed OM retains the
    // percentage that distinguishes an authored stack from that used width.
    const sizes=child.computedStyleMap();
    const basis=style.flexBasis==='auto'?String(sizes.get('width')):style.flexBasis;
    return [basis,String(sizes.get('min-width'))].some(value=>value==='100%'||value==='stretch');
  };
  const inlineFlow=(group,members,s)=>{
    const range=document.createRange();
    let spacing=0,space;
    let wrap=s.textWrapMode!=='nowrap'&&!group.querySelector(':scope > br');
    for(let i=1;i<members.length;i++){
      range.setStartAfter(members[i-1].child);
      range.setEndBefore(members[i].child);
      const text=range.toString();
      if(!text||text.trim())continue;
      if(text.includes('\n')&&s.whiteSpaceCollapse!=='collapse')wrap=false;
      if(['preserve','break-spaces'].includes(s.whiteSpaceCollapse)){
        for(const rect of range.getClientRects())spacing+=rect.width;
        continue;
      }
      // The browser discards a collapsed space at a soft break. Measure
      // its advance in the parent's font without changing the inspected DOM.
      if(space===undefined){
        const context=document.createElement('canvas').getContext('2d');
        context.font=s.font||`${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
        space=context.measureText(' ').width+pixels(s.letterSpacing)+pixels(s.wordSpacing);
      }
      spacing+=space;
    }
    return {inline_spacing:spacing,can_wrap:wrap};
  };
  const rows=[];
  for(const [group,members] of peers){
    if(members.length<2)continue;
    const s=getComputedStyle(group),flex=['flex','inline-flex'].includes(s.display),grid=['grid','inline-grid'].includes(s.display);
    if(flex&&s.flexDirection.startsWith('column'))continue;
    if(!flex&&!grid&&(prose.has(group)||members.some(m=>!m.style.display.startsWith('inline'))))continue;
    const row=item(group,bands.get(group));
    const edges=rowEdges(group,s,row.box);
    if(flex&&s.flexWrap!=='nowrap'&&members.every(m=>fullWidth(m,edges.inner_width)))continue;
    const flow=flex||grid?{can_wrap:flex&&s.flexWrap!=='nowrap'}:inlineFlow(group,members,s);
    const gap=flex||grid?pixels(s.columnGap)*(s.columnGap.endsWith('%')?edges.inner_width/100:1):0;
    if(flex||grid)members.sort((a,b)=>a.style.order-b.style.order);
    const items=members.map(choice);
    const owner=group.closest(toolbar)||group;
    const legend=group.matches('fieldset')&&group.querySelector(':scope > legend');
    row.name=ariaName(group)||ariaName(owner)||clean(legend?.innerText)||clean(group.getAttribute('title'))||row.element;
    const names=normalize(items.map(i=>i.name).join(''));
    const strips=labelStrips(group,names);
    if(owner!==group)strips.push(...labelStrips(owner,names));
    rows.push({...row,...edges,...flow,items,labels:strips.map(e=>({...item(e,'labels'),text:clean(e.innerText)})),
      scroll_width:group.scrollWidth,overflow_x:s.overflowX,gap});
  }
  const firstView={viewport,bands:leading,content,results:initial(results),actions:initial(actions),rows};
  return {constructs, orphans, firstView};
}
