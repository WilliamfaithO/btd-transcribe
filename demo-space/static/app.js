const $ = (id) => document.getElementById(id);
const DAYS = ["recap", "monday", "tuesday", "wednesday", "thursday", "friday"];
const FIELDS = ["sender", "colour", "glossary", "samples", "language", "code", "kind"];
const KIT = "btd-kit", PROFILE = "btd-profile";
const MAX_FALLBACK = 1024 ** 3;

let kit = null, file = null, busy = false, current = null, audioUrl = null, limits = null;

// Small DOM helper. Text always goes in as text, never as HTML.
function el(tag, props = {}, ...kids) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter((k) => k !== null && k !== undefined));
  return node;
}
const store = {
  get(key) { try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; } },
  drop(key) { try { localStorage.removeItem(key); } catch { /* private browsing */ } },
};
const clock = (s) => {
  const t = Math.floor(s), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60);
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(t % 60).padStart(2, "0");
};
function say(text) { $("status").textContent = text || ""; $("status").hidden = !text; }
function fail(text) { $("error").textContent = text || ""; $("error").hidden = !text; }

// --- settings ---
const saved = store.get(PROFILE) || {};
for (const id of FIELDS) if (saved[id]) $(id).value = saved[id];
const profile = () => Object.fromEntries(FIELDS.map((id) => [id, $(id).value]));
$("voice").addEventListener("change", () => store.set(PROFILE, profile()));

// What is left on a customer's access code. Null for the owner's own, or one we don't know.
let pass = null, asking = 0;
const blocked = () => Boolean(pass && (pass.off || pass.expired || !pass.left));
async function checkCode() {
  const code = $("code").value.trim(), mark = ++asking;
  let found = null;
  if (code.length >= 12) {
    try { found = await (await fetch("/access", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }) })).json(); }
    catch { /* The server checks again when the recording is sent. */ }
  }
  if (mark !== asking) return;
  pass = found && "left" in found ? found : null;
  showLimits();
  pick(file);
}
function passText() {
  if (pass.off) return "This access code has been turned off.";
  if (pass.expired) return "This access code has expired.";
  if (!pass.left) return "This access code has no recordings left.";
  const day = new Date(pass.expires + "T12:00:00").toLocaleDateString("en-GB", { day: "numeric", month: "long" });
  return `This access code has ${pass.left} recording${pass.left === 1 ? "" : "s"} left, of up to ${limits.pilot_minutes} minutes${pass.left === 1 ? "" : " each"}. Use ${pass.left === 1 ? "it" : "them"} by ${day}.`;
}
function showLimits() {
  if (!limits) return;
  if (!limits.ready) { $("limits").textContent = "Writing isn’t switched on yet. The finished weeks below still work."; return; }
  const coded = $("code").value.trim();
  $("limits").textContent = pass ? passText() : coded ? `Recordings up to ${limits.pilot_minutes} minutes, with the full week.`
    : limits.showcase ? "Making your own needs an access code."
    : `Without an access code: up to ${limits.public_minutes} minutes, with the recap and Monday’s email.`;
}
let typing;
$("code").addEventListener("input", () => { pass = null; asking++; showLimits(); pick(file); clearTimeout(typing); typing = setTimeout(checkCode, 400); });
$("kind").addEventListener("change", () => store.set(PROFILE, profile()));
fetch("/config.json").then((r) => r.json()).then((c) => {
  limits = c;
  if (c.contact) {
    for (const link of document.querySelectorAll("[data-offer]")) {
      const to = new URL(c.contact);
      if (c.contact_field) { to.searchParams.set("usp", "pp_url"); to.searchParams.set(c.contact_field, link.dataset.offer); }
      link.href = to;
      link.hidden = false;
    }
    $("offers").hidden = false;
  }
  showLimits();
  pick(file);
  checkCode();
}).catch(() => fail("We couldn’t reach the server. Check your connection and reload."));

// --- choosing a file ---
function pick(chosen) {
  file = chosen || null;
  $("fileName").textContent = file ? file.name : "Choose a recording";
  $("fileHint").textContent = file ? "Choose a different file" : "Audio or video, or drop it here";
  $("drop").classList.toggle("has", Boolean(file));
  $("go").disabled = !file || busy || !limits?.ready || (limits.showcase && !$("code").value.trim()) || blocked();
}
$("file").addEventListener("change", (e) => { if (e.target.files[0]) { fail(""); pick(e.target.files[0]); } });
for (const type of ["dragenter", "dragover"]) $("drop").addEventListener(type, (e) => { e.preventDefault(); $("drop").classList.add("over"); });
for (const type of ["dragleave", "drop"]) $("drop").addEventListener(type, () => $("drop").classList.remove("over"));
$("drop").addEventListener("drop", (e) => { e.preventDefault(); if (e.dataTransfer.files[0]) { fail(""); pick(e.dataTransfer.files[0]); } });

// Pull a small mono track out of the file here, so a long video never has to be uploaded.
async function shrink(source, maxMinutes) {
  let m;
  try {
    m = await import("/static/vendor/mediabunny.min.mjs");
    const input = new m.Input({ formats: m.ALL_FORMATS, source: new m.BlobSource(source) });
    const seconds = await input.computeDuration();
    if (seconds > maxMinutes * 60 + 1) return { tooLong: true };
    const output = new m.Output({ format: new m.OggOutputFormat(), target: new m.BufferTarget() });
    const job = await m.Conversion.init({
      input, output, showWarnings: false,
      video: { discard: true },
      audio: (_, n) => n > 1 ? { discard: true } : { codec: "opus", numberOfChannels: 1, sampleRate: 48000, bitrate: 32000 },
    });
    if (!job.isValid) throw new Error("not convertible here");
    job.onProgress = (p) => say(`Preparing the audio on your device: ${Math.round(p * 100)}%`);
    await job.execute();
    return { blob: new File([output.target.buffer], "audio.ogg", { type: "audio/ogg" }) };
  } catch (error) {
    console.info("Using the original file:", error?.message);
    return { blob: source };
  }
}

// --- writing ---
const STEPS = {
  listen: (e) => e.total > 1 ? `Listening to the recording: ${e.done} of ${e.total} parts` : "Listening to the recording",
  plan: () => "Finding the main ideas and planning the week",
};
function handle(event) {
  if (event.type === "step") say(STEPS[event.step](event));
  if (event.type === "transcript") Object.assign(kit, { paragraphs: event.paragraphs, fixes: event.fixes, seconds: event.seconds, levels: event.levels });
  if (event.type === "brief") {
    kit.brief = event.brief;
    kit.ticket = event.ticket;
    kit.expected = kit.pilot ? DAYS : DAYS.slice(0, 2);
    say("Writing and checking each email");
  }
  if (event.type === "piece") {
    kit.pieces[event.piece.id] = event.piece;
    if (!current && event.piece.kind === "email") open(event.piece.id);
  }
  if (event.type === "piece_failed") kit.failed[event.id] = event.message;
  if (event.type === "done") { kit.done = true; if ("claims_checked" in event) kit.claimsChecked = event.claims_checked; }
  if (event.type === "error") throw new Error(event.message);
  paint();
}

async function follow(job) {
  for await (const message of job) {
    if (message.type === "data") {
      const event = JSON.parse(message.data[0]);
      handle(event);
      if (event.type === "done") return;
    }
    if (message.type === "status" && message.stage === "error") throw new Error("The connection to the server was lost. Please try again.");
    if (message.type === "status" && message.stage === "pending" && message.position > 0 && !kit.paragraphs) say(`Waiting for a free place. ${message.position} ahead of you.`);
  }
  throw new Error("The connection to the server was lost. Please try again.");
}
const connect = async () => (await import("/static/vendor/gradio-client.min.js")).Client.connect(location.origin, { events: ["data", "status"] });
async function writeAgain(piece) {
  if (busy) return;
  busy = true;
  fail("");
  kit.expected = [piece.id];
  const before = kit.pieces[piece.id];
  delete kit.pieces[piece.id];
  say(`Writing ${piece.label} again`);
  paint();
  try {
    await follow((await connect()).submit("/write_again", [kit.ticket, [piece.id]]));
    if (!kit.pieces[piece.id]) throw new Error(kit.failed[piece.id] || "That didn’t finish. Please try again.");
    delete kit.approved[piece.id];
    say("Here is a new version.");
  } catch (error) {
    kit.pieces[piece.id] = before;
    say("");
    fail(error.message);
  }
  delete kit.failed[piece.id];
  busy = false;
  keep();
  open(piece.id);
}

const spent = (message) => /GPU time/.test(message);
async function finish(client, ids) {
  say(ids.length > 1 ? `Writing the last ${ids.length}` : "Writing the last one");
  for (const id of ids) delete kit.failed[id];
  kit.expected = ids;
  paint();
  try { await follow(client.submit("/write_again", [kit.ticket, ids])); }
  catch (error) { for (const id of ids) if (!kit.pieces[id]) kit.failed[id] ||= error.message || "Didn’t finish"; }
}
function report() {
  const failed = Object.values(kit.failed), out = failed.find(spent);
  say(!failed.length ? "Your week is ready. Read each email before you use it."
    : out ? "Your week is saved, but not finished." : `Your week is ready, except for ${failed.length} that didn’t finish.`);
  fail(out ? `${out} Then press Finish my week.` : failed[0] && !Object.keys(kit.pieces).length ? failed[0] : "");
  if (!store.set(KIT, kit)) fail("This browser couldn’t save your week, so download anything you want to keep before you leave.");
}
$("finish").addEventListener("click", async () => {
  if (busy) return;
  busy = true;
  fail("");
  try { await finish(await connect(), Object.keys(kit.failed)); report(); }
  catch { fail("We couldn’t reach the server. Check your connection and try again."); }
  busy = false;
  open(current || DAYS.find((d) => kit.pieces[d]) || "transcript");
});

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!file || busy) return;
  busy = true;
  fail("");
  const options = profile(), pilot = Boolean(options.code.trim());
  store.set(PROFILE, options);
  current = null;
  kit = { pieces: {}, failed: {}, approved: {}, expected: [], pilot, sender: options.sender, colour: options.colour };
  say("Preparing the audio on your device");
  $("view").replaceChildren();
  paint();
  window.scrollTo(0, 0);
  try {
    const { blob, tooLong } = await shrink(file, pilot ? limits.pilot_minutes : limits.public_minutes);
    if (tooLong) throw new Error(pilot
      ? `This recording is longer than ${limits.pilot_minutes} minutes.`
      : `The free demo takes recordings up to ${limits.public_minutes} minutes. Try a shorter clip, or add an access code.`);
    if (blob.size > MAX_FALLBACK) throw new Error("This file is too large for this browser to prepare. Export the audio as MP3 and try that.");
    say("Uploading");
    const { handle_file } = await import("/static/vendor/gradio-client.min.js");
    const client = await connect();
    const job = client.submit("/make_kit", { file: handle_file(blob), options });
    await follow(job);
    const late = Object.keys(kit.failed).filter((id) => !spent(kit.failed[id]));
    if (late.length) await finish(client, late);
    if (audioUrl) URL.revokeObjectURL(audioUrl);
    audioUrl = URL.createObjectURL(file);
    $("player").src = audioUrl;
    report();
    if (!current) current = "transcript";
  } catch (error) {
    say("");
    fail(error.message || "Something went wrong. Please try again.");
    if (!Object.keys(kit.pieces).length) kit = null;
  } finally {
    busy = false;
    pick(file);
    checkCode();
    paint();
    if (current) open(current); else if (!kit) example("talk");
  }
});

// --- showing the week ---
const mine = () => Boolean(kit && !kit.example);
function paint() {
  const has = Boolean(kit && (Object.keys(kit.pieces).length || (mine() && kit.paragraphs)));
  $("finish").hidden = busy || !mine() || !kit.ticket || !Object.keys(kit.failed).length;
  document.body.classList.toggle("busy", busy);
  $("intro").hidden = busy || mine();
  $("result").hidden = !has;
  $("again").hidden = !mine() || busy;
  $("examples").hidden = busy || mine();
  $("title").textContent = kit?.example ? kit.label : kit?.brief?.title || (kit ? "Your recording" : "");
  for (const b of $("examples").children) b.setAttribute("aria-pressed", String(kit?.example && kit.name === b.dataset.example));
  for (const pane of $("window").children) {
    const id = pane.dataset.id, piece = kit?.pieces[id], failed = kit?.failed[id];
    const waiting = busy && !piece && !failed && (kit?.expected.includes(id));
    pane.classList.toggle("lit", Boolean(piece));
    pane.classList.toggle("working", Boolean(waiting));
    pane.classList.toggle("failed", Boolean(failed));
    pane.classList.toggle("approved", Boolean(kit?.approved[id]));
    pane.disabled = !piece;
    pane.setAttribute("aria-current", String(current === id));
    pane.querySelector("small").textContent = failed ? "Didn’t finish" : piece ? piece.email.subject : waiting ? "Writing" : "";
  }
  for (const tab of document.querySelectorAll(".tabs button")) {
    const id = tab.dataset.tab;
    tab.setAttribute("aria-current", String(current === id || (id === "email" && DAYS.includes(current))));
    tab.disabled = id === "email" ? !DAYS.some((d) => kit?.pieces[d]) : id === "social" ? !kit?.pieces.social : id === "quotes" ? !kit?.brief : !kit?.paragraphs;
  }
  drawWave();
}
const BARS = 180;
for (let n = 0; n < BARS; n++) { const bar = document.createElement("i"); bar.style.setProperty("--n", n); $("wave").append(bar); }
function drawWave() {
  const levels = kit?.levels?.length ? kit.levels : null, seconds = kit?.seconds || 0;
  const spots = !seconds ? [] : current === "quotes" ? kit.brief.quotes.map((q) => [q.start, q.end]) : kit.pieces[current]?.moments || [];
  $("wave").classList.toggle("playable", Boolean(audioUrl && seconds));
  [...$("wave").children].forEach((bar, n) => {
    const from = seconds * n / BARS, to = seconds * (n + 1) / BARS;
    bar.style.setProperty("--h", levels ? Math.max(4, levels[Math.floor(n * levels.length / BARS)]) : busy ? 60 : 4);
    bar.classList.toggle("on", spots.some(([a, b]) => a < to && b > from));
  });
  const where = spots.map(([a, b]) => audioUrl
    ? el("button", { type: "button", textContent: clock(a), ariaLabel: `Play from ${clock(a)}`, onclick: () => play(a, b) })
    : el("span", { textContent: clock(a) }));
  $("moments").replaceChildren(...(where.length ? [current === "quotes" ? "The best lines are at" : "This email quotes the recording at", ...where] : []));
}
$("wave").addEventListener("click", (e) => { if (audioUrl && kit?.seconds && e.target.tagName === "I") play(kit.seconds * e.target.style.getPropertyValue("--n") / BARS); });
function open(id) {
  current = id;
  const view = $("view");
  view.replaceChildren(id === "social" ? socialView() : id === "quotes" ? quotesView() : id === "transcript" ? transcriptView() : mailView(kit.pieces[id]));
  $("player").hidden = !(audioUrl && (id === "quotes" || id === "transcript"));
  paint();
}
$("window").addEventListener("click", (e) => { const p = e.target.closest(".pane"); if (p && !p.disabled) { open(p.dataset.id); $("view").focus({ preventScroll: true }); } });
document.querySelector(".tabs").addEventListener("click", (e) => { const tab = e.target.dataset.tab; if (tab) open(tab === "email" ? DAYS.find((d) => kit.pieces[d]) : tab); });

function checks(piece) {
  const items = piece.problems.map((p) => el("li", {}, el("strong", { textContent: `“${p.excerpt}” ` }), p.why));
  if (piece.removed_quotes) items.push(el("li", { textContent: `We removed ${piece.removed_quotes === 1 ? "a quote" : piece.removed_quotes + " quotes"} that didn’t match the recording.` }));
  return items.length ? el("div", { className: "check" }, el("h3", { textContent: "Check before you send" }), el("ul", {}, ...items)) : null;
}
function references(piece) {
  if (!piece.references?.length) return null;
  return el("div", { className: "refs" }, el("h3", { textContent: "Bible references to confirm" }), el("ul", {}, ...piece.references.map((r) => el("li", { textContent: r }))));
}
async function copy(button, text, html) {
  const label = button.dataset.label ||= button.textContent;
  try {
    if (html && window.ClipboardItem) {
      await navigator.clipboard.write([new ClipboardItem({ "text/html": new Blob([html], { type: "text/html" }), "text/plain": new Blob([text], { type: "text/plain" }) })]);
    } else await navigator.clipboard.writeText(text);
    button.textContent = "Copied";
  } catch { button.textContent = "Couldn’t copy. Use download."; }
  setTimeout(() => { button.textContent = label; }, 2200);
}
function button(text, onclick, className = "plain") { return el("button", { type: "button", className, textContent: text, onclick }); }
function download(name, text) {
  const url = URL.createObjectURL(text instanceof Blob ? text : new Blob([text], { type: "text/html" }));
  el("a", { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function mailView(piece) {
  const frame = el("iframe", { title: `${piece.label} email preview`, srcdoc: piece.html });
  // Same-origin without scripts: lets us measure the height, runs nothing.
  frame.setAttribute("sandbox", "allow-same-origin");
  const fit = () => { const body = frame.contentDocument?.body; if (body) frame.style.height = body.scrollHeight + 4 + "px"; };
  frame.onload = () => { fit(); new ResizeObserver(fit).observe(frame.contentDocument.body); };
  const approved = kit.approved[piece.id];
  return el("div", { className: "mail" },
    el("div", {},
      el("p", { className: "subject" }, el("b", { textContent: piece.email.subject }), el("span", { textContent: piece.email.preheader })),
      frame),
    el("aside", { className: "side" },
      checks(piece),
      references(piece),
      el("div", { className: "buttons" },
        button(approved ? "Approved. Undo" : "Approve", () => approve(piece), approved ? "plain" : "primary"),
        button("Edit", () => $("view").replaceChildren(editView(piece))),
        kit.ticket ? button("Write this one again", () => writeAgain(piece)) : null,
        button("Copy designed email", (e) => copy(e.currentTarget, piece.plain, piece.html)),
        button("Copy plain text", (e) => copy(e.currentTarget, `${piece.email.subject}\n\n${piece.plain}`)),
        button("Download HTML", () => download(`${piece.id}.html`, piece.html))),
      el("p", { className: "fine", textContent: (kit.claimsChecked === false ? "Quotes are checked automatically. Other claims aren’t in this free version, so read for accuracy. " : "") + "Emails you approve teach the next week your voice. They stay in this browser." })));
}
function approve(piece) {
  if (kit.approved[piece.id]) delete kit.approved[piece.id];
  else {
    kit.approved[piece.id] = true;
    if (!kit.example) {
      // Newest first, and never past what the server accepts.
      const rest = $("samples").value.split("\n\n---\n\n").filter((s) => s.trim() && s !== piece.plain);
      $("samples").value = [piece.plain, ...rest].join("\n\n---\n\n").slice(0, 20000);
      store.set(PROFILE, profile());
    }
  }
  keep();
  open(piece.id);
}
const keep = () => { if (!kit.example) store.set(KIT, kit); };

function editView(piece) {
  const names = { paragraph: "Paragraph", quote: "Quote", scripture: "Scripture", action: "Something to do" };
  const field = (label, value, rows) => {
    const input = rows ? el("textarea", { rows, value }) : el("input", { value });
    return [el("label", {}, label, input), input];
  };
  const [subjectL, subject] = field("Subject", piece.email.subject);
  const [preL, preheader] = field("Preview line", piece.email.preheader);
  const [headL, headline] = field("Headline", piece.email.headline);
  const rows = piece.email.blocks.map((block) => {
    const [textL, text] = field("Text", block.text, Math.max(2, Math.ceil(block.text.length / 80)));
    const [refL, reference] = field("Reference", block.reference);
    const set = el("fieldset", {}, el("legend", { textContent: names[block.type] }), textL, block.type === "scripture" ? refL : null);
    set.append(button("Remove", () => set.remove(), "link"));
    return { set, read: () => ({ type: block.type, text: text.value.trim(), reference: reference.value.trim() }) };
  });
  const form = el("form", { className: "edit" }, subjectL, preL, headL, ...rows.map((r) => r.set),
    el("div", { className: "actions" }, el("button", { type: "submit", className: "primary", textContent: "Save changes" }), button("Cancel", () => open(piece.id), "link")));
  form.onsubmit = async (e) => {
    e.preventDefault();
    const email = {
      subject: subject.value.trim(), preheader: preheader.value.trim(), headline: headline.value.trim(),
      blocks: rows.filter((r) => r.set.isConnected).map((r) => r.read()).filter((b) => b.text || b.reference),
    };
    try {
      const response = await fetch("/render", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, sender: kit.sender, colour: kit.colour }) });
      if (!response.ok) throw new Error();
      const all = JSON.stringify(email);
      Object.assign(piece, await response.json(), { email, removed_quotes: 0 });
      piece.problems = piece.problems.filter((p) => all.includes(JSON.stringify(p.excerpt).slice(1, -1)));
      piece.references = piece.references.filter((r) => all.includes(r));
      delete kit.approved[piece.id];
      fail("");
      keep();
      open(piece.id);
    } catch { fail("Your changes weren’t saved. Check your connection and try again."); }
  };
  return form;
}

// Counts the way X does: links are 23, and emoji and some symbols are 2.
function xLength(text) {
  const links = text.match(/https?:\/\/\S+/g) || [], rest = text.replace(/https?:\/\/\S+/g, "");
  return links.length * 23 + [...rest].reduce((n, c) => {
    const p = c.codePointAt(0);
    return n + (p <= 4351 || (p >= 8192 && p <= 8205) || (p >= 8208 && p <= 8223) || (p >= 8242 && p <= 8247) ? 1 : 2);
  }, 0);
}
function threadParts(post) {
  return [el("ol", { className: "thread" }, ...post.parts.map((part, n) => el("li", {},
    el("p", { textContent: part }),
    el("div", { className: "row" }, el("span", { className: "fine", textContent: `Post ${n + 1} of ${post.parts.length}, ${xLength(part)} of 280 characters` }),
      Object.assign(button("Copy", (e) => copy(e.currentTarget, part)), { ariaLabel: `Copy post ${n + 1}` }))))),
    button("Copy whole thread", (e) => copy(e.currentTarget, post.text))];
}
function socialView() {
  const piece = kit.pieces.social;
  return el("div", {}, checks(piece), el("div", { className: "cards" }, ...piece.posts.map((post) =>
    el("article", { className: "post" }, el("h3", { textContent: post.name }), ...(post.parts ? threadParts(post) : [el("p", { textContent: post.text }), button("Copy", (e) => copy(e.currentTarget, post.text))])))));
}
let stopAt = null;
function play(start, end) {
  const player = $("player");
  player.currentTime = Math.max(0, start - 0.2);
  stopAt = end ? end + 0.3 : null;
  player.play().catch(() => fail("This browser can’t play the recording, but the times are still correct."));
}
$("player").addEventListener("timeupdate", () => { if (stopAt && $("player").currentTime >= stopAt) { $("player").pause(); stopAt = null; } });

function quotesView() {
  if (!kit.brief.quotes.length) return el("p", { textContent: "No short quotes stood out in this recording." });
  return el("div", { className: "cards" }, ...kit.brief.quotes.map((q) => el("article", { className: "quote" },
    el("blockquote", { textContent: `“${q.text}”` }),
    el("div", { className: "fine", textContent: `${clock(q.start)} to ${clock(q.end)}. ${q.why}` }),
    el("div", { className: "row" }, audioUrl ? button("Play", () => play(q.start, q.end)) : null, button("Copy", (e) => copy(e.currentTarget, q.text)), button("Make image", () => openCard(q))))));
}

// --- quote images, drawn on this device ---
let cardQuote = null;
const light = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => { const v = parseInt(hex.slice(i, i + 2), 16) / 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a, b) => { const [x, y] = [light(a), light(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
function wrap(ctx, text, width) {
  const lines = [""];
  for (const word of text.split(/\s+/)) {
    const joined = lines.at(-1) ? `${lines.at(-1)} ${word}` : word;
    if (!lines.at(-1) || ctx.measureText(joined).width <= width) lines[lines.length - 1] = joined;
    else lines.push(word);
  }
  return lines;
}
async function drawCard() {
  await Promise.all([document.fonts.load("80px Caprasimo"), document.fonts.load("600 38px Figtree")]);
  const canvas = $("canvas"), ctx = canvas.getContext("2d"), width = 1080, height = Number($("shape").value), side = 90;
  // Stories keep the top and bottom clear for the app's own buttons.
  const top = height === 1920 ? 270 : side, bottom = height - (height === 1920 ? 340 : side);
  canvas.width = width;
  canvas.height = height;
  const back = $("cardColour").value, ink = contrast(back, "#ffffff") >= contrast(back, "#1a2a42") ? "#ffffff" : "#1a2a42";
  const glow = contrast(back, "#f0a04b") >= 3 ? "#f0a04b" : ink;
  ctx.fillStyle = back;
  ctx.fillRect(0, 0, width, height);
  const text = `“${cardQuote.text}”`, waveTop = bottom - 250, room = waveTop - 60 - top;
  let size = 132, lines;
  do {
    size -= 4;
    ctx.font = `${size}px Caprasimo, Georgia, serif`;
    lines = wrap(ctx, text, width - side * 2);
  } while (size > 28 && (lines.length * size * 1.14 > room || lines.some((l) => ctx.measureText(l).width > width - side * 2)));
  ctx.fillStyle = ink;
  ctx.textBaseline = "top";
  lines.forEach((line, n) => ctx.fillText(line, side, top + n * size * 1.14));
  const levels = kit.levels?.length ? kit.levels : null, bars = 90, step = (width - side * 2) / bars;
  for (let n = 0; n < bars; n++) {
    const from = kit.seconds * n / bars, to = kit.seconds * (n + 1) / bars, on = cardQuote.start < to && cardQuote.end > from;
    const tall = Math.max(6, (levels ? levels[Math.floor(n * levels.length / bars)] : 40) * 1.4);
    ctx.globalAlpha = on ? 1 : 0.32;
    ctx.fillStyle = on ? glow : ink;
    ctx.beginPath();
    ctx.roundRect(side + n * step, waveTop + 70 - tall / 2, step * 0.62, tall, step * 0.3);
    ctx.fill();
  }
  ctx.globalAlpha = 1;
  ctx.fillStyle = ink;
  ctx.font = "600 38px Figtree, sans-serif";
  ctx.textBaseline = "alphabetic";
  ctx.fillText(kit.sender || "", side, bottom, width - side * 2);
  canvas.setAttribute("aria-label", `${text} ${kit.sender || ""}`);
}
function openCard(quote) {
  cardQuote = quote;
  $("cardColour").value = /^#[0-9a-f]{6}$/i.test(kit.colour) ? kit.colour : "#1a2a42";
  $("card").showModal();
  drawCard();
}
$("shape").addEventListener("change", drawCard);
$("cardColour").addEventListener("input", drawCard);
$("closeCard").addEventListener("click", () => $("card").close());
$("saveCard").addEventListener("click", () => $("canvas").toBlob((blob) => {
  const words = cardQuote.text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "-").split("-").filter(Boolean).slice(0, 5).join("-");
  download(`${words || "quote"}.png`, blob);
}, "image/png"));
function transcriptView() {
  const fixes = kit.fixes?.length ? el("p", { className: "fine", textContent: "Spelling corrected from your list: " + kit.fixes.map((f) => `${f.from} to ${f.to}`).join(", ") + "." }) : null;
  return el("div", {}, fixes, ...kit.paragraphs.map((p) => el("div", { className: "para" },
    el("button", { type: "button", className: "time", textContent: clock(p.t), disabled: !audioUrl, onclick: () => play(p.t) }), el("p", { textContent: p.text }))));
}

// --- examples, new week, and picking up where you left off ---
async function example(name) {
  try {
    const response = await fetch(`/static/example-${name}.json`, { cache: "no-cache" });
    if (!response.ok) throw new Error();
    const loaded = await response.json();
    if (busy || mine()) return;
    kit = { ...loaded, name };
    open("recap");
  } catch { fail("The example didn’t load. Reload the page to try again."); }
}
$("examples").addEventListener("click", (e) => { if (e.target.dataset.example) example(e.target.dataset.example); });
$("again").addEventListener("click", () => {
  if (!confirm("Start a new week? This one will be removed from this browser.")) return;
  store.drop(KIT);
  kit = null; current = null;
  if (audioUrl) { URL.revokeObjectURL(audioUrl); audioUrl = null; $("player").removeAttribute("src"); }
  $("player").hidden = true;
  say(""); fail(""); example("talk");
  window.scrollTo(0, 0);
});
addEventListener("beforeunload", (e) => { if (busy) e.preventDefault(); });
const earlier = store.get(KIT);
if (earlier?.pieces?.recap || (earlier?.ticket && earlier.paragraphs)) {
  kit = earlier;
  say("Here is the last week you made.");
  open(DAYS.find((d) => kit.pieces[d]) || "transcript");
} else example("talk");
