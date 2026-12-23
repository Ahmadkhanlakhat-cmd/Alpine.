import {createContext,useContext,useEffect,useState} from "react";
import {api} from "../lib/api";
const AuthContext=createContext(null);
export function AuthProvider({children}){
 const [user,setUser]=useState(null),[ready,setReady]=useState(false);
 useEffect(()=>{if(localStorage.getItem("lifelink_token"))api("/auth/me").then(d=>setUser(d.user)).catch(()=>localStorage.removeItem("lifelink_token")).finally(()=>setReady(true));else setReady(true)},[]);
 const login=async form=>{const d=await api("/auth/login",{method:"POST",body:JSON.stringify(form)});localStorage.setItem("lifelink_token",d.token);setUser(d.user)};
 const register=async form=>{const d=await api("/auth/register",{method:"POST",body:JSON.stringify(form)});localStorage.setItem("lifelink_token",d.token);setUser(d.user)};
 const logout=()=>{localStorage.removeItem("lifelink_token");setUser(null)};
 return <AuthContext.Provider value={{user,ready,login,register,logout}}>{children}</AuthContext.Provider>
}
export const useAuth=()=>useContext(AuthContext);
