const goTo = role => { location.href = role === "RECEPTION" ? "/reception" : "/patient"; };
const $ = id => document.getElementById(id);

fetch("/api/clinic-date").then(r => r.json()).then(d => {
  $("clinicDate").textContent = "Clinic date: " + d.clinic_date;
});
// Already logged in? skip the form
fetch("/api/me").then(r => r.ok ? r.json() : null).then(me => { if (me) goTo(me.role); });

$("signupForm").addEventListener("submit", async e => {
  e.preventDefault();
  const btn = $("signupBtn"), err = $("error");
  err.textContent = "";
  if ($("password").value !== $("password2").value) { err.textContent = "Passwords do not match"; return; }
  btn.disabled = true; btn.textContent = "Creating account…";
  try {
    const r = await fetch("/api/signup", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: $("name").value, email: $("email").value, password: $("password").value})
    });
    const d = await r.json();
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "Sign up failed");
    goTo(d.role);
  } catch (ex) {
    err.textContent = ex.message === "Failed to fetch" ? "Server not reachable. Try again." : ex.message;
  } finally { btn.disabled = false; btn.textContent = "Create account"; }
});
