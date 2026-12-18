# Deploy PaperPilot for a free demo

This setup uses GitHub for source control, Vercel for the React frontend, Render for the FastAPI backend, and MongoDB Atlas for data. The free Render backend sleeps when idle, so its first response after inactivity may be delayed.

## 1. Push the project to GitHub

Create an empty repository on GitHub and push this project folder. Make sure `.env`, `webapp/backend/.env`, `.venv`, and generated research data are not committed. The repository currently has no Git metadata or configured remote, so initialize it and add your new repository URL before pushing.

## 2. Create the MongoDB database

Create a free MongoDB Atlas cluster, create a database user, and allow network access from your backend host. Copy the application connection string and replace its username, password, and database name as required. Keep it private.

## 3. Deploy the backend on Render

In Render, create a Blueprint and select the GitHub repository. Render will read the root `render.yaml`. Enter these prompted values:

- `MONGODB_URI`: your Atlas connection string
- `FRONTEND_ORIGIN`: the exact Vercel site origin, for example `https://paperpilot-example.vercel.app`

The Blueprint builds from `webapp/backend`, runs Uvicorn on Render's assigned port, and checks `/api/health`. Copy the resulting `https://...onrender.com` service URL.

## 4. Deploy the frontend on Vercel

Import the same GitHub repository in Vercel. Set **Root Directory** to `webapp/frontend`. Use `npm run build` as the build command and `dist` as the output directory. Add this environment variable before deploying:

- `VITE_API_BASE_URL`: the Render service URL, with no trailing slash, such as `https://paperpilot-api.onrender.com`

After the first deployment, copy the Vercel site origin into Render's `FRONTEND_ORIGIN` environment value and redeploy the backend. If Vercel assigns a different production domain, use that exact domain.

## 5. Check the deployment

Open `https://YOUR-API.onrender.com/api/health`; it should return `{"status":"ok","service":"paperpilot-api"}`. Then open the Vercel site and create an account. An initial `401` from `/api/auth/me` before signing in is expected.

## Notes

- Never put `MONGODB_URI` in Vercel or in frontend code; set it only in Render.
- `VITE_API_BASE_URL` is public frontend configuration, not a secret.
- The root-level research pipeline is separate from this web app and is not deployed by this setup.
- Vercel Hobby is restricted to personal, non-commercial use. Render free web services are for hobby projects and previews and may sleep when idle.
