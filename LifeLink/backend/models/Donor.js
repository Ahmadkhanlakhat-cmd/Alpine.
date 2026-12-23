import mongoose from "mongoose";
const donorSchema = new mongoose.Schema({
  user: { type: mongoose.Schema.Types.ObjectId, ref: "User", required: true, unique: true },
  bloodGroup: { type: String, enum: ["A+","A-","B+","B-","AB+","AB-","O+","O-"], required: true },
  available: { type: Boolean, default: true },
  lastDonation: { type: Date, default: null },
  notes: { type: String, maxlength: 300, default: "" }
}, { timestamps: true });
donorSchema.index({ bloodGroup: 1, available: 1 });
export default mongoose.model("Donor", donorSchema);
