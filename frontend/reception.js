const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function toast(msg, isErr) {
  const t = $("toast"); t.textContent = msg; t.className = "toast show" + (isErr ? " err" : "");
  setTimeout(() => t.className = "toast", 2500);
}
async function api(url, opts) {
  const r = await fetch(url, opts);
  if (r.status === 401 || r.status === 403) { location.href = "/"; throw new Error("Not allowed"); }
  if (!r.ok) throw new Error("Request failed (" + r.status + ")");
  return r.json();
}

async function init() {
  const me = await api("/api/me");
  if (me.role !== "RECEPTION") { location.href = "/patient"; return; }
  $("clinicDate").textContent = "Clinic date: " + me.clinic_date;
  const {doctors} = await api("/api/admin/doctors");
  doctors.forEach(d => $("doctorFilter").insertAdjacentHTML("beforeend",
    `<option value="${d.id}">${esc(d.name)} (${esc(d.speciality)})</option>`));
  await load();
  setInterval(load, 10000);
}

async function load() {
  const p = new URLSearchParams();
  if ($("doctorFilter").value) p.set("doctor_id", $("doctorFilter").value);
  if ($("dateFilter").value) p.set("date", $("dateFilter").value);
  try {
    const {appointments} = await api("/api/admin/appointments?" + p);
    $("count").textContent = appointments.length + " appointment" + (appointments.length === 1 ? "" : "s");
    $("rows").innerHTML = appointments.length ? appointments.map(a => `<tr>
        <td>${esc(a.patient)}</td><td>${esc(a.doctor)}<div class="muted">${esc(a.speciality)}</div></td>
        <td>${esc(a.date)}</td><td>${esc(a.time)}</td><td class="muted">${esc(a.reason || "")}</td>
        <td><span class="badge ${a.status}">${a.status}</span></td></tr>`).join("")
      : `<tr><td colspan="6" class="empty">No appointments found</td></tr>`;
  } catch (e) { toast("Could not load appointments", true); }
}

$("doctorFilter").onchange = load;
$("dateFilter").onchange = load;
$("refreshBtn").onclick = load;
$("clearBtn").onclick = () => { $("doctorFilter").value = ""; $("dateFilter").value = ""; load(); };
$("resetBtn").onclick = async () => {
  if (!confirm("Reset all appointments and chats to the demo seed data?")) return;
  try { await api("/api/admin/reset", {method: "POST"}); toast("Demo data reset"); load(); }
  catch (e) { toast("Reset failed", true); }
};
$("logoutBtn").onclick = async () => { await fetch("/api/logout", {method: "POST"}); location.href = "/"; };
init();
