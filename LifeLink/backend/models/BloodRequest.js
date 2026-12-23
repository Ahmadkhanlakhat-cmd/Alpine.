import mongoose from "mongoose";
const schema = new mongoose.Schema({
  requester: { type: mongoose.Schema.Types.ObjectId, ref: "User", required: true },
  patientName: { type: String, required: true, trim: true, maxlength: 80 },
  bloodGroup: { type: String, enum: ["A+","A-","B+","B-","AB+","AB-","O+","O-"], required: true },
  units: { type: Number, min: 1, max: 10, required: true },
  hospital: { type: String, required: true, trim: true, maxlength: 120 },
  city: { type: String, required: true, trim: true, maxlength: 80 },
  contactPhone: { type: String, required: true, trim: true },
  urgency: { type: String, enum: ["Normal","Urgent","Emergency"], default: "Normal" },
  details: { type: String, maxlength: 500, default: "" },
  status: { type: String, enum: ["Pending","Approved","Rejected","Fulfilled"], default: "Pending" }
}, { timestamps: true });
export default mongoose.model("BloodRequest", schema);
