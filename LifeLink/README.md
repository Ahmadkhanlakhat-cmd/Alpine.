# LifeLink — Blood Donation Management System

A full-stack application built with React, Vite, Tailwind CSS, Express, MongoDB and JWT. After deployment it can be opened on a phone or computer, installed to the home screen or desktop, and it uses the same MongoDB Atlas database from every device.

## Requirements
- Node.js 20+
- MongoDB Atlas

## Local setup

### 1. Backend
```bash
cd backend
cp .env.example .env
npm install
npm run dev
```
Set `MONGO_URI` and a long random `JWT_SECRET` in `backend/.env`.

### 2. Frontend
Open a second terminal:
```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```
Open the Vite URL shown in the terminal (normally http://localhost:5173).

## Production
```bash
npm run build
npm start
```
The Express server hosts the website and the API together. Set these environment variables on the host:

- `MONGO_URI`
- `JWT_SECRET`
- `CLIENT_ORIGIN` — the public site URL, for example `https://your-app.onrender.com`
- `NODE_ENV=production`

In MongoDB Atlas, allow network access from the hosting provider. `0.0.0.0/0` is the usual setting for cloud hosts.

## Install on a phone or PC
1. Open the live LifeLink URL in Chrome, Edge, or Safari.
2. Tap **Install**, or use the browser menu: **Install app** / **Add to Home Screen**.

## Demo workflow
1. Register an account as donor or recipient.
2. Log in and use the dashboard.
3. Donors can update their availability/profile.
4. Recipients can submit blood requests.
5. Admin access is assigned only by setting a user's `role` to `admin` in MongoDB. Never expose public admin registration.

## API overview
- `POST /api/auth/register`
- `POST /api/auth/login`
- `GET /api/auth/me`
- `GET /api/donors`
- `GET /api/donors/me`
- `PUT /api/donors/me`
- `POST /api/requests`
- `GET /api/requests`
- `PATCH /api/requests/:id/status` (admin only)
- `GET /api/admin/stats` (admin only)

## Safety and production notes
This project helps coordinate potential donors; it does not determine clinical eligibility or guarantee blood compatibility. Healthcare professionals and blood banks must perform donor screening, typing and crossmatching. Before production use, add email verification, password reset, rate limiting, audit review, consent and privacy controls, secure deployment, backups, monitoring, and formal security testing.
