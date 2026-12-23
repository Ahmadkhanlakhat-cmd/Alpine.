import { Router } from "express";
import Donor from "../models/Donor.js";
import { protect, allow } from "../middleware/auth.js";
const router = Router();
router.get("/", async (req, res, next) => {
  try {
    const filter = { available:true };
    if (req.query.bloodGroup) filter.bloodGroup = req.query.bloodGroup;
    const donors = await Donor.find(filter).populate("user", "name city phone").sort({ createdAt:-1 }).limit(100);
    res.json({ donors });
  } catch (e) { next(e); }
});
router.get("/me", protect, allow("donor"), async (req, res, next) => {
  try { res.json({ donor:await Donor.findOne({ user:req.user._id }) }); } catch(e) { next(e); }
});
router.put("/me", protect, allow("donor"), async (req, res, next) => {
  try {
    const update = {};
    if (typeof req.body.available === "boolean") update.available = req.body.available;
    if (req.body.bloodGroup) update.bloodGroup = req.body.bloodGroup;
    if (req.body.lastDonation) update.lastDonation = new Date(req.body.lastDonation);
    const donor = await Donor.findOneAndUpdate({ user:req.user._id }, update, { new:true, runValidators:true });
    res.json({ donor });
  } catch(e) { next(e); }
});
export default router;
