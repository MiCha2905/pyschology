# Student Essay Assistant

## Local app

This folder contains:

- a React/Vite frontend in `frontend/`
- a FastAPI backend in `backend/`
- the Supabase schema and RLS policies in `supabase/schema.sql`

Essay interactions, versions, and Pydantic-validated chat histories are stored in Supabase. Each essay has one JSONB chat-history row containing timestamped user and assistant messages.

## Supabase setup

Run `supabase/schema.sql` in the Supabase SQL Editor when creating a fresh project. For a project where the other tables already exist, apply the `essay_chat_history` table and policies from that file as a migration.

## Student access

Enable **Allow anonymous sign-ins** and **Allow new users to sign up** in the Supabase Auth configuration. Students enter their `@thapar.edu` email and click **Continue**. The app creates a Supabase guest session without sending email. Returning students can enter the same email in the same browser to resume a saved guest session and restore their draft and chat history. The browser remembers the most recent student session. The typed email labels the study data. Chat restoration requires the saved browser session, which is unavailable on another device, after clearing site data, or for guest sessions created before this feature.

For a study session where 50 students enter together, check the anonymous sign-up rate limit in Supabase. Requests go through FastAPI and can share its outbound IP, so set the limit to accommodate the expected burst.

To export chat histories with the submitted student email, run this in the Supabase SQL Editor:

```sql
select
    coalesce(u.raw_user_meta_data ->> 'student_email', u.email) as student_email,
    h.essay_id,
    h.messages,
    h.updated_at
from public.essay_chat_history as h
join auth.users as u on u.id = h.user_id
order by h.updated_at;
```

## Run the frontend

```bash
cd frontend
npm install
npm run dev
```

Open the URL Vite prints, usually `http://localhost:5173`.

## Run the backend

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --reload --port 8000
```
