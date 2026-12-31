(function () {
  const cfg = window.AMPMINER_CONFIG || {};
  if (!window.supabase || !cfg.supabaseUrl || !cfg.supabasePublishableKey ||
      cfg.supabaseUrl.includes("YOUR_PROJECT_REF") ||
      cfg.supabasePublishableKey.includes("YOUR_SUPABASE")) {
    window.ampminerAuthReady = Promise.reject(new Error(
      "Configure public/js/config.js with your Supabase project URL and publishable key."
    ));
    return;
  }

  window.ampminerAuthClient = window.supabase.createClient(
    cfg.supabaseUrl,
    cfg.supabasePublishableKey,
    {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true
      }
    }
  );

  window.ampminerAuthReady = (async function () {
    const { data, error } = await window.ampminerAuthClient.auth.getSession();
    if (error) throw error;
    if (!data.session) {
      // Come back to the page that asked for a session (dashboard or settings).
      const page = location.pathname.split("/").pop();
      const next = encodeURIComponent(page === "settings.html" ? "settings.html" : "dashboard.html");
      window.location.replace("index.html?next=" + next);
      throw new Error("No authenticated session.");
    }
    return data.session.user;
  })();
})();
