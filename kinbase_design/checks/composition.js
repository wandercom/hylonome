(all,{target,rect,visible,interactive,background,rules=[],measureMinimumEm=0})=>{
  const canvas=document.createElement('canvas');canvas.width=canvas.height=1;
  const context=canvas.getContext('2d',{willReadFrequently:true}),colors=new Map();
  const rgba=value=>{if(!colors.has(value)){context.clearRect(0,0,1,1);context.fillStyle=value;context.fillRect(0,0,1,1);colors.set(value,[...context.getImageData(0,0,1,1).data].map(n=>n/255));}return colors.get(value);};
  const paintCheck=layers=>{
    const surfaces=new Map();
    const effective=e=>{let result=[1,1,1];for(const layer of layers(e).reverse()){const c=rgba(layer.color);result=result.map((v,i)=>c[i]*c[3]+v*(1-c[3]));}return result;};
    return e=>{
      if(!surfaces.has(e)){
        const s=getComputedStyle(e),own=effective(e),outer=e.parentElement?effective(e.parentElement):[1,1,1];
        const border=['Top','Right','Bottom','Left'].some(side=>parseFloat(s['border'+side+'Width'])>0&&!['none','hidden'].includes(s['border'+side+'Style'])&&rgba(s['border'+side+'Color'])[3]>0);
        surfaces.set(e,border||s.backgroundImage!=='none'||own.some((v,i)=>Math.abs(v-outer[i])>1/510));
      }
      return surfaces.get(e);
    };
  };
  const painted=paintCheck(background);
  // A visible descendant can override visibility, but that doesn't paint the
  // hidden ancestor's background. A contents wrapper has no surface either.
  const insetSurface=paintCheck(e=>{
    const layers=[];
    for(let p=e;p;p=p.parentElement){
      const s=getComputedStyle(p);
      if(s.display!=='contents'&&s.visibility==='visible')layers.push({color:s.backgroundColor});
    }
    return layers;
  });
  const identity=e=>({target:target(e),state:e.closest('[data-kd-state]')?.dataset.kdState||'default'});
  const contentWidth=e=>{const s=getComputedStyle(e);return Math.max(0,e.getBoundingClientRect().width-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)-parseFloat(s.borderLeftWidth)-parseFloat(s.borderRightWidth));};
  const layoutChildren=e=>[...e.children].flatMap(child=>getComputedStyle(child).display==='contents'?layoutChildren(child):[child]);
  const inFlow=e=>visible(e)&&!['absolute','fixed'].includes(getComputedStyle(e).position);
  const beside=(a,b)=>{
    const x=a.getBoundingClientRect(),y=b.getBoundingClientRect();
    return Math.min(x.bottom,y.bottom)>Math.max(x.top,y.top)&&
      (x.right<=y.left+1e-6||y.right<=x.left+1e-6);
  };
  const column=(e,content=false)=>{
    for(let item=e.parentElement;item;item=item.parentElement){
      const s=getComputedStyle(item);if(s.display==='contents'||!inFlow(item))continue;
      let parent=item.parentElement;
      while(parent&&getComputedStyle(parent).display==='contents')parent=parent.parentElement;
      if(!parent)continue;
      const layout=getComputedStyle(parent);
      const columns=['grid','inline-grid'].includes(layout.display)||
        ['flex','inline-flex'].includes(layout.display)&&['row','row-reverse'].includes(layout.flexDirection);
      if(columns&&layoutChildren(parent).some(peer=>peer!==item&&inFlow(peer)&&beside(item,peer)))
        return {columnWidth:content?contentWidth(item):item.getBoundingClientRect().width,column:target(item),columnKind:'item-border-box'};
    }
    const main=e.closest('main,[role="main"]')||document.querySelector('main,[role="main"]')||document.body;
    return {columnWidth:contentWidth(main),column:target(main),columnKind:'main-content-box'};
  };
  const intersect=(r,box)=>{
    const left=Math.max(r.left,box.left),right=Math.min(r.right,box.right);
    const top=Math.max(r.top,box.top),bottom=Math.min(r.bottom,box.bottom);
    return right>left&&bottom>top?{left,right,top,bottom,width:right-left,height:bottom-top}:null;
  };
  // Computed lengths in basic shapes are px or percentages of the reference
  // box. Intersect the range itself, including below the viewport.
  const pathClip=(p,path)=>{
    const box=p.getBoundingClientRect();
    const length=(value,extent)=>parseFloat(value)*(value.endsWith('%')?extent/100:1);
    const inset=/^inset\(([-+.\depx% ]+)\)$/.exec(path);
    if(inset){
      const [top,right=top,bottom=top,left=right]=inset[1].split(' ');
      const bounds={left:box.left+length(left,box.width),right:box.right-length(right,box.width),
        top:box.top+length(top,box.height),bottom:box.bottom-length(bottom,box.height)};
      return r=>intersect(r,bounds);
    }
    const oval=/^(circle|ellipse)\(([-+.\depx% ]+)(?: at ([-+.\depx%]+) ([-+.\depx%]+))?\)$/.exec(path);
    if(oval&&(oval[1]==='circle'||oval[2].includes(' '))){
      const [a,b]=oval[2].split(' '),circle=oval[1]==='circle';
      const x=box.left+length(oval[3]||'50%',box.width),y=box.top+length(oval[4]||'50%',box.height);
      const rx=length(a,circle?Math.hypot(box.width,box.height)/Math.SQRT2:box.width),ry=circle?rx:length(b,box.height);
      return r=>{
        // The widest chord in the line is the one nearest the centre.
        const dx=Math.max(0,r.left-x,x-r.right),dy=Math.max(0,r.top-y,y-r.bottom);
        if(dx>=rx||dy>=ry)return null;
        const w=rx*Math.sqrt(1-(dy/ry)**2),h=ry*Math.sqrt(1-(dx/rx)**2);
        return intersect(r,{left:x-w,right:x+w,top:y-h,bottom:y+h});
      };
    }
    return sampledPath(p,path,box);
  };
  // Let Chromium resolve other shapes, including SVG paths. Project the
  // clip onto a transparent box so hit testing doesn't depend on scrolling,
  // overlays or the site's pointer-events setting.
  const sampledPath=(p,path,box)=>{
    const probe=document.createElement('div'),s=getComputedStyle(p),samples=new Map();
    probe.style.cssText='all:initial;position:fixed;transform-origin:0 0;box-sizing:border-box;opacity:0;pointer-events:auto';
    probe.style.width=box.width+'px';probe.style.height=box.height+'px';
    probe.style.borderStyle='solid';probe.style.borderWidth=s.borderWidth;probe.style.padding=s.padding;
    probe.style.borderRadius=s.borderRadius;probe.style.clipPath=path;
    const sample=r=>{
      const scale=Math.min(1,innerWidth/r.width,innerHeight/r.height);
      probe.style.left=(box.left-r.left)*scale+'px';probe.style.top=(box.top-r.top)*scale+'px';
      probe.style.transform='scale('+scale+')';
      // Sample at CSS pixel centres, bounding the work for oversized lines.
      const columns=Math.min(256,Math.ceil(r.width)),rows=Math.min(32,Math.ceil(r.height));
      const dx=r.width/columns,dy=r.height/rows;
      const hit=column=>{
        for(let row=0;row<rows;row++){
          if(document.elementsFromPoint((column+.5)*dx*scale,(row+.5)*dy*scale).includes(probe))return true;
        }
        return false;
      };
      try{
        document.documentElement.appendChild(probe);
        const spans=[];
        let start=null;
        for(let i=0;i<=columns;i++){
          if(i<columns&&hit(i))start??=i;
          else if(start!==null){
            spans.push({top:r.top,bottom:r.bottom,left:r.left+start*dx,right:r.right-(columns-i)*dx});
            start=null;
          }
        }
        return spans;
      }finally{
        probe.remove();
      }
    };
    // A path can leave disjoint spans. Reuse the same sampled edges when
    // narrowing a paragraph range to count the characters in those spans.
    return r=>{
      let line=samples.get(r.top);
      if(!line||line.bottom!==r.bottom||r.left<line.left||r.right>line.right){
        line={...r,spans:sample(r)};
        samples.set(r.top,line);
      }
      return line.spans.map(span=>intersect(r,span));
    };
  };
  const lineClip=(e,checkText=false)=>{
    let left=-Infinity,right=Infinity,top=-Infinity,bottom=Infinity,positioned=null;
    const paths=[];
    for(let p=e;p;p=p.parentElement){
      const s=getComputedStyle(p);
      if(checkText){
        if(s.display==='none'||(p===e&&s.visibility!=='visible'))return null;
        if(s.display==='contents')continue;
        if(parseFloat(s.opacity)===0||s.contentVisibility==='hidden')return null;
        if(s.clipPath!=='none')paths.push(pathClip(p,s.clipPath));
        // Overflow between an out-of-flow box and its containing block
        // doesn't clip it. Paint effects above still apply on that stretch.
        if(positioned&&p!==positioned.offsetParent)continue;
        positioned=['absolute','fixed'].includes(s.position)?p:null;
        if(s.display==='inline')continue;
      }
      const x=['hidden','clip','auto','scroll'].includes(s.overflowX),y=['hidden','clip','auto','scroll'].includes(s.overflowY);
      if(!x&&!y)continue;
      const box=p.getBoundingClientRect();
      const edge=(side,overflow)=>{
        const border=parseFloat(s['border'+side+'Width']);
        if(!checkText||overflow!=='clip')return border;
        const margin=(s.overflowClipMargin||'').split(' ');
        const origin=margin.includes('border-box')?0:border+(margin.includes('content-box')?parseFloat(s['padding'+side]):0);
        return origin-(margin.map(parseFloat).find(Number.isFinite)||0);
      };
      if(x){left=Math.max(left,box.left+edge('Left',s.overflowX));right=Math.min(right,box.right-edge('Right',s.overflowX));}
      if(y){top=Math.max(top,box.top+edge('Top',s.overflowY));bottom=Math.min(bottom,box.bottom-edge('Bottom',s.overflowY));}
    }
    const bounds={left,right,top,bottom};
    return r=>{
      const line=intersect(r,bounds);
      if(!line)return [];
      let lines=[line];
      for(const clip of paths)lines=lines.flatMap(clip).filter(Boolean);
      return lines;
    };
  };
  const visibleLines=(e,range)=>[...range.getClientRects()].flatMap(lineClip(e));
  const textRun=(text,clip)=>{
    const copy=text.textContent,range=document.createRange(),parts=[];
    const [from,to]=getComputedStyle(text.parentElement).writingMode==='horizontal-tb'?['left','right']:['top','bottom'];
    // Keep the existing trimmed length for intact runs. Only subdivide
    // ranges that may contain both shown and hidden characters.
    const measure=(start,end)=>{
      range.setStart(text,start);range.setEnd(text,end);
      const lines=[];
      let cut=false;
      for(const r of range.getClientRects()){
        if(!(r.width>0&&r.height>0))continue;
        const spans=clip(r),line=spans[0];
        for(const span of spans)lines.push(span);
        // Cropping only the height of a horizontal line leaves all its
        // characters visible. A missing line always needs a split.
        if(spans.length!==1||line[from]!==r[from]||line[to]!==r[to])cut=true;
      }
      if(lines.length){
        if(cut&&end-start>1){
          const mid=Math.floor((start+end)/2);
          measure(start,mid);measure(mid,end);
        }else parts.push(copy.slice(start,end));
      }
      return lines;
    };
    const lines=measure(copy.length-copy.trimStart().length,copy.trimEnd().length);
    // Clipping can leave whitespace (including a line break) at either end.
    return {lines,characters:parts.join('').trim().length};
  };
  const result={headings:[],paragraphText:[],paragraphs:[],insets:[],targets:[]},insets=new Map();
  const textAncestors=new Set();
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  for(let text=walker.nextNode();text;text=walker.nextNode()){
    const e=text.parentElement,copy=text.textContent;
    if(!copy.trim()||e.closest('script,style'))continue;
    const clip=lineClip(e,true);
    if(!clip)continue;
    const {lines,characters}=textRun(text,clip);
    if(!characters)continue;
    // A heading can have several text runs, including text inside a link.
    for(let p=e;p&&!textAncestors.has(p);p=p.parentElement)textAncestors.add(p);
    if(e.closest('p'))result.paragraphText.push({size:parseFloat(getComputedStyle(e).fontSize),characters});
    if(e.closest('a[href],button'))continue;
    for(let surface=e;surface;surface=surface.parentElement){
      const box=surface.getBoundingClientRect();
      if(!(box.width>0&&box.height>0)||getComputedStyle(surface).visibility!=='visible'||!insetSurface(surface))continue;
      const key=e.dataset.kdCheck+':'+(surface.dataset.kdCheck||'body');
      const prior=insets.get(key);
      let left=prior?.left??Infinity,right=prior?.right??Infinity;
      for(const line of lines){
        // Out-of-flow text can entirely miss an ancestor's painted box.
        if(!intersect(line,box))continue;
        left=Math.min(left,line.left-box.left);right=Math.min(right,box.right-line.right);
      }
      if(left===Infinity)continue;
      insets.set(key,{...identity(e),surface:target(surface),left,right});
    }
  }
  result.insets=[...insets.values()];
  for(const e of all){
    const boxed=visible(e);
    if(!boxed&&!textAncestors.has(e))continue;
    const size=parseFloat(getComputedStyle(e).fontSize);
    const level=/^H[1-6]$/.test(e.tagName)?Number(e.tagName[1]):e.getAttribute('role')==='heading'?Number(e.getAttribute('aria-level')||2):null;
    if(level&&textAncestors.has(e))result.headings.push({...identity(e),level,size});
    if(!boxed)continue;
    const text=e.tagName==='P'&&e.textContent.trim();
    if(text)result.paragraphs.push({...identity(e),size,characters:text.length,width:contentWidth(e),...(measureMinimumEm?column(e):{})});
    if(interactive(e)){
      const ancestors=[];for(let parent=e.parentElement;parent;parent=parent.parentElement)if(interactive(parent))ancestors.push(all.indexOf(parent));
      result.targets.push({...identity(e),key:all.indexOf(e),ancestors,box:rect(e),painted:painted(e)||rgba(getComputedStyle(e).backgroundColor)[3]>0});
    }
  }
  if(rules.includes('word-break'))Object.assign(result,(__READABILITY__)(all,{identity,visible,visibleLines,context,column}));
  if(rules.includes('heading-binding')||rules.includes('gutter'))Object.assign(result,(__BINDING__)(all,{identity,visible,painted}));
  return result;
}
