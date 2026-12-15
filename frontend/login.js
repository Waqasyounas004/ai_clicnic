const goTo = role => { location.href = role === "RECEPTION" ? "/reception" : "/patient"; };

fetch("/api/clinic-date").then(r => r.json()).then(d => {
  document.getElementById("clinicDate").textContent = "Clinic date: " + d.clinic_date;
});
// Already logged in? skip the form
fetch("/api/me").then(r => r.ok ? r.json() : null).then(me => { if (me) goTo(me.role); });

document.getElementById("loginForm").addEventListener("submit", async e => {
  e.preventDefault();
  const btn = document.getElementById("loginBtn"), err = document.getElementById("error");
  err.textContent = ""; btn.disabled = true; btn.textContent = "Logging in…";
  try {
    const r = await fetch("/api/login", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({email: email.value, password: password.value})
    });
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || "Login failed");
    goTo(d.role);
  } catch (ex) {
    err.textContent = ex.message === "Failed to fetch" ? "Server not reachable. Try again." : ex.message;
  } finally { btn.disabled = false; btn.textContent = "Log in"; }
});
