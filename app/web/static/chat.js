// Customer chat: poll for new messages every 2 seconds, post replies.
const box = document.getElementById("msgs");
let last = 0;
function add(m) {
  const d = document.createElement("div");
  d.className = "msg " + m.sender;
  d.textContent = m.text;
  const s = document.createElement("small");
  s.textContent = (m.sender === "agent" ? "Dellivery team · " : "") + m.at;
  d.appendChild(s);
  box.appendChild(d);
  box.scrollTop = box.scrollHeight;
}
async function poll() {
  const r = await fetch(`/c/${CHAT_TOKEN}/messages?after=${last}`);
  if (r.ok) {
    const j = await r.json();
    j.messages.forEach(m => { add(m); last = m.id; });
    document.getElementById("callbar").hidden = !j.ringing;
  }
}
async function send(text) {
  if (!text.trim()) return;
  await fetch(`/c/${CHAT_TOKEN}/messages`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({text})});
  poll();
}
document.getElementById("f").addEventListener("submit", e => {
  e.preventDefault();
  const i = document.getElementById("t");
  send(i.value); i.value = "";
});
document.querySelectorAll(".chips button").forEach(b => b.addEventListener("click", () => send(b.dataset.t)));
const skip = document.getElementById("skip");
if (skip) skip.addEventListener("click", async () => { await fetch(`/c/${CHAT_TOKEN}/demo-skip`, {method: "POST"}); poll(); });
poll(); setInterval(poll, 2000);
