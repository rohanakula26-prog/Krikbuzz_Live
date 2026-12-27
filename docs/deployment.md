# Google Cloud deployment

1. Build and push the backend image to Artifact Registry.
2. Deploy the image to Cloud Run with port 8000 and `/api/health` health checks.
3. Provision Cloud SQL PostgreSQL and Memorystore Redis.
4. Store `JWT_SECRET`, provider credentials and `GEMINI_API_KEY` in Secret Manager.
5. Set `DATABASE_URL`, `REDIS_URL`, `CORS_ORIGINS`, and provider variables on Cloud Run.
6. Build `frontend` with `npm run build`; deploy `dist/` to Firebase Hosting or Cloud Storage behind Cloud CDN.
7. Configure HTTPS, WebSocket support, monitoring and autoscaling. Replace in-process simulator fan-out with Redis Pub/Sub before multi-instance production.
