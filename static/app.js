const $ = (id) => document.getElementById(id);
const messages = $("messages");
const input = $("input");
const sendBtn = $("sendBtn");
const fileInput = $("file");
const dropzone = $("dropzone");
const browseBtn = $("browseBtn");
const statusDot = document.querySelector(".dot");
const statusText = $("statusText");
const filePill = $("filePill");
const composer = $("composer");
const resetBtn = $("resetBtn");

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function addMessage(role, html) {
  const wrap = document.createElement("div");
  wrap.className = `msg ${role}`;
  wrap.innerHTML = `
    <div class="avatar">${role === "user" ? "You" : "◆"}</div>
    <div class="bubble">${html}</div>
  `;
  messages.appendChild(wrap);
  messages.scrollTop = messages.scrollHeight;
  return wrap;
}

function addTyping() {
  return addMessage("bot", `<div class="typing"><span></span><span></span><span></span></div>`);
}

function setReady(filename, chunks) {
  statusDot.classList.remove("off");
  statusDot.classList.add("on");
  statusText.textContent = `Loaded · ${chunks} chunks`;
  filePill.textContent = filename;
  input.disabled = false;
  sendBtn.disabled = false;
  input.focus();
}

function setIdle() {
  statusDot.classList.remove("on");
  statusDot.classList.add("off");
  statusText.textContent = "No dataset loaded";
  filePill.textContent = "no file";
  input.disabled = true;
  sendBtn.disabled = true;
}

async function uploadFile(file) {
  const fd = new FormData();
  fd.append("file", file);
  statusText.textContent = "Processing…";
  const typing = addTyping();
  try {
    const r = await fetch("/upload", { method: "POST", body: fd });
    const data = await r.json();
    typing.remove();
    if (!r.ok) {
      addMessage("bot", `<p>⚠️ ${escapeHtml(data.error || "Upload failed")}</p>`);
      setIdle();
      return;
    }
    setReady(data.filename, data.chunks);
    addMessage(
      "bot",
      `<p>✅ <strong>${escapeHtml(data.filename)}</strong> indexed (${data.chunks} chunks).</p>
       <p class="muted">Preview: ${escapeHtml(data.preview)}</p>`
    );
  } catch (e) {
    typing.remove();
    addMessage("bot", `<p>⚠️ ${escapeHtml(e.message)}</p>`);
    setIdle();
  }
}

browseBtn.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", (e) => {
  if (e.target.files[0]) uploadFile(e.target.files[0]);
});

["dragenter", "dragover"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add("drag"); })
);
["dragleave", "drop"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove("drag"); })
);
dropzone.addEventListener("drop", (e) => {
  const f = e.dataTransfer.files[0];
  if (f) uploadFile(f);
});

composer.addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = input.value.trim();
  if (!q) return;
  addMessage("user", `<p>${escapeHtml(q)}</p>`);
  input.value = "";
  const typing = addTyping();
  try {
    const r = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: q }),
    });
    const data = await r.json();
    typing.remove();
    if (!r.ok) {
      addMessage("bot", `<p>⚠️ ${escapeHtml(data.error || "Error")}</p>`);
      return;
    }
    let html = `<p>${escapeHtml(data.answer)}</p>`;
    if (data.grounded && data.sources && data.sources.length) {
      html += `<div class="sources"><details><summary>Show ${data.sources.length} source snippet(s) · confidence ${data.confidence}</summary><ol>`;
      for (const s of data.sources) {
        html += `<li><span class="score">${s.score}</span>${escapeHtml(s.text)}${s.text.length >= 600 ? "…" : ""}</li>`;
      }
      html += `</ol></details></div>`;
    }
    addMessage("bot", html);
  } catch (err) {
    typing.remove();
    addMessage("bot", `<p>⚠️ ${escapeHtml(err.message)}</p>`);
  }
});

resetBtn.addEventListener("click", async () => {
  await fetch("/reset", { method: "POST" });
  messages.innerHTML = "";
  addMessage("bot", `<p>Session cleared. Upload a new dataset to continue.</p>`);
  setIdle();
});

setIdle();
