import {Routes,Route,Navigate} from "react-router-dom";
import Layout from "./components/Layout";import Protected from "./components/Protected";import {AuthProvider} from "./context/AuthContext";
import Home from "./pages/Home";import {Auth} from "./pages/Auth";import Dashboard from "./pages/Dashboard";import Donors from "./pages/Donors";import Requests from "./pages/Requests";
function Routed(){return <Layout><Routes><Route path="/" element={<Home/>}/><Route path="/login" element={<Auth mode="login"/>}/><Route path="/register" element={<Auth mode="register"/>}/><Route path="/dashboard" element={<Protected><Dashboard/></Protected>}/><Route path="/donors" element={<Donors/>}/><Route path="/requests" element={<Protected><Requests/></Protected>}/><Route path="*" element={<Navigate to="/" replace/>}/></Routes></Layout>}
export default function App(){return <AuthProvider><Routed/></AuthProvider>}
