# Sign-in, history and admin: setup

CertifyX uses Supabase Auth in the browser and verifies the same tokens in FastAPI.

## 1. Supabase project
1. Create a project, then run [`supabase/schema.sql`](supabase/schema.sql) in **SQL Editor**.
2. **Authentication → Providers**: keep *Email* on. For Google, enable *Google* and paste the
   OAuth client ID/secret from Google Cloud (Credentials → OAuth client, type *Web*). Add
   `https://<project-ref>.supabase.co/auth/v1/callback` as an authorized redirect URI there.
3. **Authentication → URL Configuration**: set *Site URL* and add every origin you use
   (for example `http://localhost:5173`) to *Redirect URLs*.
4. Make yourself admin (SQL Editor), after signing up once:
   `update public.profiles set role = 'admin' where email = 'you@example.com';`

## 2. Keys
| Where | Variable | Key |
|---|---|---|
| `frontend/.env` | `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | publishable (anon) key only |
| `backend/.env` | `SUPABASE_URL`, `SUPABASE_ANON_KEY` | same URL and publishable key |
| `backend/.env` | `SUPABASE_SERVICE_ROLE_KEY` | **secret key, server only** |

Copy the `.env.example` files; both real `.env` files are gitignored. The secret key must never
appear in the frontend, in a `VITE_*` variable, in git, or in logs. Without it the server still
verifies sign-ins, but history is not saved and the history/admin endpoints answer 503.

## 3. How access is enforced
* Every verification, report and simulation route needs a valid bearer token (`401` otherwise).
  If Supabase isn't configured on the server they answer `503`: the API fails closed.
* The role is read from the caller's own `profiles` row. `/api/admin/*` needs `admin` (`403`).
* History is written only by the server, after the response is sent, so users cannot forge
  entries. Each user reads only their own rows; RLS enforces the same rules for direct access.
* Admins can change other users' roles, but not their own.
* Tokens are checked against Supabase Auth with a 60-second cache, so a sign-out or ban takes up
  to a minute to reach the API.

## 4. Privacy
`result_json` holds the verification result (candidate name, roll and register numbers, marks,
institution) without the raw OCR text. Decide on a retention period and delete old rows.
