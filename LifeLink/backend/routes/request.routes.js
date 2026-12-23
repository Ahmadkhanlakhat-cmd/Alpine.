import { Router } from "express";
import { z } from "zod";
import BloodRequest from "../models/BloodRequest.js";
import { protect, allow } from "../middleware/auth.js";
const router = Router();
const groups = ["A+","A-","B+","B-","AB+","AB-","O+","O-"];
router.post("/", protect, allow("recipient","admin"), async (req, res, next) => {
  try {
    const data = z.object({ patientName:z.string().min(2).max(80), bloodGroup:z.enum(groups), units:z.coerce.number().int().min(1).max(10), hospital:z.string().min(2).max(120), city:z.string().min(2).max(80), contactPhone:z.string().min(7), urgency:z.enum(["Normal","Urgent","Emergency"]).optional(), details:z.string().max(500).optional() }).parse(req.body);
    const item = await BloodRequest.create({ ...data, requester:req.user._id });
    res.status(201).json({ request:item });
  } catch(e) { if(e.name === "ZodError") return res.status(400).json({ message:e.issues[0].message }); next(e); }
});
router.get("/", protect, async (req, res, next) => {
  try {
    const filter = req.user.role === "admin" ? {} : { requester:req.user._id };
    const requests = await BloodRequest.find(filter).populate("requester", "name email").sort({ createdAt:-1 }).limit(100);
    res.json({ requests });
  } catch(e) { next(e); }
});
router.patch("/:id/status", protect, allow("admin"), async (req, res, next) => {
  try {
    const allowed = ["Approved","Rejected","Fulfilled"];
    if (!allowed.includes(req.body.status)) return res.status(400).json({ message:"Invalid status." });
    const item = await BloodRequest.findByIdAndUpdate(req.params.id, { status:req.body.status }, { new:true, runValidators:true });
    if (!item) return res.status(404).json({ message:"Request not found." });
    res.json({ request:item });
  } catch(e) { next(e); }
});
export default router;
