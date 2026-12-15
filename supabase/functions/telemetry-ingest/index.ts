import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const allowedEvents = new Set(["command_invoked", "installation_activated"]);
const allowedCommands = new Set([
  "version", "inspect", "inventory", "scan", "report", "assessment",
  "demo", "verify", "remediate", "studio", "passport", "model",
  "hub", "s3", "supabase", "telemetry",
]);

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return json({ error: "method_not_allowed" }, 405);

  const expectedKey = Deno.env.get("SUPABASE_ANON_KEY") ?? "";
  const suppliedKey = req.headers.get("apikey") ?? "";
  if (!expectedKey || suppliedKey !== expectedKey) return json({ error: "unauthorized" }, 401);

  const length = Number(req.headers.get("content-length") ?? "0");
  if (length > 4096) return json({ error: "payload_too_large" }, 413);

  let input: Record<string, unknown>;
  try {
    input = await req.json();
  } catch {
    return json({ error: "invalid_json" }, 400);
  }

  const installationId = input.installation_id;
  const event = input.event;
  const version = input.lethe_version;
  const os = input.os_family;
  const python = input.python_version;
  const command = input.command;

  if (typeof installationId !== "string" ||
      !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(installationId) ||
      typeof event !== "string" || !allowedEvents.has(event) ||
      typeof version !== "string" || version.length > 32 ||
      typeof os !== "string" || !["windows", "linux", "darwin", "other"].includes(os) ||
      typeof python !== "string" || !/^3\.[0-9]{1,2}$/.test(python)) {
    return json({ error: "invalid_payload" }, 400);
  }

  const commandName = typeof command === "string" && allowedCommands.has(command)
    ? command
    : null;

  const secret = Deno.env.get("TELEMETRY_HASH_SECRET") ?? "";
  if (secret.length < 32) return json({ error: "server_not_configured" }, 503);

  const key = await crypto.subtle.importKey(
    "raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"],
  );
  const digest = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(installationId));
  const installationHash = Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0")).join("");

  const supabase = createClient(
    Deno.env.get("SUPABASE_URL")!,
    Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
    { auth: { persistSession: false, autoRefreshToken: false } },
  );

  // Basic per-installation abuse guard: no more than 120 events in a rolling day.
  const since = new Date(Date.now() - 24 * 60 * 60 * 1000).toISOString();
  const { count, error: countError } = await supabase
    .from("telemetry_events")
    .select("id", { count: "exact", head: true })
    .eq("installation_hash", installationHash)
    .gte("created_at", since);
  if (countError) return json({ error: "temporarily_unavailable" }, 503);
  if ((count ?? 0) >= 120) return json({ error: "rate_limited" }, 429);

  const { error } = await supabase.from("telemetry_events").insert({
    installation_hash: installationHash,
    event_name: event,
    command_name: commandName,
    lethe_version: version,
    os_family: os,
    python_version: python,
  });
  if (error) return json({ error: "temporarily_unavailable" }, 503);
  return json({ accepted: true }, 202);
});
