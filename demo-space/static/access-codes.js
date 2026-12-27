const $ = (id) => document.getElementById(id);
let password = "", about = null;

function el(tag, props = {}, ...kids) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter(Boolean));
  return node;
}
const fail = (text) => { $("error").textContent = text || ""; $("error").hidden = !text; };
const day = (iso) => new Date(iso + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
const recordings = (n) => `${n} recording${n === 1 ? "" : "s"}`;

// The password stays in this page's memory only, so closing the page signs you out.
async function ask(path = "", body) {
  let response;
  try {
    response = await fetch("/owner/codes" + path, {
      method: body ? "POST" : "GET",
      headers: { "X-Owner": encodeURIComponent(password), ...(body && { "Content-Type": "application/json" }) },
      body: body && JSON.stringify(body),
    });
  } catch { throw new Error("We couldn’t reach the server. Check your connection and try again."); }
  const reply = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof reply.detail === "string" ? reply.detail : "Check what you typed and try again.");
  return reply;
}
async function attempt(button, work) {
  fail("");
  button.disabled = true;
  try { await work(); } catch (error) { fail(error.message); $("error").scrollIntoView({ block: "nearest" }); }
  button.disabled = false;
}

function row(c) {
  const state = c.off ? "Turned off" : c.expired ? `Expired ${day(c.expires)}` : `Use by ${day(c.expires)}`;
  const button = (text, change, question) => el("button", {
    type: "button", className: "plain", textContent: text, ariaLabel: `${text}: ${c.name}`,
    onclick: (e) => { if (!question || confirm(question)) attempt(e.currentTarget, async () => { await ask("/" + c.id, change); await refresh(); }); },
  });
  const month = new Date(Date.now() + 31 * 864e5).toISOString().slice(0, 10);
  return el("li", { className: c.off || c.expired || !c.left ? "spent" : "" },
    el("div", {}, el("b", { textContent: c.name }), el("span", { className: "fine", textContent: state })),
    el("p", {}, el("strong", { textContent: `${c.left} left` }), ` of ${recordings(c.total)}`),
    el("div", { className: "row" },
      button("Add 1 recording", { add: 1 }),
      button("Add 5 recordings", { add: 5 }),
      button("Give 31 more days", { expires: month }),
      button(c.off ? "Turn on" : "Turn off", { off: !c.off }, c.off ? "" : `Turn off the access code for ${c.name}? They won’t be able to use it until you turn it on again.`)));
}
async function refresh() {
  about = await ask();
  $("list").replaceChildren(...about.codes.map(row));
  $("none").hidden = about.codes.length > 0;
  if (!about.durable) fail("Permanent storage isn’t attached to the Space, so access codes can’t be made yet.");
}
function message(made) {
  const site = about.site || location.origin;
  const steps = [
    about.gpu && "Sign in to Hugging Face. A free account is enough, and it gives you the computer time this needs.",
    `Open ${site}`,
    "Add your recording, paste your access code and press Write my week.",
    "Read every email before you send it.",
  ].filter(Boolean).map((s, n) => `${n + 1}. ${s}`).join("\n");
  return `Hi, here is your access code for BTD Transcribe:\n\n${made.code}\n\nIt covers ${recordings(made.total)} of up to ${about.minutes} minutes${made.total === 1 ? "" : " each"}. Use it by ${day(made.expires)}. Each recording becomes six emails, social posts and quote images, and they are yours to keep.\n\n${steps}\n\n${about.gpu ? "Make one recording a day, because the free computer time refills daily. If it stops partway, come back the next day on the same device and press Finish my week.\n\n" : ""}Please keep this access code to yourself. Reply here if anything goes wrong.`;
}

$("login").addEventListener("submit", (e) => {
  e.preventDefault();
  password = $("password").value.trim();
  attempt(e.submitter, async () => {
    await refresh();
    $("password").value = "";
    $("login").hidden = true;
    $("desk").hidden = false;
    $("name").focus();
  });
});
$("make").addEventListener("submit", (e) => {
  e.preventDefault();
  attempt(e.submitter, async () => {
    const made = await ask("", { name: $("name").value, recordings: Number($("recordings").value), expires: $("expires").value });
    $("message").value = message(made);
    $("made").hidden = false;
    $("name").value = "";
    await refresh();
  });
});
$("copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("message").value); $("copy").textContent = "Copied"; }
  catch { $("message").select(); $("copy").textContent = "Selected. Press Ctrl+C"; }
  setTimeout(() => { $("copy").textContent = "Copy message"; }, 2500);
});
$("expires").value = new Date(Date.now() + 31 * 864e5).toISOString().slice(0, 10);
$("expires").min = new Date().toISOString().slice(0, 10);
