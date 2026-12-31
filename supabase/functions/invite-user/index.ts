// Supabase Edge Function: invite-user
// Deploy with: supabase functions deploy invite-user
// Required secret: SUPABASE_SERVICE_ROLE_KEY (server-side only)
// Caller must be authenticated and authorized for the target organization.
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": Deno.env.get("ALLOWED_ORIGIN") ?? "https://dashboard.example.com",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Content-Type": "application/json"
};

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: corsHeaders });
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: corsHeaders });
  if (req.method !== "POST") return response({ error: "Method not allowed" }, 405);

  const authHeader = req.headers.get("Authorization");
  if (!authHeader?.startsWith("Bearer ")) return response({ error: "Unauthorized" }, 401);

  const supabaseUrl = Deno.env.get("SUPABASE_URL");
  const anonKey = Deno.env.get("SUPABASE_ANON_KEY");
  const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
  if (!supabaseUrl || !anonKey || !serviceKey) return response({ error: "Server configuration error" }, 500);

  // This client verifies the caller's JWT; do not trust caller-supplied user IDs or role claims.
  const callerClient = createClient(supabaseUrl, anonKey, {
    global: { headers: { Authorization: authHeader } },
    auth: { persistSession: false, autoRefreshToken: false }
  });
  const { data: callerData, error: callerError } = await callerClient.auth.getUser();
  if (callerError || !callerData.user) return response({ error: "Unauthorized" }, 401);

  let body: { email?: string; org_id?: string; role?: string; redirect_to?: string };
  try { body = await req.json(); } catch { return response({ error: "Invalid JSON body" }, 400); }

  const email = (body.email ?? "").trim().toLowerCase();
  const orgId = body.org_id ?? "";
  const role = body.role ?? "viewer";
  const allowedRoles = ["org_admin", "technician", "viewer"];
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email) || !orgId || !allowedRoles.includes(role)) {
    return response({ error: "Valid email, org_id and allowed role are required" }, 400);
  }

  const adminClient = createClient(supabaseUrl, serviceKey, {
    auth: { persistSession: false, autoRefreshToken: false }
  });

  // Platform administrators are maintained in a private table, not user-editable metadata.
  // Create this table and populate it only through a trusted operator/migration.
  const { data: platformAdmin } = await adminClient
    .from("platform_admins")
    .select("user_id")
    .eq("user_id", callerData.user.id)
    .maybeSingle();

  const { data: membership } = await adminClient
    .from("org_members")
    .select("role")
    .eq("org_id", orgId)
    .eq("user_id", callerData.user.id)
    .maybeSingle();

  // Membership is looked up for the target org, so an org_admin can only invite into their own org.
  const canInvite = !!platformAdmin || membership?.role === "org_admin";
  if (!canInvite) return response({ error: "Forbidden" }, 403);

  const { data: org, error: orgError } = await adminClient
    .from("organizations").select("id").eq("id", orgId).maybeSingle();
  if (orgError || !org) return response({ error: "Organization not found" }, 404);

  // Compare full origins: a prefix check would accept https://dashboard.example.com.evil.com.
  const allowedOrigin = (Deno.env.get("ALLOWED_ORIGIN") ?? "https://dashboard.example.com").replace(/\/$/, "").toLowerCase();
  const redirectTo = body.redirect_to ?? `${allowedOrigin}/index.html`;
  let redirectOrigin = "";
  try { redirectOrigin = new URL(redirectTo).origin.toLowerCase(); } catch { /* invalid URL */ }
  if (redirectOrigin !== allowedOrigin) {
    return response({ error: "Invalid redirect URL" }, 400);
  }

  let targetUserId: string | null = null;
  let existingUser = false;
  const { data: inviteData, error: inviteError } = await adminClient.auth.admin.inviteUserByEmail(email, { redirectTo });
  if (!inviteError && inviteData.user) {
    targetUserId = inviteData.user.id;
  } else {
    // The account may already exist (e.g. a member of another org): add it to this org instead.
    for (let page = 1; page <= 50 && !targetUserId; page++) {
      const { data: list, error: listError } = await adminClient.auth.admin.listUsers({ page, perPage: 1000 });
      if (listError) break;
      targetUserId = list.users.find((u) => (u.email ?? "").toLowerCase() === email)?.id ?? null;
      if (list.users.length < 1000) break;
    }
    if (!targetUserId) return response({ error: "Invitation could not be sent." }, 400);
    existingUser = true;
  }

  const { error: memberError } = await adminClient.from("org_members").insert({
    org_id: orgId, user_id: targetUserId, role
  });
  if (memberError?.code === "23505") {
    return response({ error: "This user is already a member of the organization." }, 409);
  }
  if (memberError) {
    // Do not expose database details. Operator should reconcile the invitation and membership.
    return response({ error: "Invitation was sent but membership setup failed; contact platform support." }, 500);
  }

  await adminClient.from("audit_logs").insert({
    actor_user_id: callerData.user.id,
    action: existingUser ? "user_added_to_org" : "user_invited",
    org_id: orgId,
    target_user_id: targetUserId,
    details: { email, role }
  });

  return response({ ok: true, invited_user_id: targetUserId, existing_user: existingUser }, 201);
});
