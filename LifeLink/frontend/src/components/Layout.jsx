import {Link,NavLink,useNavigate} from "react-router-dom";
import {Droplet,Menu,X,LogOut,LayoutDashboard,Search,HeartHandshake} from "lucide-react";
import {useState} from "react";
import {useAuth} from "../context/AuthContext";
import InstallButton from "./InstallButton";
export default function Layout({children}){
 const {user,logout}=useAuth(),[open,setOpen]=useState(false),navigate=useNavigate();
 const links=[["Dashboard","/dashboard",LayoutDashboard],["Find donors","/donors",Search],["Blood requests","/requests",HeartHandshake]];
 return <div className="min-h-screen flex flex-col">
  <header className="bg-white/90 backdrop-blur border-b border-slate-100 sticky top-0 z-40"><div className="container-page h-[72px] flex items-center justify-between gap-4">
   <Link to="/" className="flex items-center gap-2 font-black text-xl tracking-tight text-slate-900"><span className="w-9 h-9 rounded-xl bg-brand-600 text-white grid place-items-center"><Droplet size={21}/></span>Life<span className="text-brand-600">Link</span></Link>
   <nav className="hidden md:flex items-center gap-7 text-sm font-semibold text-slate-600">{links.map(([label,path])=><NavLink key={path} to={path} className={({isActive})=>isActive?"text-brand-700":"hover:text-brand-600"}>{label}</NavLink>)}</nav>
   <div className="hidden md:flex items-center gap-3"><InstallButton/>{user?<><span className="text-sm text-slate-600">Hi, {user.name.split(" ")[0]}</span><button className="btn btn-light text-sm" onClick={()=>{logout();navigate("/")}}><LogOut size={16}/> Logout</button></>:<><Link className="text-sm font-semibold" to="/login">Log in</Link><Link className="btn btn-primary text-sm" to="/register">Become a donor</Link></>}</div>
   <button className="md:hidden p-2 rounded-lg hover:bg-slate-100" onClick={()=>setOpen(!open)} aria-label="Toggle menu">{open?<X/>:<Menu/>}</button>
  </div>{open&&<div className="md:hidden border-t bg-white p-4 grid gap-3">{links.map(([l,p])=><Link onClick={()=>setOpen(false)} key={p} to={p} className="p-2">{l}</Link>)}<InstallButton className="btn btn-light"/>{user?<button className="btn btn-light" onClick={logout}>Logout</button>:<Link to="/login">Log in</Link>}</div>}</header>
  <main className="flex-1">{children}</main>
  <footer className="bg-slate-950 text-slate-300 mt-16"><div className="container-page py-9 flex flex-col sm:flex-row gap-3 justify-between text-sm"><span className="font-bold text-white">LifeLink · Every drop matters.</span><span>Connecting communities with potential blood donors.</span></div></footer>
 </div>
}
