// The editor owns all pixels and edits. The stdio server can request drafts
// only during this dialog's explicitly shared, revision-bound session.
const codexLink = (() => {
  const api=window.digitalFilm.v1, fresh=()=>crypto.randomUUID();
  const empty=()=>({status:'idle',busy:false,message:'',setup:'',command:'',args:[],
    intent:'',protect:'',feedback:'',regions:[],refs:[],current:null,drafts:[],selected:'current',
    recommended:null,summary:'',native:{state:'signed_out',message:'',models:[],model:'',active:null,
      progress:'',running:false,history:[],error:'',accounts:[],welcome:false}});
  let state=empty(), key=null, revision=null, source=null, owner=null;
  let epoch=0, refCount=0, tasks=Promise.resolve(), rendering=0, visible=false;
  const listeners=new Set();
  const send=()=>listeners.forEach(fn=>fn({...state,busy:Boolean(rendering||refCount)}));
  const check=(ok,reason)=>{if (!ok) throw new Error(reason);};
  const stale='The photo or output settings changed. Reopen the panel to continue.';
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
    if (turn) return;
    for (const [field,limit] of Object.entries({intent:1500,protect:600,feedback:800})) {
      if (!Object.hasOwn(changes,field)) continue;
      if (field!=='feedback' && (key || state.status==='starting')) continue;
      state[field]=String(changes[field]).slice(0,limit);
    }
    remember();send();
  }
  function regions(next) {
    active();
    check(!turn && !rendering && state.status!=='starting','Wait for the current request.');
    check(Array.isArray(next) && next.length<=12,'Mark up to twelve areas.');
    state.regions=next.map(({x,y,w,h,note})=>{
      check([x,y,w,h].every(v=>Number.isFinite(v) && v>=0 && v<=1) &&
        w>0 && h>0 && x+w<=1.000001 && y+h<=1.000001,'Draw an area inside the photo.');
      return {x,y,w,h,note:String(note).slice(0,320)};
    });
    remember();send();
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
      return result({revision,intent:state.intent,protect:state.protect,feedback:state.feedback,regions:state.regions,
        current:{image:1,...base,outputSettings,...summarize(state.current)},references:refs,
        drafts:state.drafts.map(d=>({draft:d.id,title:d.title,parent:d.parent})),
        selected:state.selected,recommended:state.recommended,
        guidance:'Image 1 is the active crop. Other images are reference examples only. Honor each role, protect request and region note. Each region is an ellipse bounded by x,y,w,h (0..1 of the active cropped photo, origin top left). Its note describes a local edit or protection. Region outlines are display guides, not literal image edits. Use current geometry, not reference positions. Stats are sRGB 0..255. Grids run top to bottom, left to right. Clipping counts are [red,green,blue,any,total] in the output space. Read film_controls, preview, inspect the result, then refine and present the preferred draft.'},
        [state.current,...state.refs]);
    }
    if (name==='film_controls') {
      return result({...api.capabilities(),stocks:availableStocks().map(s=>[s.id,s.name]),
        guide:[
          'Draft images show the cropped photo, excluding its film border. When changing film_border, border_labels or frame_number, explain that the border appears in Fast or Fit after applying the draft and on export.',
          'settings are absolute changes from current. Film strength and grain 1 mean 100%. A stock activates Film. Development and spectral require portra400. Studio.amount must be positive to turn on.',
          'Use normalized crop coordinates x/y from top left, clockwise degrees, EV in stops. Local masks and brush layers append to the original edit. On refine the complete add_masks or add_brush array replaces only the proposed group. Use [] to remove a proposed group.',
          'Each add_masks entry needs type radial or linear, shape fields, and optional local fields. Limit 8 masks total. add_brush allows 12 layers total, up to 300 strokes and 6000 points. Use meaningful names. Radius is a fraction of the short side. Positive EV dodges, negative burns.',
          'Studio angle rotates the subject ellipse. Studio key_angle and rim_angle independently rotate key and rim directions clockwise relative to the preset and side. key_softness and rim_softness adjust apparent source size: 0 hard transition, 50 preset, 100 broad soft light. Use Fill separately for shadow lift. Use geometry and tone ranges to support the visual intent. Keep changes selective. Inspect the actual image for halos, overbright edges, unwanted casts and lost texture. Respect existing processing and avoid matching a histogram blindly.'
        ],examples:{add_masks:[{type:'linear',x1:.5,y1:0,x2:.5,y2:.4,ev:-.25,low:40}],
          add_brush:[{name:'Ridge light',ev:.3,range:'midtones',strokes:[{points:[[.18,.5],[.32,.4]],r:.05,feather:85,flow:60}]}],
          studio:{amount:75,style:'softbox',side:'left',x:.4,y:.46,rx:.25,ry:.36,background:-.45,
            key_temperature:3800,rim:42,rim_temperature:8200,rim_gel_hue:210,rim_gel_strength:25}}});
    }
    check(args.revision===revision,'The sharing session changed. Call film_context again.');
    if (name==='film_inspect') {
      const d=item(args.draft), image=await inspect(d.id,args.mode,args.cx,args.cy);
      return result({revision,...describe(d),mode:args.mode,...summarize(image),feedback:state.feedback,regions:state.regions,
        note:args.mode==='difference'?'6× absolute difference from current. Stats measure difference brightness. Clipping counts describe the proposal.':undefined},[image]);
    }
    if (name==='film_present') {
      const d=item(args.draft);
      check(d.id!=='current','Present a rendered draft.');
      Object.assign(state,{selected:d.id,recommended:d.id,summary:args.summary,
        message:'Ready for review. Apply here or ask for another pass.'});
      send();
      return result({revision,draft:d.id,presented:true,applied:false,feedback:state.feedback,regions:state.regions});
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
    if (state.drafts.length>=12) {
      const first=state.drafts.find(v=>!v.pinned);
      state.drafts=state.drafts.filter(v=>v!==first);
    }
    state.drafts=[...state.drafts,d];
    Object.assign(state,{selected:d.id,recommended:null,summary:'',message:'New preview ready. Your current edit is unchanged.'});
    send();
    return result({revision,...describe(d),parent:d.parent,feedback:state.feedback,regions:state.regions,
      review:'Inspect the preview against the stated intent. Use film_inspect for a detail or 6× difference, film_refine for revisions, then film_present.'},[d]);
  }
  // Native turns use the same tool dispatcher as external Codex, without
  // opening discovery or giving the browser access to account credentials.
  let identityCycle=0, loginTimer=null, turn=null;
  function remember() {
    if (owner && owner===photo) window.intentMemory.write(owner,{
      intent:state.intent,protect:state.protect,feedback:state.feedback,regions:state.regions,
      pinned:state.drafts.filter(d=>d.pinned)
    });
  }
  function pin(id) {
    active();
    const chosen=item(id);
    check(chosen!==state.current && !turn,'Choose a finished draft.');
    state.drafts=state.drafts.map(d=>({...d,pinned:d===chosen && !chosen.pinned}));
    remember();send();
  }
  function resetLogin() {
    clearTimeout(loginTimer);
    ++identityCycle;
  }
  function setIdentity(info) {
    const n=state.native;
    if (info.active!==n.active) {n.history=[];n.model='';}
    Object.assign(n,info);
    if (!n.models.some(m=>m.slug===n.model)) n.model=n.models[0]?.slug || '';
  }
  async function account(action,data={}) {
    check(!turn && !key,'Stop sharing before changing accounts.');
    resetLogin();
    const mine=identityCycle;
    state.native.error='';
    try {
      const info=await request('chatgpt-'+action,data);
      if (mine!==identityCycle || !visible) return;
      setIdentity(info);
      send();
      if (info.state==='signing_in') {
        loginTimer=setTimeout(()=>void account('status'),700);
      } else if (info.state==='connected' && !info.models.length && action!=='models') {
        await account('models');
      }
    } catch(e) {
      if (mine!==identityCycle || !visible) return;
      if (action==='models') {
        const info=await request('chatgpt-status',{}).catch(()=>null);
        if (mine!==identityCycle || !visible) return;
        if (info) setIdentity(info);
      }
      if (state.native.state==='signing_in') state.native.state='error';
      state.native.error=e.message;
      send();
    }
  }
  function chooseModel(slug) {
    check(!turn && state.native.models.some(m=>m.slug===slug),'Choose an available model.');
    state.native.model=slug;
    state.native.error='';send();
  }
  const endTurn=k=>k?request('chatgpt-stop',{key:k}).catch(()=>{}):Promise.resolve();
  async function cancelTurn() {
    if (!turn) return;
    const previous=turn;
    turn=null;revision=null;epoch++;
    api.discard();
    state.status='idle';
    state.message='Stopped. You can keep any finished previews.';
    Object.assign(state.native,{running:false,progress:'',history:previous.history});
    send();
    await endTurn(previous.key);
  }
  async function develop() {
    active();privateOnly();
    const n=state.native;
    check(n.state==='connected' && n.model,'Sign in and choose a model.');
    check(state.current && !rendering && !refCount && !turn,'Wait for the current preview.');
    const prompt=state.feedback.trim() || state.intent.trim() || (state.regions.some(r=>r.note.trim())?'Follow the marked area notes.':'Use the selected references.');
    const job=turn={key:null,history:n.history.slice(-8)};
    const entries=[...job.history,{role:'user',text:prompt}];
    const ticket=++epoch;
    revision=fresh();
    state.status='native';state.message='';
    Object.assign(n,{running:true,history:entries,progress:'Preparing the photograph…',error:''});
    send();
    const current=()=>turn===job && epoch===ticket && visible;
    try {
      const start=await request('chatgpt-begin',{revision,history:job.history,account:n.active,model:n.model});
      job.key=start.key;
      if (!current()) {await endTurn(job.key);return;}
      let reply={};
      while (current()) {
        const event=await request('chatgpt-next',{key:job.key,...reply});
        if (!current()) return;
        active();
        if (event.done) {
          if (event.error) throw new Error(event.error);
          n.history=[...entries,{role:'assistant',text:event.text}];
          state.feedback='';
          remember();
          break;
        }
        n.progress=event.progress;
        n.history=event.partial?[...entries,{role:'assistant',text:event.partial}]:entries;
        send();
        reply={seq:event.seq};
        if (event.tool) {
          const task=event.tool;
          reply.id=task.id;
          try {reply.result=await run(task.name,task.arguments);}
          catch(e) {reply.error=e.message;}
          if (!current()) return;
          active();
        }
      }
    } catch(e) {
      if (current()) {
        n.error=e.message;n.history=job.history;
        await endTurn(job.key);
        const status=await request('chatgpt-status',{}).catch(()=>null);
        if (current() && status) setIdentity(status);
      }
    } finally {
      if (current()) {
        n.running=false;n.progress='';
        state.status='idle';
        turn=revision=null;
        send();
      }
    }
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
    if (turn) return cancelTurn();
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
    const saved=window.intentMemory.read(photo);
    if (source?.revision!==next.revision) {
      state.current=null;state.drafts=[];state.summary='';state.recommended=null;state.selected='current';state.native.history=[];
      state.intent=saved?.intent || '';state.protect=saved?.protect || '';state.feedback=saved?.feedback || '';state.regions=saved?.regions || [];
    }
    owner=photo;source=next;
    const ticket=++epoch;
    void account('status');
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
      if (saved?.pinned.length && !state.drafts.length) {
        const pin=saved.pinned[0];
        try {
          const {token,revision,...preview}=await render(pin.settings);
          if (ticket!==epoch) return;
          const id=fresh();
          state.drafts=[{...pin,...preview,id,pinned:true,parent:'current'}];
          state.selected=id;
        } catch(e) {
          if (ticket===epoch) state.message='Could not restore this draft. '+e.message;
        }
      }
    } finally {
      if (ticket===epoch) {state.status='idle';send();}
    }
  }
  async function apply(id,copy=true) {
    check(!turn && !rendering && !refCount && state.status!=='applying','Wait for the preview.');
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
  function disconnect() {
    resetLogin();
    visible=false;
    if (state.native.state==='signing_in') void request('chatgpt-cancel',{}).catch(()=>{});
    return stop();
  }
  function leavePhoto() {
    if (owner===null) return;
    void disconnect();
    owner=source=null;
    state=empty();
    send();
  }
  window.addEventListener('pagehide',()=>{
    if (turn?.key) navigator.sendBeacon('chatgpt-stop',new Blob([JSON.stringify({key:turn.key})],{type:'application/json'}));
    if (key) navigator.sendBeacon('codex-stop',JSON.stringify({key}));
    key=revision=null;epoch++;
  });
  return Object.freeze({
    subscribe(fn) { listeners.add(fn);fn({...state});return ()=>listeners.delete(fn); },
    open,close:disconnect,start,stop,leavePhoto,pin,develop,cancelTurn,selectModel:chooseModel,
    refreshModels:()=>account('models'),signIn:(accountId=null)=>account('signin',{account:accountId}),
    signOut:()=>account('signout'),cancelLogin:()=>account('cancel'),forget:id=>account('forget',{account:id}),
    acknowledgePlan() {
      state.native.welcome=false;send();
      return request('chatgpt-ack',{});
    },
    async clear() {await stop();window.intentMemory.remove(photo);state=empty();source=null;await open();},
    brief,regions,addRef,updateRef,removeRef(id) {privateOnly();state.refs=state.refs.filter(r=>r.id!==id);send();},
    select(id){if (!turn) {state.selected=item(id).id;send();}},inspect,apply
  });
})();
