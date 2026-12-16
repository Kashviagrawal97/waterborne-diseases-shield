// =====================================================================
// FLOATING CHATBOT (bottom-right bubble) - talks to POST /chat
// (moved here unchanged from the old script.js; uses API_BASE from script.js)
// =====================================================================
const chatFab = document.getElementById("chatFab");
const chatPanel = document.getElementById("chatPanel");
const chatHint = document.getElementById("chatHint");
const chatMessages = document.getElementById("chatMessages");
const chatChips = document.getElementById("chatChips");
const chatForm = document.getElementById("chatForm");
const chatInput = document.getElementById("chatInput");
const chatSend = document.getElementById("chatSend");
const chatLang = document.getElementById("chatLang");

let chatHistory = [];     // last few messages, sent to the backend for context
let chatBusy = false;
let chatGreeted = false;

function setChatOpen(open) {
  chatPanel.classList.toggle("open", open);
  chatFab.classList.toggle("open", open);
  chatFab.setAttribute("aria-expanded", String(open));
  chatFab.setAttribute("aria-label", open ? "Close health assistant" : "Open health assistant");
  if (open) {
    chatHint.classList.add("hidden");
    if (!chatGreeted) {
      addChatMessage("bot", "Namaste! I can answer questions about safe drinking water, hygiene and preventing diarrhoea. You can ask in English or Hindi.");
      chatGreeted = true;
    }
    setTimeout(() => chatInput.focus(), 150);
  }
}

chatFab.addEventListener("click", () => setChatOpen(!chatPanel.classList.contains("open")));
document.getElementById("chatClose").addEventListener("click", () => setChatOpen(false));
document.addEventListener("keydown", (e) => { if (e.key === "Escape") setChatOpen(false); });

function addChatMessage(role, text, isError = false) {
  const div = document.createElement("div");
  div.className = `msg ${role}${isError ? " error" : ""}`;
  div.textContent = text;                       // textContent: no HTML injection possible
  chatMessages.appendChild(div);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  return div;
}

async function sendChat(text) {
  text = text.trim();
  if (chatBusy || !text) return;
  chatBusy = true;
  chatSend.disabled = true;
  chatChips.classList.add("hidden");
  addChatMessage("user", text);

  const typing = document.createElement("div");
  typing.className = "msg bot typing";
  typing.innerHTML = "<span></span><span></span><span></span>";
  chatMessages.appendChild(typing);
  chatMessages.scrollTop = chatMessages.scrollHeight;

  try {
    const res = await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text, language: chatLang.value, history: chatHistory }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      // 503/502 carry a readable message; 422 (validation) carries a list
      throw new Error(typeof data.detail === "string" ? data.detail : "Please type a shorter question (max 500 characters).");
    }
    typing.remove();
    addChatMessage("bot", data.reply);
    chatHistory.push({ role: "user", content: text }, { role: "assistant", content: data.reply });
    chatHistory = chatHistory.slice(-8);
  } catch (err) {
    typing.remove();
    const unreachable = err instanceof TypeError;   // network failure (backend down)
    addChatMessage("bot", unreachable ? "Can't reach the server. Is the backend running?" : err.message, true);
  } finally {
    chatBusy = false;
    chatSend.disabled = false;
    chatInput.focus();
  }
}

chatForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = chatInput.value;
  chatInput.value = "";
  sendChat(text);
});

chatChips.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => sendChat(chip.dataset.q));
});


// =====================================================================
// CHATBOT: Hindi on-screen keyboard + voice input (microphone)
// =====================================================================
const hindiKb = document.getElementById("hindiKb");
const chatKbd = document.getElementById("chatKbd");
const chatMic = document.getElementById("chatMic");

// ---------- Hindi keyboard ----------
// Keys that start with the dotted circle are vowel signs: only the sign itself is typed.
const HINDI_KEYS = [
  "अ", "आ", "इ", "ई", "उ", "ऊ", "ऋ", "ए", "ऐ", "ओ", "औ", "ऑ",
  "◌ा", "◌ि", "◌ी", "◌ु", "◌ू", "◌ृ", "◌े", "◌ै", "◌ो", "◌ौ", "◌ं", "◌ः",
  "◌ँ", "◌्", "◌़", "।", ",", "?", ".", "0", "1", "2", "3", "4",
  "क", "ख", "ग", "घ", "ङ", "च", "छ", "ज", "झ", "ञ", "ट", "ठ",
  "ड", "ढ", "ण", "त", "थ", "द", "ध", "न", "प", "फ", "ब", "भ",
  "म", "य", "र", "ल", "व", "श", "ष", "स", "ह", "क्ष", "त्र", "ज्ञ",
];

function buildHindiKeyboard() {
  HINDI_KEYS.forEach((k) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = k;
    b.dataset.ch = k.startsWith("◌") ? k.slice(1) : k;
    hindiKb.appendChild(b);
  });
  [["k-space", "space", "space"], ["k-back", "back", "⌫"], ["k-done", "done", "Done"]].forEach(([cls, action, label]) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = cls;
    b.dataset.action = action;
    b.textContent = label;
    hindiKb.appendChild(b);
  });
}

function insertAtCaret(text) {
  const v = chatInput.value;
  const start = chatInput.selectionStart ?? v.length;
  const end = chatInput.selectionEnd ?? start;
  chatInput.value = v.slice(0, start) + text + v.slice(end);
  const pos = start + text.length;
  chatInput.setSelectionRange(pos, pos);
}

function backspaceAtCaret() {
  const v = chatInput.value;
  const start = chatInput.selectionStart ?? v.length;
  const end = chatInput.selectionEnd ?? start;
  if (end > start) {                               // a selection: delete it
    chatInput.value = v.slice(0, start) + v.slice(end);
    chatInput.setSelectionRange(start, start);
    return;
  }
  const before = Array.from(v.slice(0, start));    // by whole character, not by code unit
  const removed = before.pop() || "";
  const newBefore = before.join("");
  chatInput.value = newBefore + v.slice(start);
  chatInput.setSelectionRange(newBefore.length, newBefore.length);
}

function setHindiKeyboard(open) {
  hindiKb.hidden = !open;
  chatPanel.classList.toggle("kb-open", open);
  chatKbd.classList.toggle("active", open);
  chatKbd.setAttribute("aria-pressed", String(open));
  if (open) chatInput.focus();
}

buildHindiKeyboard();
chatKbd.addEventListener("click", () => setHindiKeyboard(hindiKb.hidden));
hindiKb.addEventListener("mousedown", (e) => e.preventDefault());   // keep the cursor in the input box
hindiKb.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  if (b.dataset.action === "space") insertAtCaret(" ");
  else if (b.dataset.action === "back") backspaceAtCaret();
  else if (b.dataset.action === "done") setHindiKeyboard(false);
  else insertAtCaret(b.dataset.ch);
  chatInput.focus();
});

// ---------- Voice input (Web Speech API: Chrome / Edge) ----------
const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
let recognizer = null;
let listening = false;

// "Auto" and "Hindi" listen for Hindi; "English" listens for English.
function micLang() { return chatLang.value === "English" ? "en-IN" : "hi-IN"; }

function setListeningUI(on) {
  listening = on;
  chatMic.classList.toggle("listening", on);
  chatInput.placeholder = on ? "Listening... speak now" : "Type or speak your question...";
}

function startListening() {
  if (!SpeechRec) {
    addChatMessage("bot", "Voice input is not supported in this browser. Please use Google Chrome or Microsoft Edge.", true);
    return;
  }
  if (chatBusy) return;
  const rec = new SpeechRec();
  recognizer = rec;
  rec.lang = micLang();
  rec.interimResults = true;
  rec.continuous = false;
  let gotFinal = false;

  rec.onstart = () => setListeningUI(true);
  rec.onresult = (e) => {
    const results = Array.from(e.results);
    chatInput.value = results.map((r) => r[0].transcript).join("");     // shows words while you speak
    if (results.some((r) => r.isFinal)) gotFinal = true;
  };
  rec.onerror = (e) => {
    const messages = {
      "not-allowed": "Microphone is blocked. Allow the microphone for this page (lock icon in the address bar) and try again.",
      "service-not-allowed": "Microphone is blocked. Allow the microphone for this page and try again.",
      "no-speech": "I did not hear anything. Tap the mic and speak again.",
      "audio-capture": "No microphone was found on this device.",
      "network": "Voice input needs an internet connection.",
    };
    if (e.error !== "aborted") addChatMessage("bot", messages[e.error] || "Voice input failed. Please try again or type your question.", true);
  };
  rec.onend = () => {
    setListeningUI(false);
    const text = chatInput.value.trim();
    if (gotFinal && text) {                       // what you said is sent automatically
      chatInput.value = "";
      sendChat(text);
    }
  };
  try {
    rec.start();
  } catch (err) {
    setListeningUI(false);
  }
}

chatMic.addEventListener("click", () => {
  if (listening && recognizer) recognizer.stop();   // tap again to stop and send
  else startListening();
});
chatLang.addEventListener("change", () => { if (listening && recognizer) recognizer.abort(); });
chatFab.addEventListener("click", () => { if (listening && recognizer && !chatPanel.classList.contains("open")) recognizer.abort(); });
