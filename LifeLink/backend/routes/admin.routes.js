import { Router } from "express";
import User from "../models/User.js";
import Donor from "../models/Donor.js";
import BloodRequest from "../models/BloodRequest.js";
import { protect, allow } from "../middleware/auth.js";
const router = Router();
router.get("/stats", protect, allow("admin"), async (_req, res, next) => {
  try {
    const [users, donors, requests, pending] = await Promise.all([
      User.countDocuments(), Donor.countDocuments(), BloodRequest.countDocuments(), BloodRequest.countDocuments({ status:"Pending" })
    ]);
    res.json({ users, donors, requests, pending });
  } catch(e) { next(e); }
});
export default router;
