# Auth testing
- Login: curl -c c.txt -X POST $API/api/auth/login -d '{"email":"kftn777@gmail.com","password":"<see test_credentials>"}' -H 'Content-Type: application/json'; curl -b c.txt $API/api/auth/me
- Google (Emergent) auth: POST /api/auth/google-session {session_id} -> sets same JWT cookies. Cannot be tested end-to-end without real Google account.
- Frontend: /login page, protected routes /, /billing, /admin (admin only). Callback detected via location.hash session_id.
- Use REACT_APP_BACKEND_URL host as the frontend URL for browser tests (cookies are cross-site otherwise).
