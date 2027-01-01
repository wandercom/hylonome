(all,{identity,visible,visibleLines,context,column})=>{
  const result={words:[],labelPairs:[]},groups=new Map(),widths=new Map();
  const contentWidth=e=>{const s=getComputedStyle(e);return Math.max(0,e.getBoundingClientRect().width-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)-parseFloat(s.borderLeftWidth)-parseFloat(s.borderRightWidth));};
  const block=e=>{while(e.parentElement&&['inline','contents'].includes(getComputedStyle(e).display))e=e.parentElement;return e;};
  const renderedText=(node,anonymous)=>{
    const e=node.parentElement,style=getComputedStyle(e);
    if(!anonymous&&style.display!=='contents')return visible(e);
    // Visibility is inherited, but a contents slot can restore it under a hidden parent.
    if(style.visibility!=='visible')return false;
    for(let p=e;p;p=p.parentElement){
      const s=getComputedStyle(p);
      if(s.display==='none'||parseFloat(s.opacity)===0)return false;
    }
    // Keep laid-out text for the smallest viewport, even when all its lines are clipped.
    const range=document.createRange();range.selectNodeContents(node);
    return [...range.getClientRects()].some(r=>r.width>0&&r.height>0);
  };
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT);
  let order=-1,item=null;
  for(let node=walker.nextNode();node;node=walker.nextNode()){
    if(node.nodeType===Node.ELEMENT_NODE){
      // Even an empty box ends an anonymous item. Boxless slots share its text flow.
      if(item&&node.getClientRects().length)item=null;
      continue;
    }
    order++;
    const e=node.parentElement;if(e.closest('script,style'))continue;
    const owner=block(e),anonymous=['grid','inline-grid','flex','inline-flex'].includes(getComputedStyle(owner).display);
    if(anonymous){
      if(item?.owner!==owner){
        if(!owner.getClientRects().length)continue;
        item={owner,nodes:[]};
      }
      // Hidden text can still take up space in the same item as visible text.
      item.nodes.push(node);
    }
    const flow=anonymous?item:owner;
    let group=groups.get(flow);
    if(!renderedText(node,anonymous)){
      // Collapsed whitespace within the item still separates words.
      if(anonymous&&group&&node.textContent)group.text+=' ';
      continue;
    }
    const slot=e.closest('[data-kd-slot]'),source=slot&&owner.contains(slot)?slot:owner;
    if(!group){
      group={owner,text:'',parts:[],last:order-1};groups.set(flow,group);
    }
    if(!anonymous&&group.last!==order-1)group.text+=' ';
    group.parts.push({node,order,source,start:group.text.length,end:group.text.length+node.textContent.length});
    group.text+=node.textContent;group.last=order;
  }
  // Use one box per anonymous item. Mark the other text positions so each node
  // goes back to its original slot before reading line ranges.
  const replacements=new Map(),columns=new Map();
  const textStyles=['fontFamily','fontSize','fontStyle','fontWeight','fontStretch','fontVariant','lineHeight',
    'letterSpacing','wordSpacing','textTransform','whiteSpace','wordBreak','overflowWrap'];
  for(const [flow,group] of groups){
    if(flow===group.owner)continue;
    const box=document.createElement('span');box.style.all='unset';group.box=box;
    for(const node of flow.nodes){
      // Keep each slot's text metrics when the item's width depends on its content.
      const span=box.appendChild(document.createElement('span')),s=getComputedStyle(node.parentElement);
      span.style.all='unset';
      for(const key of textStyles)span.style[key]=s[key];
      span.textContent=node.textContent;
      replacements.set(node===group.parts[0].node?box:document.createComment(''),node);
    }
  }
  try{
    for(const [replacement,node] of replacements)node.replaceWith(replacement);
    // A real column can itself be beside an anonymous item.
    for(const group of groups.values()){
      if(group.box)group.blockWidth=contentWidth(group.box);
      for(const part of group.parts){
        const source=group.box?.firstElementChild??part.source;
        if(!columns.has(source))columns.set(source,column(source,true).columnWidth);
        part.availableWidth=columns.get(source);
      }
    }
  }finally{
    for(const [replacement,node] of replacements)if(replacement.parentNode)replacement.replaceWith(node);
  }
  for(const group of groups.values()){
    const owner=group.owner,blockWidth=group.blockWidth??contentWidth(owner);
    for(const match of group.text.matchAll(/[\p{L}\p{N}][\p{L}\p{N}\p{M}]*/gu)){
      const start=match.index,end=start+match[0].length,parts=group.parts.filter(p=>p.end>start&&p.start<end);
      if(!parts.length)continue;
      const range=document.createRange();range.setStart(parts[0].node,start-parts[0].start);range.setEnd(parts.at(-1).node,end-parts.at(-1).start);
      const boxes=visibleLines(owner,range),lines=[];
      for(const box of boxes)if(!lines.some(r=>Math.min(r.bottom,box.bottom)-Math.max(r.top,box.top)>Math.min(r.height,box.height)/2))lines.push(box);
      const record=(first,last,wordWidth,count)=>{
        // Both ends identify a word even when a breakpoint changes the containing block.
        const a=Math.max(start,first.start),b=Math.min(end,last.end);
        const key=[first.order,a-first.start,last.order,b-last.start].join(':');
        result.words.push({...identity(first.source),key,word:group.text.slice(a,b),lines:count,wordWidth,blockWidth,availableWidth:first.availableWidth});
      };
      let wordWidth=0,runWidth=0,first=parts[0],last;
      for(const part of parts){
        // A slot may become a separate block at another width. Retain its reference
        // measurement, but only the complete word can report a split here.
        if(part.source!==first.source){
          record(first,last,runWidth,0);
          first=part;runWidth=0;
        }
        const s=getComputedStyle(part.node.parentElement);let text=part.node.textContent.slice(Math.max(start-part.start,0),Math.min(end-part.start,part.node.textContent.length));
        if(s.textTransform==='uppercase')text=text.toLocaleUpperCase();else if(s.textTransform==='lowercase')text=text.toLocaleLowerCase();
        const font=s.font||`${s.fontStyle} ${s.fontWeight} ${s.fontSize} ${s.fontFamily}`,key=font+'|'+s.letterSpacing+'|'+text;
        if(!widths.has(key)){context.font=font;widths.set(key,context.measureText(text).width+(parseFloat(s.letterSpacing)||0)*text.length);}
        const width=widths.get(key);
        wordWidth+=width;runWidth+=width;last=part;
      }
      if(first!==parts[0])record(first,last,runWidth,0);
      record(parts[0],last,wordWidth,lines.length);
    }
  }
  const distance=(a,b)=>{
    const overlap=Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top);
    return overlap>0?{axis:'horizontal',gap:Math.max(b.left-a.right,a.left-b.right)}:{axis:'vertical',gap:Math.max(b.top-a.bottom,a.top-b.bottom)};
  };
  for(const dl of all.filter(e=>e.tagName==='DL')){
    const nodes=[...dl.querySelectorAll('dt,dd')].filter(e=>e.closest('dl')===dl&&visible(e));
    for(let i=0;i<nodes.length;i++){
      const dd=nodes[i];if(dd.tagName!=='DD')continue;
      const label=nodes.slice(0,i).reverse().find(e=>e.tagName==='DT'),next=nodes.slice(i+1).find(e=>e.tagName==='DT');
      if(!label||!next)continue;
      result.labelPairs.push({...identity(dd),label:label.textContent.trim(),value:dd.textContent.trim(),nextLabel:next.textContent.trim(),
        own:distance(label.getBoundingClientRect(),dd.getBoundingClientRect()),next:distance(dd.getBoundingClientRect(),next.getBoundingClientRect())});
    }
  }
  return result;
}
