# LETHE Telemetry

LETHE telemetry is **off by default**. No telemetry request is made unless a user explicitly runs `lethe telemetry enable`.

## What is collected

When enabled, LETHE sends only:
- a randomly generated installation UUID (transformed into a keyed HMAC on the server before storage);
- LETHE version;
- operating-system family (Windows, Linux, macOS, or other);
- Python major/minor version;
- an allow-listed top-level CLI command name;
- event type and server receipt timestamp.

No account name, email, IP address, hostname, machine fingerprint, command arguments, local paths, dataset names, file names, file contents, video frames, OCR text, face data, scan findings, or report contents are intentionally collected or stored by the telemetry application.

The Edge Function does not persist request headers or IP addresses in the application database. Hosting infrastructure may independently maintain operational logs under Supabase's policies.

## Consent and controls

Telemetry is opt-in and can be disabled at any time:
- `lethe telemetry enable --endpoint https://PROJECT.supabase.co/functions/v1/telemetry-ingest --anon-key YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY --confirm`
- `lethe telemetry status`
- `lethe telemetry disable`

Disabling removes the local telemetry configuration. No further events are sent. Network failures never interrupt LETHE commands.

The endpoint and publishable/anon key are public client configuration, not secrets. The Edge Function must be deployed with `--no-verify-jwt`; it performs its own API-key check. Never use a service-role key as the CLI key. Never place a Supabase service-role key in the CLI, repository, or user machine. The service-role key belongs only in Supabase Edge Function secrets.

## Backend deployment

1. Apply `supabase/migrations/202612150001_telemetry.sql`.
2. Set Edge Function secrets:
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `TELEMETRY_HASH_SECRET` (a random secret of at least 32 characters)
3. Deploy the function with JWT verification disabled at the Supabase gateway because the function validates the public API key itself: `supabase functions deploy telemetry-ingest --no-verify-jwt`.
4. Configure the CLI with the project URL, function endpoint, and publishable/anon key.

The database has RLS enabled and no anon/authenticated table policies. Only the Edge Function's service role can insert events.

## Data retention

Set a documented retention period before enabling production collection. A suggested initial policy is 12 months, followed by automatic deletion. Do not use this telemetry as a security audit log or as a measure of unique human users: one person can have multiple installations, and installations can be shared.
