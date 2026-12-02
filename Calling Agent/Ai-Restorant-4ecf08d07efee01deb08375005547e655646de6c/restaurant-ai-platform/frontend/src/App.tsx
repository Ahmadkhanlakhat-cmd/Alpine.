import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Bell,
  Bot,
  CheckCircle2,
  CircleDollarSign,
  ClipboardList,
  Clock3,
  Flame,
  LayoutDashboard,
  Menu,
  MessageCircle,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Send,
  Settings,
  ShoppingBag,
  Trash2,
  TrendingUp,
  Image as ImageIcon,
  Utensils,
  X,
  LogOut,
  KeyRound,
  Building2,
  Smartphone
} from 'lucide-react';
import {dashboardRequest, loadSessionToken, restoreSession, saveSessionToken, shopChatBody} from './dashboardIdentity';
import type {DashboardRequest, Restaurant, Session, ShopSession} from './dashboardIdentity';
import {replacePhotoPreview, uploadPhotoAndRefresh} from './photoPreview';

const API = 'http://127.0.0.1:8000';
const DEMO_KEY = 'dashboard-demo-customer';

type Category = {id:number;name:string};
type MenuItem = {id:number;name:string;description:string;price:string;sizes:Record<string,number>;addons:{name:string;price:number}[];category:string;category_id:number;available:boolean};
type Deal = {id:number;name:string;description:string;price:string;items_snapshot:any[]};
type Order = {id:number;order_number:string;customer_name:string;customer_phone:string;source?:string;fulfillment:string;address:string;status:string;items:{name:string;quantity:number;size?:string;addons?:string[];line_total?:string}[];subtotal:string;delivery_fee:string;tax:string;total:string;created_at:string};
type Summary = {orders:number;active_orders:number;completed_orders:number;gross_order_value:string;currency:string;demo_mode:boolean};
type WaLinkStatus = {restaurant_id:number;status:string;qr_data_url?:string;phone?:string;whatsapp_jid?:string;post_scan?:boolean;error?:string};
type MenuPhoto = {file:string;caption:string};
type Poll = {question:string;options:string[];kind?:string};
type ChatMsg = {role:string;content:string;at?:string;staff?:boolean;poll?:Poll;provider?:string;model?:string};
type Conversation = {id:number;customer_key:string;handoff:boolean;messages:ChatMsg[];updated_at?:string};

const statusLabel:Record<string,string>={
  pending:'Pending',
  pending_confirmation:'Pending',
  confirmed:'Confirmed',
  cancelled:'Cancelled',
  preparing:'Confirmed',
  ready:'Confirmed',
  out_for_delivery:'Confirmed',
  completed:'Confirmed',
};
const nextStatuses:Record<string,string[]>={
  pending:['confirmed','cancelled'],
  pending_confirmation:['confirmed','cancelled'],
  confirmed:['cancelled'],
  preparing:['confirmed','cancelled'],
  ready:['confirmed','cancelled'],
  out_for_delivery:['confirmed','cancelled'],
};

function money(n:string|number,currency='PKR'){return new Intl.NumberFormat('en-PK',{style:'currency',currency,maximumFractionDigits:0}).format(Number(n)||0)}
function initials(name:string){return name.split(/\s+/).slice(0,2).map(p=>p[0]?.toUpperCase()||'').join('')||'R'}
function ping(){
  try{
    const ctx=new (window.AudioContext||(window as any).webkitAudioContext)();
    const osc=ctx.createOscillator();
    const gain=ctx.createGain();
    osc.frequency.value=880;
    gain.gain.value=0.04;
    osc.connect(gain);gain.connect(ctx.destination);
    osc.start();osc.stop(ctx.currentTime+0.16);
  }catch{/* ignore */}
}

type SizeRow = {id:string;label:string;quantity:string;price:number};
type ItemForm = {name:string;description:string;price:number;category_id:number;has_sizes:boolean;sizeRows:SizeRow[]};

const newSizeRow=(label='',price=0,quantity=''):SizeRow=>({id:crypto.randomUUID(),label,quantity,price});
function sizeKey(row:SizeRow){
  const label=row.label.trim();
  const quantity=row.quantity.trim();
  if(!label) return '';
  return quantity?`${label} (${quantity})`:label;
}
const blankItem=(categoryId=1):ItemForm=>({name:'',description:'',price:500,category_id:categoryId,has_sizes:false,sizeRows:[newSizeRow()]});

export default function App(){
  const [token,setToken]=useState(loadSessionToken);
  const [session,setSession]=useState<Session|null>(null);
  const [identityError,setIdentityError]=useState(false);
  const [retry,setRetry]=useState(0);
  const identityRequest=useRef<AbortController|null>(null);
  const activeSession=useRef<Session|null>(null);

  function onLogout(){
    identityRequest.current?.abort();
    activeSession.current=null;
    saveSessionToken(null);
    setSession(null);
    setToken(null);
    setIdentityError(false);
  }

  useEffect(()=>{
    if(!token) return;
    const controller=new AbortController();
    identityRequest.current=controller;
    restoreSession(`${API}/api/auth/me`,token,fetch,controller.signal)
      .then(verified=>{
        if(controller.signal.aborted) return;
        if(!verified){onLogout();return;}
        activeSession.current=verified;
        saveSessionToken(token);
        setSession(verified);
      })
      .catch(()=>{if(!controller.signal.aborted) setIdentityError(true);});
    return ()=>controller.abort();
  },[token,retry]);

  if(!token) return <LoginScreen onLogin={setToken}/>;
  if(!session) return <div className="login-shell">
    <div className="login-card" role="status">
      {identityError ? <>
        <p>Could not verify your dashboard session.</p>
        <button className="button primary" onClick={()=>{setIdentityError(false);setRetry(n=>n+1);}}>Retry</button>
        <button className="button ghost" onClick={onLogout}>Sign out</button>
      </> : <p>Verifying your dashboard session…</p>}
    </div>
  </div>;
  const request=dashboardRequest(session.token,()=>activeSession.current===session,onLogout);
  if(session.role==='super') return <SuperAdmin request={request} onLogout={onLogout}/>;
  return <KitchenBoard session={session} request={request} onLogout={onLogout}/>;
}

function KitchenBoard({session,request,onLogout}:{session:ShopSession;request:DashboardRequest;onLogout:()=>void}){
  const restaurantId=session.restaurantId;
  const [page,setPage]=useState('Overview');
  const [items,setItems]=useState<MenuItem[]>([]);
  const [deals,setDeals]=useState<Deal[]>([]);
  const [categories,setCategories]=useState<Category[]>([]);
  const [orders,setOrders]=useState<Order[]>([]);
  const [summary,setSummary]=useState<Summary|null>(null);
  const [restaurant,setRestaurant]=useState(()=>({...session.restaurant}));
  const [conversations,setConversations]=useState<Conversation[]>([]);
  const [selectedKey,setSelectedKey]=useState(DEMO_KEY);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState('');
  const [query,setQuery]=useState('');
  const [message,setMessage]=useState('');
  const [sending,setSending]=useState(false);
  const [mobileNav,setMobileNav]=useState(false);
  const [toast,setToast]=useState('');
  const [editing,setEditing]=useState<MenuItem|'new'|null>(null);
  const [itemForm,setItemForm]=useState<ItemForm>(blankItem());
  const [newDeal,setNewDeal]=useState({name:'',description:'',price:2500});
  const [settingsForm,setSettingsForm]=useState({name:'',phone:'',address:'',delivery_fee:'250'});
  const [passkeyForm,setPasskeyForm]=useState({current:'',next:'',confirm:''});
  const [categoryName,setCategoryName]=useState('');
  const [aiStatus,setAiStatus]=useState<{active_provider?:string;active_model?:string;requests_today?:number;fallback_count?:number;rate_limit_errors?:number;last_success_at?:string}|null>(null);
  const [photos,setPhotos]=useState<MenuPhoto[]>([]);
  const [photoRevision,setPhotoRevision]=useState(0);
  const [photoCaption,setPhotoCaption]=useState('');
  const [waStatus,setWaStatus]=useState<WaLinkStatus|null>(null);
  const [waBusy,setWaBusy]=useState(false);
  const primed=useRef(false);
  const knownOrders=useRef<Set<number>>(new Set());

  const selected=useMemo(
    ()=>conversations.find(c=>c.customer_key===selectedKey) || {id:0,customer_key:selectedKey,handoff:false,messages:[] as ChatMsg[]},
    [conversations,selectedKey]
  );

  async function refresh(silent=false){
    if(!silent) setLoading(true);
    setError('');
    try{
      const [m,o,s,c,p]=await Promise.all([
        request(`${API}/api/menu?restaurant_id=${restaurantId}`),
        request(`${API}/api/orders?restaurant_id=${restaurantId}`),
        request(`${API}/api/reports/summary?restaurant_id=${restaurantId}`),
        request(`${API}/api/conversations?restaurant_id=${restaurantId}`),
        request(`${API}/api/admin/photos?restaurant_id=${restaurantId}`)
      ]);
      if(!m.ok||!o.ok||!s.ok||!c.ok) throw new Error('Backend did not respond. Run setup, then start.bat.');
      const md=await m.json();
      const nextOrders:Order[]=await o.json();
      const nextConvos:Conversation[]=await c.json();
      if(p.ok){
        const pd=await p.json();
        setPhotos(pd.photos||[]);
      }
      setRestaurant(md.restaurant);
      setItems(md.items);
      setDeals(md.deals||[]);
      setCategories(md.categories||[]);
      setSummary(await s.json());
      setConversations(nextConvos);
      if(!primed.current){
        primed.current=true;
        knownOrders.current=new Set(nextOrders.map(order=>order.id));
      }else{
        const fresh=nextOrders.filter(order=>!knownOrders.current.has(order.id));
        if(fresh.length){
          const newest=fresh[0];
          setToast(`New order ${newest.order_number} · ${money(newest.total,md.restaurant.currency)}`);
          ping();
          setTimeout(()=>setToast(''),5000);
        }
        knownOrders.current=new Set(nextOrders.map(order=>order.id));
      }
      setOrders(nextOrders);
    }catch(e){
      if(!silent) setError(e instanceof Error?e.message:'Could not connect to backend');
    }finally{
      if(!silent) setLoading(false);
    }
  }

  async function loadWhatsApp(silent=false){
    try{
      const r=await request(`${API}/api/admin/whatsapp/status?restaurant_id=${restaurantId}`);
      if(!r.ok) return;
      const d:WaLinkStatus=await r.json();
      setWaStatus(d);
      if(d.phone||d.status) setRestaurant(prev=>({...prev,whatsapp_status:d.status,whatsapp_phone:d.phone||''}));
    }catch{ if(!silent) setWaStatus(null); }
  }

  async function resumeWhatsApp(silent=false){
    if(!silent) setWaBusy(true);
    try{
      const r=await request(`${API}/api/admin/whatsapp/resume?restaurant_id=${restaurantId}`,{
        method:'POST'
      });
      const d=await r.json();
      if(!r.ok){
        if(!silent) setToast(typeof d.detail==='string'?d.detail:'Could not reconnect WhatsApp');
        return;
      }
      setWaStatus(d);
      if(!silent){
        if(d.status==='connected') setToast('WhatsApp reconnected for this shop.');
        else if(d.error && d.status!=='reconnecting') setToast(d.error);
        else if(d.status==='reconnecting') setToast('Finishing link… keep this page open ~30s.');
      }
    }finally{ if(!silent) setWaBusy(false)}
  }

  async function connectWhatsApp(force=false){
    setWaBusy(true);
    if(force) setWaStatus(prev=>({restaurant_id:restaurantId,status:'pairing',qr_data_url:prev?.qr_data_url||''}));
    else setWaStatus(prev=>({restaurant_id:restaurantId,status:'reconnecting',qr_data_url:''}));
    try{
      const url=force
        ? `${API}/api/admin/whatsapp/connect?restaurant_id=${restaurantId}&force=true`
        : `${API}/api/admin/whatsapp/resume?restaurant_id=${restaurantId}`;
      const r=await request(url,{method:'POST'});
      const d=await r.json();
      if(!r.ok){setToast(typeof d.detail==='string'?d.detail:'Could not start WhatsApp pairing');await loadWhatsApp(true);return;}
      setWaStatus(d);
      if(d.error && d.status!=='connected') setToast(d.error);
      else if(d.qr_data_url && d.status==='pairing') setToast('Scan the QR with the shop WhatsApp (Linked devices).');
      else if(d.status==='connected') setToast('WhatsApp linked for this shop.');
      else if(force) setToast('Generating QR… keep this page open.');
      else setToast('Reconnecting saved session… keep this page open.');
    }finally{setWaBusy(false)}
  }

  async function resetWhatsApp(){
    if(!confirm('Clear the saved WhatsApp session on this server? Use this if connection keeps dropping (440). Then remove extra Linked devices on the phone and use Link new device (QR).')) return;
    setWaBusy(true);
    try{
      const r=await request(`${API}/api/admin/whatsapp/reset?restaurant_id=${restaurantId}`,{
        method:'POST'
      });
      const d=await r.json();
      if(!r.ok){setToast(typeof d.detail==='string'?d.detail:'Could not clear session');return;}
      setWaStatus(d);
      setRestaurant(prev=>({...prev,whatsapp_status:'disconnected',whatsapp_phone:''}));
      setToast('Saved session cleared. Tap Link new device (QR) after cleaning Linked devices on the phone.');
    }finally{setWaBusy(false)}
  }

  async function disconnectWhatsApp(){
    if(!confirm('Disconnect WhatsApp for this shop? Customers will not reach the bot until you scan again.')) return;
    setWaBusy(true);
    try{
      const r=await request(`${API}/api/admin/whatsapp/disconnect?restaurant_id=${restaurantId}`,{
        method:'POST'
      });
      const d=await r.json();
      if(!r.ok){setToast(typeof d.detail==='string'?d.detail:'Disconnect failed');return;}
      setWaStatus(d);
      setToast('WhatsApp disconnected for this shop.');
    }finally{setWaBusy(false)}
  }

  useEffect(()=>{
    refresh();
    loadWhatsApp(true);
    const t=setInterval(()=>refresh(true),8000);
    return()=>clearInterval(t);
  },[]);

  useEffect(()=>{
    if(page!=='WhatsApp') return;
    loadWhatsApp(true);
    const ms=(waStatus?.status==='pairing'||waStatus?.status==='reconnecting')&&!waStatus?.qr_data_url?800:2500;
    const poll=setInterval(()=>loadWhatsApp(true),ms);
    return()=>clearInterval(poll);
  },[page,restaurantId,waStatus?.status,waStatus?.qr_data_url]);

  useEffect(()=>{
    setSettingsForm({
      name:restaurant.name||'',
      phone:restaurant.phone||'',
      address:restaurant.address||'',
      delivery_fee:restaurant.delivery_fee||'0'
    });
  },[restaurant.name,restaurant.phone,restaurant.address,restaurant.delivery_fee]);

  useEffect(()=>{
    if(page!=='Settings') return;
    let cancelled=false;
    request(`${API}/api/admin/ai-status?restaurant_id=${restaurantId}`)
      .then(r=>r.ok?r.json():null)
      .then(data=>{ if(!cancelled && data) setAiStatus(data); })
      .catch(()=>{});
    return ()=>{ cancelled=true; };
  },[page,restaurantId,request]);

  const filteredOrders=useMemo(
    ()=>orders.filter(o=>(o.order_number+' '+o.customer_name+' '+o.status).toLowerCase().includes(query.toLowerCase())),
    [orders,query]
  );

  async function sendChat(preset?:string){
    const text=(preset??message).trim();
    if(!text||sending) return;
    setMessage('');
    setSending(true);
    try{
      const isDemo=selected.customer_key===DEMO_KEY;
      const url=isDemo || !selected.id
        ? `${API}/api/chat`
        : `${API}/api/conversations/${selected.id}/reply?restaurant_id=${restaurantId}`;
      const body=isDemo || !selected.id
        ? shopChatBody(session,text,selected.customer_key||DEMO_KEY)
        : {message:text};
      const r=await request(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      const d=await r.json();
      if(!r.ok) throw new Error(d.detail||'Send failed');
      await refresh(true);
    }catch(e){
      setToast(e instanceof Error?e.message:'Could not send message');
      setTimeout(()=>setToast(''),4000);
    }finally{
      setSending(false);
    }
  }

  async function changeStatus(o:Order,status:string){
    try{
      const r=await request(`${API}/api/orders/${o.id}/status?restaurant_id=${restaurantId}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({status})});
      const d=await r.json();
      if(!r.ok) throw new Error(d.detail||'Status update failed');
      await refresh(true);
    }catch(e){
      alert(e instanceof Error?e.message:'Could not update order');
    }
  }

  function openCreate(){
    setItemForm(blankItem(categories[0]?.id||1));
    setEditing('new');
  }
  function openEdit(item:MenuItem){
    const sizes=item.sizes||{};
    const sizeRows=Object.entries(sizes).map(([label,price])=>{
      const match=label.match(/^(.*)\s+\(([^)]+)\)$/);
      return match?newSizeRow(match[1],Number(price)||0,match[2]):newSizeRow(label,Number(price)||0);
    });
    setItemForm({
      name:item.name,
      description:item.description,
      price:Number(item.price)||0,
      category_id:item.category_id||categories[0]?.id||1,
      has_sizes:sizeRows.length>0,
      sizeRows:sizeRows.length?sizeRows:[newSizeRow()]
    });
    setEditing(item);
  }

  function updateSizeRow(id:string,patch:Partial<SizeRow>){
    setItemForm(form=>({...form,sizeRows:form.sizeRows.map(row=>row.id===id?{...row,...patch}:row)}));
  }

  function addSizeRow(){
    setItemForm(form=>({...form,has_sizes:true,sizeRows:[...form.sizeRows,newSizeRow()]}));
  }

  function removeSizeRow(id:string){
    setItemForm(form=>{
      const sizeRows=form.sizeRows.filter(row=>row.id!==id);
      return {...form,sizeRows:sizeRows.length?sizeRows:[newSizeRow()]};
    });
  }

  async function saveItem(e:React.FormEvent){
    e.preventDefault();
    const sizes=itemForm.has_sizes
      ? Object.fromEntries(
          itemForm.sizeRows
            .map(row=>[sizeKey(row),Number(row.price)||0] as const)
            .filter(([label])=>label)
        )
      : {};
    if(itemForm.has_sizes && !Object.keys(sizes).length){
      alert('Add at least one size name and price, or turn off multiple sizes.');
      return;
    }
    const firstSizePrice=Number(Object.values(sizes)[0]||itemForm.price)||0;
    const payload={name:itemForm.name,description:itemForm.description,price:itemForm.has_sizes?firstSizePrice:itemForm.price,category_id:itemForm.category_id,sizes,available:true};
    const isNew=editing==='new';
    const url=isNew
      ? `${API}/api/admin/menu?restaurant_id=${restaurantId}`
      : `${API}/api/admin/menu/${(editing as MenuItem).id}?restaurant_id=${restaurantId}`;
    const res=await request(url,{method:isNew?'POST':'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    if(!res.ok){alert('Could not save menu item');return;}
    setEditing(null);
    await refresh(true);
  }

  async function addCategory(e:React.FormEvent){
    e.preventDefault();
    const name=categoryName.trim();
    if(!name) return;
    const res=await request(`${API}/api/admin/categories?restaurant_id=${restaurantId}`,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({name})
    });
    const data=await res.json().catch(()=>({}));
    if(!res.ok){
      const detail=data.detail;
      alert(typeof detail==='string'?detail:'Could not add category');
      return;
    }
    setCategoryName('');
    await refresh(true);
    setToast(`Category “${data.name}” added. You can put items in it now.`);
    setTimeout(()=>setToast(''),4000);
  }

  async function disableItem(itemId:number){
    if(!confirm('Disable this item on the live menu?')) return;
    await request(`${API}/api/admin/menu/${itemId}?restaurant_id=${restaurantId}`,{method:'DELETE'});
    await refresh(true);
  }

  async function handleCreateDeal(e:React.FormEvent){
    e.preventDefault();
    const res=await request(`${API}/api/admin/deals?restaurant_id=${restaurantId}`,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...newDeal,items_snapshot:[{name:newDeal.name,description:newDeal.description}]})
    });
    if(res.ok){
      setNewDeal({name:'',description:'',price:2500});
      await refresh(true);
    }else alert('Failed to create deal');
  }

  async function disableDeal(dealId:number){
    await request(`${API}/api/admin/deals/${dealId}?restaurant_id=${restaurantId}`,{method:'DELETE'});
    await refresh(true);
  }

  async function saveSettings(e:React.FormEvent){
    e.preventDefault();
    const body:Record<string,unknown>={
      name:settingsForm.name,
      phone:settingsForm.phone,
      address:settingsForm.address,
      delivery_fee:parseFloat(settingsForm.delivery_fee)||0
    };
    const res=await request(`${API}/api/admin/restaurant?restaurant_id=${restaurantId}`,{
      method:'PATCH',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify(body)
    });
    if(!res.ok){alert('Could not save settings');return;}
    const updated=await res.json();
    setRestaurant(updated);
    setToast('Restaurant settings saved');
    setTimeout(()=>setToast(''),3000);
  }

  async function changePasskey(e:React.FormEvent){
    e.preventDefault();
    const current=passkeyForm.current.trim();
    const next=passkeyForm.next.trim();
    const confirm=passkeyForm.confirm.trim();
    if(next.length<4){alert('New passkey must be at least 4 characters');return;}
    if(next!==confirm){alert('New passkey does not match');return;}
    const res=await request(`${API}/api/admin/restaurant/passkey?restaurant_id=${restaurantId}`,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({current_code:current,new_code:next})
    });
    const data=await res.json().catch(()=>({}));
    if(!res.ok){
      const detail=data.detail;
      alert(typeof detail==='string'?detail:'Could not change passkey');
      return;
    }
    setPasskeyForm({current:'',next:'',confirm:''});
    setToast('Passkey changed. Use the new one the next time you sign in.');
    setTimeout(()=>setToast(''),4000);
  }

  async function toggleHandoff(convo:Conversation,handoff:boolean){
    if(!convo.id) return;
    await request(`${API}/api/conversations/${convo.id}/handoff?restaurant_id=${restaurantId}`,{
      method:'PATCH',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({handoff})
    });
    await refresh(true);
  }

  async function uploadPhoto(file:File){
    const data=new FormData();
    data.append('file',file);
    data.append('caption',photoCaption.trim());
    const uploaded=await uploadPhotoAndRefresh(request,API,restaurantId,data,async()=>{
      setPhotoCaption('');
      await refresh(true);
      setPhotoRevision(revision=>revision+1);
    });
    if(!uploaded){alert('Could not upload photo');return;}
    setToast('Menu photo added. WhatsApp will send this on “menu”.');
    setTimeout(()=>setToast(''),4000);
  }

  async function deletePhoto(file:string){
    if(!confirm('Remove this menu photo from WhatsApp?')) return;
    await request(`${API}/api/admin/photos/${encodeURIComponent(file)}?restaurant_id=${restaurantId}`,{
      method:'DELETE'
    });
    await refresh(true);
  }

  const nav=[
    {label:'Overview',icon:LayoutDashboard},
    {label:'Live Orders',icon:ClipboardList},
    {label:'Menu',icon:Utensils},
    {label:'Photos',icon:ImageIcon},
    {label:'WhatsApp',icon:Smartphone},
    {label:'Deals',icon:Flame},
    {label:'Conversations',icon:MessageCircle},
    {label:'Reports',icon:TrendingUp},
    {label:'Settings',icon:Settings}
  ];

  const waiting=conversations.filter(c=>c.handoff).length;
  const chatMessages=selected.messages||[];
  const isDemoThread=selected.customer_key===DEMO_KEY;

  return <div className="app-shell">
    {toast&&<div className="toast"><Bell size={15}/>{toast}</div>}

    <aside className={`sidebar ${mobileNav?'show':''}`}>
      <div className="brand">
        <div className="brand-mark"><Utensils size={18}/></div>
        <div><b>Kitchen Board</b><span>Restaurant AI prototype</span></div>
        <button className="icon-button mobile-close" onClick={()=>setMobileNav(false)}><X size={18}/></button>
      </div>
      <div className="restaurant-chip">
        <div className="avatar ink">{initials(restaurant.name)}</div>
        <div><b>{restaurant.name}</b><span>{restaurant.currency} · shop access</span></div>
      </div>
      <nav>{nav.map(n=>(
        <button key={n.label} className={`nav-item ${page===n.label?'active':''}`} onClick={()=>{setPage(n.label);setMobileNav(false)}}>
          <n.icon size={17}/>
          <span>{n.label}</span>
          {n.label==='Live Orders'&&summary?.active_orders?<em>{summary.active_orders}</em>:null}
          {n.label==='Conversations'&&waiting?<em className="warn">{waiting}</em>:null}
          {n.label==='WhatsApp'&&restaurant.whatsapp_status==='connected'?<em className="ok-dot"/>:(n.label==='WhatsApp'&&(waStatus?.status==='pairing'||restaurant.whatsapp_status==='pairing')?<em className="warn">QR</em>:null)}
        </button>
      ))}</nav>
      <div className="sidebar-foot">
        <div className="hint-card">
          <Bot size={16}/>
          <b>Bot + staff inbox</b>
          <p>WhatsApp threads land here. Prices always come from the menu, not the model.</p>
        </div>
      </div>
    </aside>

    {mobileNav&&<div className="scrim" onClick={()=>setMobileNav(false)}/>}

    <main className="main-area">
      <header className="topbar">
        <div className="top-left">
          <button className="icon-button mobile-menu" onClick={()=>setMobileNav(true)}><Menu size={20}/></button>
          <div>
            <div className="eyebrow">Tonight’s board</div>
            <strong>{page}</strong>
          </div>
        </div>
        <div className="top-actions">
          <span className="live-pill"><i/> Live</span>
          <span className="pill">This shop only</span>
          <button className="icon-button" title="Refresh" onClick={()=>refresh(false)}><RefreshCw size={16} className={loading?'spin':''}/></button>
          <button className="icon-button" title="Sign out" onClick={onLogout}><LogOut size={16}/></button>
        </div>
      </header>

      <div className="content">
        {error&&<div className="alert"><b>Backend offline</b><span>{error}</span></div>}

        {page==='Overview'&&<>
          <div className="hero">
            <div>
              <h1>{restaurant.name}</h1>
              <p>A calm operations board for WhatsApp orders, kitchen status, and the live menu — all in one place.</p>
            </div>
            <div className="hero-actions">
              <button className="button ghost" onClick={()=>refresh(false)}><RefreshCw size={15}/> Refresh</button>
              <button className="button primary" onClick={()=>setPage('Conversations')}><MessageCircle size={15}/> Open inbox</button>
            </div>
          </div>
          <div className="metric-grid">
            <Metric label="Orders" value={summary?.orders??'—'} hint="All recorded" icon={<ShoppingBag size={18}/>}/>
            <Metric label="On the board" value={summary?.active_orders??'—'} hint="Need a status change" icon={<Clock3 size={18}/>}/>
            <Metric label="Taken" value={summary?money(summary.gross_order_value,summary.currency):'—'} hint="Excludes cancelled" icon={<CircleDollarSign size={18}/>}/>
            <Metric label="Confirmed" value={summary?.completed_orders??'—'} hint="Customer confirmed tonight" icon={<CheckCircle2 size={18}/>}/>
          </div>
          <div className="split">
            <section className="panel grow">
              <div className="panel-heading">
                <div><h2>Latest tickets</h2><p>Newest five orders</p></div>
                <button className="text-btn" onClick={()=>setPage('Live Orders')}>Full queue</button>
              </div>
              <OrderTable orders={orders.slice(0,5)} currency={restaurant.currency} onStatus={changeStatus}/>
            </section>
            <section className="panel side">
              <div className="panel-heading"><div><h2>Jump in</h2><p>Typical demo path</p></div></div>
              <button className="jump" onClick={()=>setPage('Conversations')}><MessageCircle size={16}/><span><b>Try the bot</b><small>Menu, cart, confirm</small></span></button>
              <button className="jump" onClick={()=>setPage('Menu')}><Utensils size={16}/><span><b>Edit the menu</b><small>Add, change, or disable items</small></span></button>
              <button className="jump" onClick={()=>setPage('Live Orders')}><ClipboardList size={16}/><span><b>Work the queue</b><small>Pending → confirmed</small></span></button>
            </section>
          </div>
        </>}

        {page==='Live Orders'&&<section className="panel">
          <div className="panel-heading">
            <div><h2>Order queue</h2><p>{orders.length} tickets on file · move each one through the kitchen</p></div>
            <div className="search-box"><Search size={15}/><input placeholder="Search ticket, customer, or status" value={query} onChange={e=>setQuery(e.target.value)}/></div>
          </div>
          <OrderTable orders={filteredOrders} currency={restaurant.currency} onStatus={changeStatus} full/>
        </section>}

        {page==='Menu'&&<>
          <div className="hero">
            <div>
              <h1>Menu</h1>
              <p>WhatsApp matching and bills use exactly these items, sizes, and prices.</p>
            </div>
            <div className="hero-actions">
              <form className="category-add" onSubmit={addCategory}>
                <input value={categoryName} onChange={e=>setCategoryName(e.target.value)} placeholder="New category" maxLength={100} aria-label="New category"/>
                <button className="button ghost" type="submit" disabled={!categoryName.trim()}>Add category</button>
              </form>
              <button className="button primary" onClick={openCreate}><Plus size={15}/> Add item</button>
            </div>
          </div>
          {(() => {
            const grouped=categories.map(category=>({
              key:`cat-${category.id}`,
              name:category.name,
              rows:items.filter(item=>item.category_id===category.id || item.category===category.name)
            }));
            const seen=new Set(grouped.flatMap(group=>group.rows.map(item=>item.id)));
            const leftover=items.filter(item=>!seen.has(item.id));
            const sections=leftover.length?[...grouped,{key:'other',name:'Other',rows:leftover}]:grouped;
            if(!sections.length) return <div className="empty">No live items. Add a category, then add an item.</div>;
            return sections.map(section=>(
              <section key={section.key}>
                <div className="section-kicker">{section.name}</div>
                {!section.rows.length&&<p className="muted category-empty">No items in this category yet.</p>}
                <div className="menu-grid">
                  {section.rows.map(item=>(
                    <article className="menu-card" key={item.id}>
                      <div className="menu-card-top">
                        <span className="chip">{item.category||section.name}</span>
                        <div className="row-actions">
                          <button className="icon-button" title="Edit" onClick={()=>openEdit(item)}><Pencil size={15}/></button>
                          <button className="icon-button danger" title="Disable" onClick={()=>disableItem(item.id)}><Trash2 size={15}/></button>
                        </div>
                      </div>
                      <h3>{item.name}</h3>
                      <p>{item.description||'No description yet.'}</p>
                      <ItemPrice item={item} currency={restaurant.currency}/>
                    </article>
                  ))}
                </div>
              </section>
            ));
          })()}
        </>}

        {page==='Photos'&&<>
          <div className="hero">
            <div>
              <h1>Menu photos</h1>
              <p>These pictures are sent on WhatsApp when a customer types menu. Replace them any time.</p>
            </div>
          </div>
          <section className="panel">
            <div className="panel-heading"><div><h2>Upload a page</h2><p>JPG, PNG, or WebP · under 8 MB</p></div></div>
            <form className="stack" onSubmit={e=>e.preventDefault()}>
              <label>Caption<input value={photoCaption} onChange={e=>setPhotoCaption(e.target.value)} placeholder="Pizzas and burgers"/></label>
              <label>Image file
                <input type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>{const file=e.target.files?.[0]; if(file) uploadPhoto(file); e.target.value='';}}/>
              </label>
            </form>
          </section>
          <div className="photo-grid">
            {photos.map(photo=>(
              <article className="photo-card" key={photo.file}>
                <PhotoPreview key={photoRevision} photo={photo} restaurantId={restaurantId} request={request}/>
                <div>
                  <b>{photo.caption||photo.file}</b>
                  <button className="icon-button danger" onClick={()=>deletePhoto(photo.file)}><Trash2 size={15}/></button>
                </div>
              </article>
            ))}
            {!photos.length&&<div className="empty">No menu photos yet. Upload the pages customers should see.</div>}
          </div>
        </>}

        {page==='WhatsApp'&&<>
          <div className="hero">
            <div>
              <h1>WhatsApp for this shop</h1>
              <p>Each restaurant uses its own number. Scan once here — orders and menu replies use <b>this</b> shop only.</p>
            </div>
          </div>
          <section className="panel narrow wa-panel">
            <div className="panel-heading">
              <div><h2>Connection</h2><p>Restaurant #{restaurantId} · {restaurant.name}</p></div>
              <span className={`wa-pill ${(waStatus?.status||restaurant.whatsapp_status||'disconnected').replace(/\s+/g,'')}`}>
                {waStatus?.status||restaurant.whatsapp_status||'disconnected'}
              </span>
            </div>
            {(waStatus?.status==='connected'||restaurant.whatsapp_status==='connected')&&(
              <p className="wa-connected">Linked number: <b>{waStatus?.phone||restaurant.whatsapp_phone||'—'}</b></p>
            )}
            {(waStatus?.status==='conflict'||waStatus?.error)&&(
              <div className="alert"><b>{waStatus?.status==='conflict'?'Number already in use': 'Connection issue'}</b><span>{waStatus?.error}</span></div>
            )}
            {waStatus?.status==='offline'&&(
              <div className="alert"><b>Gateway offline</b><span>Start the WhatsApp gateway (start.bat) on this server, then try again.</span></div>
            )}
            {(waStatus?.status==='reconnecting'||restaurant.whatsapp_status==='reconnecting')&&!waStatus?.qr_data_url&&(
              <div className="wa-qr-wrap wa-qr-loading">
                <div className="wa-spinner"/>
                <p>{waStatus?.post_scan
                  ? 'Phone linked — finishing on this server (step 2/2). Keep this page open 5–20 seconds…'
                  : 'Restoring your saved WhatsApp link…'}</p>
                {waStatus?.error&&<p className="wa-hint">{waStatus.error}</p>}
              </div>
            )}
            {(waStatus?.status==='pairing'||restaurant.whatsapp_status==='pairing')&&!waStatus?.qr_data_url&&(
              <div className="wa-qr-wrap wa-qr-loading">
                <div className="wa-spinner"/>
                <p>{waBusy?'Starting pairing…':'Generating QR… WhatsApp → Linked devices → Link a device.'}</p>
                {waStatus?.error&&<p className="wa-hint">{waStatus.error}</p>}
              </div>
            )}
            {waStatus?.qr_data_url&&waStatus?.status==='pairing'&&(
              <div className="wa-qr-wrap">
                <img src={waStatus.qr_data_url} alt="WhatsApp QR code" className="wa-qr"/>
                <p>WhatsApp → Linked devices → Link a device → scan this code.</p>
              </div>
            )}
            <div className="wa-actions">
              {waStatus?.status!=='connected'&&restaurant.whatsapp_status!=='connected'&&(
                <>
                  <button className="button primary" type="button" disabled={waBusy||waStatus?.status==='pairing'||waStatus?.status==='reconnecting'} onClick={()=>connectWhatsApp(false)}>
                    {waStatus?.status==='reconnecting'?'Reconnecting…':'Reconnect saved link'}
                  </button>
                  <button className="button ghost" type="button" disabled={waBusy} onClick={()=>connectWhatsApp(true)}>
                    {waStatus?.status==='pairing'&&!waStatus?.qr_data_url?'Show QR code':'Link new device (QR)'}
                  </button>
                </>
              )}
              <button className="button ghost" type="button" disabled={waBusy} onClick={()=>loadWhatsApp()}>Refresh status</button>
              <button className="button ghost danger-text" type="button" disabled={waBusy} onClick={resetWhatsApp}>Clear saved session</button>
              {(waStatus?.status==='connected'||restaurant.whatsapp_status==='connected')&&(
                <button className="button ghost danger-text" type="button" disabled={waBusy} onClick={disconnectWhatsApp}>Disconnect</button>
              )}
            </div>
            <ul className="wa-notes">
              <li>One WhatsApp number per restaurant — the same number cannot be linked to two shops.</li>
              <li>Customers message the number you scan; the bot loads menu, deals, and photos for this shop only.</li>
              <li>If you log out on the phone, come back here and connect again.</li>
              <li>If the connection flaps (440 / reconnecting loop), tap <b>Clear saved session</b>, remove all “Restaurant” entries under Linked devices on the phone, then <b>Link new device (QR)</b> once. Only one gateway should run (port 8001).</li>
            </ul>
          </section>
        </>}

        {page==='Deals'&&<>
          <div className="hero">
            <div>
              <h1>Deals</h1>
              <p>Bundle offers that appear in the short WhatsApp menu and on this board.</p>
            </div>
          </div>
          <div className="split">
          <section className="panel">
            <div className="panel-heading"><div><h2>New deal</h2><p>Shows up in the short WhatsApp menu</p></div></div>
            <form className="stack" onSubmit={handleCreateDeal}>
              <input required placeholder="Family Deal" value={newDeal.name} onChange={e=>setNewDeal({...newDeal,name:e.target.value})}/>
              <textarea required placeholder="2 large pizzas + drink" value={newDeal.description} onChange={e=>setNewDeal({...newDeal,description:e.target.value})}/>
              <input type="number" required placeholder="Price" value={newDeal.price} onChange={e=>setNewDeal({...newDeal,price:parseFloat(e.target.value)||0})}/>
              <button className="button primary" type="submit"><Flame size={15}/> Publish deal</button>
            </form>
          </section>
          <section className="panel">
            <div className="panel-heading"><div><h2>Live deals</h2><p>{deals.length} published</p></div></div>
            <div className="deal-list">
              {deals.map(deal=>(
                <div className="deal-row" key={deal.id}>
                  <div>
                    <b>{deal.name}</b>
                    <small>{deal.description}</small>
                  </div>
                  <strong>{money(deal.price,restaurant.currency)}</strong>
                  <button className="icon-button danger" onClick={()=>disableDeal(deal.id)}><Trash2 size={14}/></button>
                </div>
              ))}
              {!deals.length&&<p className="muted">No deals yet.</p>}
            </div>
          </section>
          </div>
        </>}

        {page==='Conversations'&&<div className="inbox">
          <aside className="thread-list">
            <div className="thread-head">
              <h2>Inbox</h2>
              <button className="text-btn" onClick={()=>setSelectedKey(DEMO_KEY)}>New test chat</button>
            </div>
            <button className={`thread ${selectedKey===DEMO_KEY?'active':''}`} onClick={()=>setSelectedKey(DEMO_KEY)}>
              <div className="avatar">DB</div>
              <div>
                <b>Dashboard test</b>
                <small>Safe local customer</small>
              </div>
            </button>
            {conversations.filter(c=>c.customer_key!==DEMO_KEY).map(c=>{
              const last=c.messages?.[c.messages.length-1]?.content||'No messages yet';
              return (
              <button key={c.id} className={`thread ${selectedKey===c.customer_key?'active':''}`} onClick={()=>setSelectedKey(c.customer_key)}>
                <div className="avatar">{c.customer_key.slice(-2)}</div>
                <div>
                  <b>{c.customer_key}</b>
                  <small>{c.handoff?'Waiting for staff · '+last:last}</small>
                </div>
                {c.handoff&&<span className="dot"/>}
              </button>
            )})}
          </aside>
          <section className="panel chat-panel">
            <div className="chat-header">
              <div className="chat-who">
                <div className="avatar">{isDemoThread?'DB':selected.customer_key.slice(-2)}</div>
                <div>
                  <b>{isDemoThread?'Dashboard test':'WhatsApp · '+selected.customer_key}</b>
                  <span>{isDemoThread?'Safe local customer · bot replies here':selected.handoff?'Staff has the thread':'Bot is answering'}</span>
                </div>
              </div>
              {!isDemoThread&&selected.id>0&&(
                <button className="button ghost" onClick={()=>toggleHandoff(selected,!selected.handoff)}>
                  {selected.handoff?'Resume bot':'Take over'}
                </button>
              )}
            </div>
            <div className="chat-messages">
              {chatMessages.map((m,i)=>(
                <div key={i} className={`bubble-row ${m.role==='user'?'out':''}`}>
                  <div className="who">{m.role==='user'?'Customer':m.staff?'Staff':'Bot'}</div>
                  <div className="bubble">{m.content}{m.provider ? <div className="muted">Answered by {m.provider}{m.model ? ` · ${m.model}` : ''}</div> : null}</div>
                  {m.poll?.options?.length&&isDemoThread&&i===chatMessages.length-1&&(
                    <div className="poll">
                      <b>{m.poll.question}</b>
                      {m.poll.options.map(opt=>(
                        <button key={opt} type="button" disabled={sending} onClick={()=>sendChat(opt)}>{opt}</button>
                      ))}
                    </div>
                  )}
                </div>
              ))}
              {!chatMessages.length&&<div className="empty-chat">Say “pizza”, “menu”, or “1 large margherita”.</div>}
              {sending&&<div className="typing">Sending…</div>}
            </div>
            {isDemoThread&&<div className="chips">{['pizza','menu','1 large margherita','delivery','confirm','human agent'].map(s=><button key={s} onClick={()=>setMessage(s)}>{s}</button>)}</div>}
            <form className="composer" onSubmit={e=>{e.preventDefault();sendChat()}}>
              <input value={message} onChange={e=>setMessage(e.target.value)} placeholder={isDemoThread?'Type as the customer…':'Reply as staff…'}/>
              <button className="send" disabled={sending||!message.trim()}><Send size={16}/></button>
            </form>
          </section>
        </div>}

        {page==='Reports'&&<>
          <div className="hero">
            <div>
              <h1>Reports</h1>
              <p>A simple read of tonight’s totals from the order table — not payment-confirmed.</p>
            </div>
          </div>
          <div className="metric-grid">
            <Metric label="Orders" value={summary?.orders??'—'} hint="Stored records" icon={<ShoppingBag size={18}/>}/>
            <Metric label="Confirmed" value={summary?.completed_orders??'—'} hint="Confirmed tickets" icon={<CheckCircle2 size={18}/>}/>
            <Metric label="Gross" value={summary?money(summary.gross_order_value,summary.currency):'—'} hint="Not payment-confirmed" icon={<CircleDollarSign size={18}/>}/>
            <Metric label="Active" value={summary?.active_orders??'—'} hint="Still open" icon={<Clock3 size={18}/>}/>
          </div>
          <section className="panel">
            <div className="panel-heading"><div><h2>Recent totals</h2><p>From the order table</p></div></div>
            <div className="report-list">
              {orders.slice(0,10).map(o=>(
                <div className="report-row" key={o.id}>
                  <span>{o.order_number}</span>
                  <div className="bar"><i style={{width:`${Math.max(6,Math.min(100,Number(o.total)/(Math.max(1,...orders.map(x=>Number(x.total)))||1)*100))}%`}}/></div>
                  <b>{money(o.total,restaurant.currency)}</b>
                </div>
              ))}
              {!orders.length&&<p className="muted">No orders yet.</p>}
            </div>
          </section>
        </>}

        {page==='Settings'&&<>
          <div className="hero">
            <div>
              <h1>Settings</h1>
              <p>Restaurant details, and the passkey staff use to open this board.</p>
            </div>
          </div>
          <section className="panel narrow">
          <div className="panel-heading"><div><h2>Assistant</h2><p>Groq answers first. Gemini and then Ollama are used only if the one before it fails.</p></div></div>
          <p className="muted">Last reply: {aiStatus?.active_provider||'—'} {aiStatus?.active_model?`· ${aiStatus.active_model}`:''}</p>
          <p className="muted">Requests today: {aiStatus?.requests_today??'—'} · Fallbacks: {aiStatus?.fallback_count??0} · Rate limits: {aiStatus?.rate_limit_errors??0}</p>
          </section>
          <section className="panel narrow">
          <div className="panel-heading"><div><h2>Restaurant profile</h2><p>These details show on the board and in customer messages</p></div></div>
          <form className="stack" onSubmit={saveSettings}>
            <label>Name<input value={settingsForm.name} onChange={e=>setSettingsForm({...settingsForm,name:e.target.value})} required/></label>
            <label>Phone<input value={settingsForm.phone} onChange={e=>setSettingsForm({...settingsForm,phone:e.target.value})}/></label>
            <label>Address<textarea value={settingsForm.address} onChange={e=>setSettingsForm({...settingsForm,address:e.target.value})}/></label>
            <label>Delivery fee ({restaurant.currency})<input type="number" value={settingsForm.delivery_fee} onChange={e=>setSettingsForm({...settingsForm,delivery_fee:e.target.value})}/></label>
            <button className="button primary" type="submit">Save settings</button>
          </form>
        </section>
        <section className="panel narrow">
          <div className="panel-heading"><div><h2>Portal passkey</h2><p>This is the code your staff enter on the sign-in screen. The current one is required.</p></div></div>
          <form className="stack" onSubmit={changePasskey}>
            <label>Current passkey
              <input type="password" autoComplete="current-password" value={passkeyForm.current} onChange={e=>setPasskeyForm({...passkeyForm,current:e.target.value})} required/>
            </label>
            <label>New passkey
              <input type="password" autoComplete="new-password" minLength={4} value={passkeyForm.next} onChange={e=>setPasskeyForm({...passkeyForm,next:e.target.value})} placeholder="At least 4 characters" required/>
            </label>
            <label>Confirm new passkey
              <input type="password" autoComplete="new-password" minLength={4} value={passkeyForm.confirm} onChange={e=>setPasskeyForm({...passkeyForm,confirm:e.target.value})} required/>
            </label>
            <button className="button primary" type="submit">Change passkey</button>
          </form>
        </section>
        </>}
      </div>
    </main>

    {editing&&<div className="modal-scrim" onClick={()=>setEditing(null)}>
      <form className="modal" onClick={e=>e.stopPropagation()} onSubmit={saveItem}>
        <div className="panel-heading">
          <div><h2>{editing==='new'?'Add menu item':'Edit menu item'}</h2><p>Changes apply to WhatsApp matching immediately</p></div>
          <button type="button" className="icon-button" onClick={()=>setEditing(null)}><X size={16}/></button>
        </div>
        <div className="stack">
          <input required placeholder="Item name" value={itemForm.name} onChange={e=>setItemForm({...itemForm,name:e.target.value})}/>
          <textarea placeholder="Description" value={itemForm.description} onChange={e=>setItemForm({...itemForm,description:e.target.value})}/>
          <div className="two">
            {!itemForm.has_sizes&&<label>Price<input type="number" required value={itemForm.price} onChange={e=>setItemForm({...itemForm,price:parseFloat(e.target.value)||0})}/></label>}
            <label>Category
              <select value={itemForm.category_id} onChange={e=>setItemForm({...itemForm,category_id:Number(e.target.value)})}>
                {categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </label>
          </div>
          <label className="check"><input type="checkbox" checked={itemForm.has_sizes} onChange={e=>setItemForm({...itemForm,has_sizes:e.target.checked,sizeRows:itemForm.sizeRows.length?itemForm.sizeRows:[newSizeRow()]})}/> Multiple sizes and prices</label>
          {itemForm.has_sizes&&<div className="size-editor">
            <p className="size-editor-hint">Type each size and quantity yourself. Add or remove rows as needed — nothing is limited to three.</p>
            {itemForm.sizeRows.map((row,index)=>(
              <div className="size-row" key={row.id}>
                <input placeholder={`Size ${index+1} (Regular, Family, Bottle)`} value={row.label} onChange={e=>updateSizeRow(row.id,{label:e.target.value})}/>
                <input placeholder="Qty (6 pcs, 1.5L)" value={row.quantity} onChange={e=>updateSizeRow(row.id,{quantity:e.target.value})}/>
                <input type="number" min={0} placeholder="Price" value={row.price||''} onChange={e=>updateSizeRow(row.id,{price:parseFloat(e.target.value)||0})}/>
                <button type="button" className="icon-button danger" title="Remove size" onClick={()=>removeSizeRow(row.id)} disabled={itemForm.sizeRows.length===1}><Trash2 size={15}/></button>
              </div>
            ))}
            <button type="button" className="button ghost" onClick={addSizeRow}><Plus size={15}/> Add another size</button>
          </div>}
          <button className="button primary" type="submit">{editing==='new'?'Add item':'Save changes'}</button>
        </div>
      </form>
    </div>}
  </div>
}

function ItemPrice({item,currency}:{item:MenuItem;currency:string}){
  const sizes=Object.entries(item.sizes||{});
  if(sizes.length){
    return <div className="price-sizes">{sizes.map(([label,price])=>(
      <span key={label}><b>{label}</b> {money(price,currency)}</span>
    ))}</div>
  }
  return <strong>{money(item.price,currency)}</strong>
}

function Metric({label,value,hint,icon}:{label:string;value:React.ReactNode;hint:string;icon:React.ReactNode}){
  return <div className="metric"><span className="metric-icon">{icon}</span><span className="metric-label">{label}</span><strong>{value}</strong><small>{hint}</small></div>
}

function OrderTable({orders,currency,onStatus,full=false}:{orders:Order[];currency:string;onStatus:(o:Order,s:string)=>void;full?:boolean}){
  return <div className="table-wrap">
    <table>
      <thead><tr><th>Ticket</th><th>Customer</th><th>Type</th><th>Total</th><th>Status</th><th>{full?'Update':'Next'}</th></tr></thead>
      <tbody>
        {orders.map(o=><tr key={o.id}>
          <td><b className="ticket">{o.order_number}</b><small>{o.created_at?new Date(o.created_at).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}):'—'}</small></td>
          <td><b>{o.customer_name}</b><small>{o.source==='phone'?'Phone call':o.source==='whatsapp'?'WhatsApp':o.source==='api'?'API order':'Platform'} · {o.customer_phone||'No phone'}</small></td>
          <td><span className="type">{o.fulfillment}</span></td>
          <td><b>{money(o.total,currency)}</b></td>
          <td><span className={`status status-${o.status}`}>{statusLabel[o.status]||o.status}</span></td>
          <td>{nextStatuses[o.status]?.length
            ?<select aria-label={`Update ${o.order_number}`} value="" onChange={e=>e.target.value&&onStatus(o,e.target.value)}>
              <option value="">Move to…</option>
              {nextStatuses[o.status].map(s=><option key={s} value={s}>{statusLabel[s]}</option>)}
            </select>
            :<span className="muted">—</span>}</td>
        </tr>)}
      </tbody>
    </table>
    {!orders.length&&<div className="empty">No tickets yet. Confirm a chat order to see one here.</div>}
  </div>
}

function PhotoPreview({photo,restaurantId,request}:{
  photo:MenuPhoto; restaurantId:number; request:DashboardRequest;
}){
  const [url,setUrl]=useState<string|null>(null);
  useEffect(
    ()=>replacePhotoPreview(request,API,restaurantId,photo.file,setUrl),
    [request,restaurantId,photo.file],
  );
  return url ? <img src={url} alt={photo.caption}/> : <div className="empty">Photo preview unavailable</div>;
}

function LoginScreen({onLogin}:{onLogin:(token:string)=>void}){
  const [code,setCode]=useState('');
  const [error,setError]=useState('');
  const [busy,setBusy]=useState(false);
  async function submit(e:React.FormEvent){
    e.preventDefault();
    setBusy(true);setError('');
    try{
      const r=await fetch(`${API}/api/auth/login`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code})});
      const d=await r.json();
      if(!r.ok) throw new Error(d.detail||'Invalid code');
      if(typeof d.token!=='string'||!d.token.trim()) throw new Error('Missing dashboard session token.');
      onLogin(d.token);
    }catch(err){
      setError(err instanceof Error?err.message:'Could not sign in');
    }finally{setBusy(false)}
  }
  return <div className="login-shell">
    <form className="login-card" onSubmit={submit}>
      <div className="brand-mark"><KeyRound size={20}/></div>
      <h1>Kitchen access</h1>
      <p>Enter your restaurant code. Super admin can add or remove shops.</p>
      <input autoFocus value={code} onChange={e=>setCode(e.target.value)} placeholder="Access code" autoComplete="off"/>
      {error&&<div className="alert"><b>{error}</b></div>}
      <button className="button primary" disabled={busy||code.trim().length<3} type="submit">{busy?'Checking…':'Open board'}</button>
    </form>
  </div>
}

function SuperAdmin({request,onLogout}:{request:DashboardRequest;onLogout:()=>void}){
  const [shops,setShops]=useState<Restaurant[]>([]);
  const [error,setError]=useState('');
  const [form,setForm]=useState({name:'',access_code:'',phone:'',address:'',delivery_fee:'0'});
  const [passkeys,setPasskeys]=useState<Record<number,string>>({});
  async function load(){
    const r=await request(`${API}/api/restaurants`);
    if(!r.ok){setError('Could not load restaurants');return;}
    setShops(await r.json());
  }
  useEffect(()=>{load()},[]);
  async function createShop(e:React.FormEvent){
    e.preventDefault();
    const r=await request(`${API}/api/admin/restaurants`,{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...form,delivery_fee:parseFloat(form.delivery_fee)||0})
    });
    const d=await r.json();
    if(!r.ok){alert(d.detail||'Could not create restaurant');return;}
    setForm({name:'',access_code:'',phone:'',address:'',delivery_fee:'0'});
    await load();
  }
  async function setShopPasskey(id:number,name:string){
    const code=(passkeys[id]||'').trim();
    if(code.length<4){alert('Passkey must be at least 4 characters');return;}
    if(!confirm(`Set a new portal passkey for ${name}? The old one will stop working.`)) return;
    const r=await request(`${API}/api/admin/restaurant?restaurant_id=${id}`,{
      method:'PATCH',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({access_code:code})
    });
    const d=await r.json().catch(()=>({}));
    if(!r.ok){alert(typeof d.detail==='string'?d.detail:'Could not change passkey');return;}
    setPasskeys(prev=>({...prev,[id]:''}));
    alert(`Passkey updated for ${name}. Tell the shop the new code.`);
  }
  async function removeShop(id:number,name:string){
    if(!confirm(`Delete ${name}? Menu and orders for this shop will be removed.`)) return;
    const r=await request(`${API}/api/admin/restaurants/${id}`,{method:'DELETE'});
    const d=await r.json();
    if(!r.ok){alert(d.detail||'Could not delete');return;}
    await load();
  }
  return <div className="app-shell super-shell">
    <header className="topbar super-bar">
      <div className="top-left">
        <div className="brand-mark"><Building2 size={18}/></div>
        <div><div className="eyebrow">Super admin</div><strong>Restaurants</strong></div>
      </div>
      <button className="button ghost" onClick={onLogout}><LogOut size={15}/> Sign out</button>
    </header>
    <div className="content super-content">
      {error&&<div className="alert"><b>{error}</b></div>}
      <div className="split super-split">
        <section className="panel">
          <div className="panel-heading"><div><h2>Add a restaurant</h2><p>They get their own board, menu, and access code</p></div></div>
          <form className="stack" onSubmit={createShop}>
            <input required placeholder="Shop name" value={form.name} onChange={e=>setForm({...form,name:e.target.value})}/>
            <input required minLength={4} placeholder="Access code (staff use this)" value={form.access_code} onChange={e=>setForm({...form,access_code:e.target.value})}/>
            <input placeholder="Phone" value={form.phone} onChange={e=>setForm({...form,phone:e.target.value})}/>
            <textarea placeholder="Address" value={form.address} onChange={e=>setForm({...form,address:e.target.value})}/>
            <input type="number" placeholder="Delivery fee" value={form.delivery_fee} onChange={e=>setForm({...form,delivery_fee:e.target.value})}/>
            <button className="button primary" type="submit"><Plus size={15}/> Create restaurant</button>
          </form>
        </section>
        <section className="panel grow">
          <div className="panel-heading"><div><h2>Live shops</h2><p>{shops.length} on this server</p></div></div>
          <div className="deal-list">
            {shops.map(shop=>(
              <div className="shop-row" key={shop.id}>
                <div className="shop-main">
                  <div>
                    <b>{shop.name}</b>
                    <small>{shop.address||'No address'} · {shop.photo_count||0} photos · WhatsApp: {shop.whatsapp_status||'disconnected'}{shop.whatsapp_phone?` (${shop.whatsapp_phone})`:''}</small>
                  </div>
                  <button className="icon-button danger" onClick={()=>removeShop(shop.id,shop.name)} aria-label={`Delete ${shop.name}`}><Trash2 size={14}/></button>
                </div>
                <form className="passkey-reset" onSubmit={e=>{e.preventDefault();setShopPasskey(shop.id,shop.name)}}>
                  <input type="password" minLength={4} placeholder="New passkey" value={passkeys[shop.id]||''} onChange={e=>setPasskeys({...passkeys,[shop.id]:e.target.value})}/>
                  <button className="button ghost" type="submit">Set passkey</button>
                </form>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  </div>
}
