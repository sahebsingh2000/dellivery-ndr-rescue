// The web voice call: speak with the browser's speech engine, answer with the keypad.
const C = window.CALL, said = document.getElementById("said"), hint = document.getElementById("hint");
let view = C.v;
function line(text, who) {
  const d = document.createElement("div"); d.className = "msg " + (who || "bot"); d.textContent = text;
  said.appendChild(d); said.scrollTop = said.scrollHeight;
}
function speak(texts) {
  if (!("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  texts.forEach(t => { const u = new SpeechSynthesisUtterance(t); u.lang = view.voice; u.rate = 0.95; speechSynthesis.speak(u); });
}
function show(texts) {
  texts.forEach(t => line(t));
  const keys = view.keys || [];
  document.querySelectorAll("#pad button").forEach(b => b.disabled = !keys.includes(b.dataset.d));
  hint.textContent = view.done ? "The call has ended." : "Keys that work now: " + keys.join(", ");
  speak(texts);
}
document.getElementById("answer").addEventListener("click", async () => {
  const r = await fetch(`/call/${C.token}/answer`, {method: "POST"});
  view = await r.json();
  document.getElementById("ring").hidden = true; document.getElementById("live").hidden = false;
  show([view.greeting, view.menu]);
});
document.querySelectorAll("#pad button").forEach(b => b.addEventListener("click", async () => {
  line("You pressed " + b.dataset.d, "customer");
  const r = await fetch(`/call/${C.token}/press`, {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({digit: b.dataset.d})});
  if (!r.ok) { hint.textContent = "That key does nothing here."; return; }
  const j = await r.json(); view = j;
  show([...(j.say || []), j.menu]);
}));
