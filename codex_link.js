// The editor owns all pixels and edits. The stdio server can request drafts
// only during this dialog's explicitly shared, revision-bound session.
const codexLink = (() => {
  const api=window.digitalFilm.v1, fresh=()=>crypto.randomUUID();
  const empty=()=>({status:'idle',busy:false,message:'',setup:'',command:'',args:[],
    intent:'',protect:'',feedback:'',refs:[],current:null,drafts:[],selected:'current',
    recommended:null,summary:''});
  let state=empty(), key=null, revision=null, source=null, owner=null;
  let epoch=0, refCount=0, tasks=Promise.resolve(), rendering=0, visible=false;
  const listeners=new Set();
  const send=()=>listeners.forEach(fn=>fn({...state,busy:Boolean(rendering||refCount)}));
  const check=(ok,reason)=>{if (!ok) throw new Error(reason);};
  const stale='The photo or output settings changed. Reopen Codex and share again.';
  function active() {
    check(visible && photo===owner && source && api.read().revision===source.revision,stale);
  }
  function privateOnly() {
    check(!key && (state.status==='idle' || state.status==='offline'),'Stop sharing before changing the brief or references.');
  }
  const item=id=>{
    const value=id==='current'?state.current:state.drafts.find(d=>d.id===id);
    check(value,'Choose an available preview. Only the latest 12 drafts are retained.');
    return value;
  };
  const summarize=({stats,highs,lows,space,content,output,detailRect})=>({stats,highs,lows,space,content,output,detailRect});
  const describe=d=>({draft:d.id,title:d.title,rationale:d.rationale,settings:d.settings,...summarize(d)});
  function result(text,photos=[]) {
    return {text,images:photos.map(p=>p.jpeg.split(',')[1])};
  }
  function dataURL(blob) {
    return new Promise((resolve,reject)=>{
      const fr=new FileReader();
      fr.onerror=()=>reject(new Error('Cannot load this reference.'));
      fr.onload=()=>resolve(fr.result);
      fr.readAsDataURL(blob);
    });
  }
  function updateRef(id,{role,notes}) {
    privateOnly();
    const ref=state.refs.find(r=>r.id===id);
    if (!ref) return;
    if (role!==undefined) {
      check(['Overall','Color','Lighting','Mood','Composition','Texture'].includes(role),'Unsupported role.');
      ref.role=role;
    }
    if (notes!==undefined) ref.notes=String(notes).slice(0,360);
    send();
  }
  async function addRef(file) {
    active();
    privateOnly();
    check(state.refs.length+refCount<4,'Choose up to four reference photos.');
    check(file && file.size>0 && file.size<=512*1024**2,'Choose a reference up to 512 MiB.');
    const ticket=epoch;
    refCount++;send();
    try {
      const res=await request('reference',null,file);
      const jpeg=await dataURL(await res.blob());
      check(ticket===epoch,'Reference cancelled.');
      active();
      const ref={id:fresh(),role:'Overall',notes:'',jpeg,stats:JSON.parse(res.headers.get('X-Scene'))};
      state.refs=[...state.refs,ref];
      return ref;
    } finally {refCount--;send();}
  }
  function brief(changes) {
    for (const [field,limit] of Object.entries({intent:1500,protect:600,feedback:800})) {
      if (!Object.hasOwn(changes,field)) continue;
      if (field!=='feedback' && (key || state.status==='starting')) continue;
      state[field]=String(changes[field]).slice(0,limit);
    }
    send();
  }
  // Serialize zoom requests and tool calls because the renderer has a
  // single-use staging token. A disconnected generation cannot add drafts.
  async function render(settings,mode='fast',cx=.5,cy=.5) {
    const ticket=epoch;
    const job=async()=>{
      check(ticket===epoch,'Preview cancelled.');
      active();
      return api.preview({version:1,revision:source.revision,settings},
        {mode,review:true,cx:Math.round(cx*1e5)/1e5,cy:Math.round(cy*1e5)/1e5});
    };
    rendering++;send();
    const work=tasks.then(job);
    tasks=work.catch(()=>{});
    try {
      const response=await work;
      check(ticket===epoch,'Preview cancelled.');
      active();
      return response;
    } finally {rendering--;send();}
  }
  async function inspect(id,mode,cx=.5,cy=.5) {
    const d=item(id);
    check(mode!=='difference'||id!=='current','Select a draft to compare.');
    if (mode==='fast') return d;
    const {token,revision,...visible}=await render(d.settings,mode,cx,cy);
    return visible;
  }
  async function run(name,args) {
    active();
    if (name==='film_context') {
      const {revision:unused,output:outputSettings,...base}=source;
      const refs=state.refs.map(({role,notes,stats},i)=>({image:i+2,role,notes,stats}));
      return result({revision,intent:state.intent,protect:state.protect,feedback:state.feedback,
        current:{image:1,...base,outputSettings,...summarize(state.current)},references:refs,
        drafts:state.drafts.map(d=>({draft:d.id,title:d.title,parent:d.parent})),
        selected:state.selected,recommended:state.recommended,
        guidance:'Image 1 is the active crop. Other images are reference examples only. Honor each role and protect request. Use current geometry, not reference positions. Stats are sRGB 0..255. Grids run top to bottom, left to right. Clipping counts are [red,green,blue,any,total] in the output space. Read film_controls, preview, inspect the result, then refine and present the preferred draft.'},
        [state.current,...state.refs]);
    }
    if (name==='film_controls') {
      return result({...api.capabilities(),stocks:availableStocks().map(s=>[s.id,s.name]),
        guide:[
          'settings are absolute changes from current. Film strength and grain 1 mean 100%. A stock activates Film. Development and spectral require portra400. Studio.amount must be positive to turn on.',
          'Use normalized crop coordinates x/y from top left, clockwise degrees, EV in stops. Local masks and brush layers append to the original edit. On refine the complete add_masks or add_brush array replaces only the proposed group. Use [] to remove a proposed group.',
          'Each add_masks entry needs type radial or linear, shape fields, and optional local fields. Limit 8 masks total. add_brush allows 12 layers total, up to 300 strokes and 6000 points. Use meaningful names. Radius is a fraction of the short side. Positive EV dodges, negative burns.',
          'Use geometry and tone ranges to support the visual intent. Keep changes selective. Inspect the actual image for halos, overbright edges, unwanted casts and lost texture. Respect existing processing and avoid matching a histogram blindly.'
        ],examples:{add_masks:[{type:'linear',x1:.5,y1:0,x2:.5,y2:.4,ev:-.25,low:40}],
          add_brush:[{name:'Ridge light',ev:.3,range:'midtones',strokes:[{points:[[.18,.5],[.32,.4]],r:.05,feather:85,flow:60}]}],
          studio:{amount:75,style:'softbox',side:'left',x:.4,y:.46,rx:.25,ry:.36,background:-.45}}});
    }
    check(args.revision===revision,'The sharing session changed. Call film_context again.');
    if (name==='film_inspect') {
      const d=item(args.draft), image=await inspect(d.id,args.mode,args.cx,args.cy);
      return result({revision,...describe(d),mode:args.mode,...summarize(image),feedback:state.feedback,
        note:args.mode==='difference'?'6× absolute difference from current. Stats measure difference brightness. Clipping counts describe the proposal.':undefined},[image]);
    }
    if (name==='film_present') {
      const d=item(args.draft);
      check(d.id!=='current','Present a rendered draft.');
      Object.assign(state,{selected:d.id,recommended:d.id,summary:args.summary,
        message:'Ready for review. Apply here or ask Codex for another pass.'});
      send();
      return result({revision,draft:d.id,presented:true,applied:false,feedback:state.feedback});
    }
    check(name==='film_preview'||name==='film_refine','Unknown preview operation.');
    const parent=name==='film_preview'?state.current:item(args.draft);
    check(name==='film_preview'||parent.id!=='current','Refine a rendered draft.');
    const patch=args.settings;
    check(Object.keys(patch).length,'Include the settings you want to change.');
    const settings={...parent.settings,...patch};
    if (Object.hasOwn(patch,'studio') && patch.studio && !Array.isArray(patch.studio) && typeof patch.studio==='object')
      settings.studio={...parent.settings.studio,...patch.studio};
    const {token,revision:unused,...image}=await render(settings);
    const d={id:fresh(),title:args.title,rationale:args.rationale,parent:parent.id,settings,...image};
    state.drafts=[...state.drafts.slice(-11),d];
    Object.assign(state,{selected:d.id,recommended:null,summary:'',message:'New preview ready. Your current edit is unchanged.'});
    send();
    return result({revision,...describe(d),parent:d.parent,feedback:state.feedback,
      review:'Inspect the preview against the stated intent. Use film_inspect for a detail or 6× difference, film_refine for revisions, then film_present.'},[d]);
  }
  async function poll(k) {
    try {
      while (key===k) {
        const job=await request('codex-poll',{key:k});
        if (key!==k || !job.id) continue;
        const reply={key:k,id:job.id};
        try {
          reply.result=await run(job.name,job.arguments);
          active();
        } catch (error) { reply.error=error.message; }
        if (key!==k) return;
        await request('codex-reply',reply);
        if (key===k && reply.error===stale) throw new Error(stale);
      }
    } catch(error) {
      if (key!==k) return;
      await stop();
      if (!key && visible) {
        state.status='offline';state.message=error.message+' Reconnect to continue.';send();
      }
    }
  }
  async function start() {
    active();
    privateOnly();
    check(state.current && !rendering && !refCount,'Wait for all previews to finish loading.');
    const ticket=++epoch;
    state.status='starting';state.message='';send();
    try {
      const response=await request('codex-start',{});
      if (!visible || ticket!==epoch) {
        await request('codex-stop',response);
        return;
      }
      key=response.key;
      revision=fresh();
      state.status='live';state.message='Sharing only this edit and the chosen references with local Codex.';
      send();
      void poll(key);
    } catch(error) {
      if (ticket===epoch) {state.status='offline';state.message=error.message;send();}
      throw error;
    }
  }
  async function stop() {
    const existing=key;
    key=revision=null;
    epoch++;
    state.status='idle';state.message='';
    api.discard();
    send();
    if (existing) {
      try {await request('codex-stop',{key:existing});} catch { /* The server also expires lost sessions. */ }
    }
  }
  async function open() {
    visible=true;
    const next=api.read();
    const samePhoto=owner===photo;
    if (!samePhoto) state=empty();
    if (source?.revision!==next.revision) {
      state.current=null;state.drafts=[];state.summary='';state.recommended=null;state.selected='current';state.feedback='';
    }
    owner=photo;source=next;
    const ticket=++epoch;
    state.status='loading';state.message='';send();
    try {
      const setup=await request('codex-setup',{});
      if (ticket!==epoch) return;
      Object.assign(state,setup);
      const {token,revision,...image}=await render({});
      if (ticket!==epoch) return;
      if (state.current && state.current.jpeg!==image.jpeg) {
        state.drafts=[];state.summary='';state.recommended=null;state.selected='current';
      }
      state.current={...image,id:'current',title:'Current edit',settings:{}};
    } finally {
      if (ticket===epoch) {state.status='idle';send();}
    }
  }
  async function apply(id,copy=true) {
    check(!rendering && !refCount && state.status!=='applying','Wait for the preview.');
    active();
    const d=item(id);
    check(id!=='current','Choose a draft to apply.');
    const target=owner;
    const stopping=stop();
    state.status='applying';send();
    try {
      await stopping;
      const verified=await render(d.settings);
      check(verified.jpeg===d.jpeg,'The source changed. Close the panel and preview again.');
      await api.apply(verified.token,{copy});
      return true;
    } finally {if (owner===target) {state.status='idle';send();}}
  }
  function leavePhoto() {
    if (owner===null) return;
    visible=false;
    void stop();
    owner=source=null;
    state=empty();
    send();
  }
  window.addEventListener('pagehide',()=>{
    if (key) navigator.sendBeacon('codex-stop',JSON.stringify({key}));
    key=revision=null;epoch++;
  });
  return Object.freeze({
    subscribe(fn) { listeners.add(fn);fn({...state});return ()=>listeners.delete(fn); },
    open,async close(){visible=false;await stop();},start,stop,leavePhoto,
    async clear() {await stop();state=empty();source=null;await open();},
    brief,addRef,updateRef,removeRef(id) {privateOnly();state.refs=state.refs.filter(r=>r.id!==id);send();},
    select(id){state.selected=item(id).id;send();},inspect,apply
  });
})();
