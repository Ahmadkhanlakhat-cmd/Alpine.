import { Router } from "express";
import bcrypt from "bcryptjs";
import jwt from "jsonwebtoken";
import { z } from "zod";
import User from "../models/User.js";
import Donor from "../models/Donor.js";
import { protect } from "../middleware/auth.js";
const router = Router();
const groups = ["A+","A-","B+","B-","AB+","AB-","O+","O-"];
const sign = id => jwt.sign({ id }, process.env.JWT_SECRET || "development-only-secret", { expiresIn: "7d" });
const publicUser = u => ({ id: u._id, name: u.name, email: u.email, role: u.role, phone: u.phone, city: u.city });
router.post("/register", async (req, res, next) => {
  try {
    const schema = z.object({ name:z.string().trim().min(2).max(80), email:z.string().email(), password:z.string().min(8), role:z.enum(["donor","recipient"]), phone:z.string().optional(), city:z.string().optional(), bloodGroup:z.enum(groups).optional() });
    const data = schema.parse(req.body);
    if (data.role === "donor" && !data.bloodGroup) return res.status(400).json({ message: "Blood group is required for donor registration." });
    const user = await User.create({ name:data.name, email:data.email, password:await bcrypt.hash(data.password, 12), role:data.role, phone:data.phone || "", city:data.city || "" });
    if (data.role === "donor") await Donor.create({ user:user._id, bloodGroup:data.bloodGroup });
    res.status(201).json({ token:sign(user._id), user:publicUser(user) });
  } catch (e) { if (e.name === "ZodError") return res.status(400).json({ message:e.issues[0].message }); next(e); }
});
router.post("/login", async (req, res, next) => {
  try {
    const email = String(req.body.email || "").toLowerCase().trim();
    const user = await User.findOne({ email }).select("+password");
    if (!user || !(await bcrypt.compare(String(req.body.password || ""), user.password))) return res.status(401).json({ message:"Invalid email or password." });
    res.json({ token:sign(user._id), user:publicUser(user) });
  } catch (e) { next(e); }
});
router.get("/me", protect, async (req, res) => res.json({ user:publicUser(req.user) }));
export default router;
