const BASE = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? "http://localhost:5000/api" : "/api");
export async function api(path, options={}) {
  const token = localStorage.getItem("lifelink_token");
  const response = await fetch(`${BASE}${path}`, {
    ...options,
    headers:{ "Content-Type":"application/json", ...(token ? {Authorization:`Bearer ${token}`} : {}), ...options.headers }
  });
  const data = await response.json().catch(()=>({message:"Unexpected server response"}));
  if(!response.ok) throw new Error(data.message || "Request failed");
  return data;
}
