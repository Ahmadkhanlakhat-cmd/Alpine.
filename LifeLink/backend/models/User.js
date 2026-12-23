import mongoose from "mongoose";
const userSchema = new mongoose.Schema({
  name: { type: String, required: true, trim: true, maxlength: 80 },
  email: { type: String, required: true, unique: true, lowercase: true, trim: true },
  password: { type: String, required: true, select: false },
  role: { type: String, enum: ["donor", "recipient", "admin"], default: "recipient" },
  phone: { type: String, trim: true, default: "" },
  city: { type: String, trim: true, default: "" }
}, { timestamps: true });
export default mongoose.model("User", userSchema);
