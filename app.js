// app.js — Canvas AI chat frontend
// API base URL — points to the Mac's local network IP so iPhone can reach it
// If your Mac's IP changes, update this (check System Settings → Wi-Fi → Details)
const API_BASE = "http://192.168.4.201:5001";

// ── State ─────────────────────────────────────────────────────────────────

let lastMessageId = -1;
let isSending = false;
let pollInterval = null;

// ── DOM refs ──────────────────────────────────────────────────────────────

const messagesContainer = document.getElementById("messages");
const messageInput = document.getElementById("message-input");
const sendBtn = document.getElementById("send-btn");
const errorToast = document.getElementById("error-toast");

// ── Utilities ─────────────────────────────────────────────────────────────

function formatTime(isoString) {
  const date = new Date(isoString);
  const now = new Date();
  const isToday =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();

  const timeStr = date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

  if (isToday) return timeStr;

  // Yesterday
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const isYesterday =
    date.getFullYear() === yesterday.getFullYear() &&
    date.getMonth() === yesterday.getMonth() &&
    date.getDate() === yesterday.getDate();

  if (isYesterday) return `Yesterday ${timeStr}`;

  // Within last 7 days: show day name
  const diffDays = Math.floor((now - date) / (1000 * 60 * 60 * 24));
  if (diffDays < 7) {
    return date.toLocaleDateString([], { weekday: "short" }) + " " + timeStr;
  }

  return date.toLocaleDateString([], { month: "short", day: "numeric" }) + " " + timeStr;
}

function formatDateLabel(isoString) {
  const date = new Date(isoString);
  const now = new Date();
  const isToday =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate();

  if (isToday) return "Today";

  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  const isYesterday =
    date.getFullYear() === yesterday.getFullYear() &&
    date.getMonth() === yesterday.getMonth() &&
    date.getDate() === yesterday.getDate();

  if (isYesterday) return "Yesterday";

  return date.toLocaleDateString([], { weekday: "long", month: "long", day: "numeric" });
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.appendChild(document.createTextNode(str));
  return div.innerHTML;
}

function showError(message) {
  errorToast.textContent = message;
  errorToast.classList.add("visible");
  setTimeout(() => errorToast.classList.remove("visible"), 3500);
}

function scrollToBottom(smooth = true) {
  messagesContainer.scrollTo({
    top: messagesContainer.scrollHeight,
    behavior: smooth ? "smooth" : "instant",
  });
}

// ── Typing indicator ───────────────────────────────────────────────────────

function showTyping() {
  removeTyping();
  const row = document.createElement("div");
  row.id = "typing-indicator";
  row.className = "typing-row";
  row.innerHTML = `
    <div class="typing-bubble">
      <div class="typing-dot"></div>
      <div class="typing-dot"></div>
      <div class="typing-dot"></div>
    </div>
  `;
  messagesContainer.appendChild(row);
  scrollToBottom();
}

function removeTyping() {
  const existing = document.getElementById("typing-indicator");
  if (existing) existing.remove();
}

// ── Render messages ────────────────────────────────────────────────────────

function renderMessages(messages) {
  if (!messages || messages.length === 0) {
    if (lastMessageId === -1) {
      // Show empty state on first load with no messages
      messagesContainer.innerHTML = `
        <div class="empty-state">
          <div class="empty-state-icon">💬</div>
          <div>No messages yet.<br>Say hi to get started.</div>
        </div>
      `;
    }
    return;
  }

  // Check if there are genuinely new messages
  const latestId = messages[messages.length - 1].id;
  if (latestId === lastMessageId) return; // Nothing new

  // Remove empty state if present
  const emptyState = messagesContainer.querySelector(".empty-state");
  if (emptyState) emptyState.remove();

  // Find the first new message index
  let startIndex = 0;
  if (lastMessageId !== -1) {
    startIndex = messages.findIndex((m) => m.id > lastMessageId);
    if (startIndex === -1) return;
  } else {
    // First render — clear and render all
    messagesContainer.innerHTML = "";
  }

  const isFirstRender = lastMessageId === -1;
  let lastDateLabel = null;

  // For first render, figure out the last date label already shown
  // (not needed since we clear on first render)

  const fragment = document.createDocumentFragment();

  for (let i = startIndex; i < messages.length; i++) {
    const msg = messages[i];
    const dateLabel = formatDateLabel(msg.timestamp);

    // Insert date separator when date changes
    if (dateLabel !== lastDateLabel) {
      const sep = document.createElement("div");
      sep.className = "date-separator";
      sep.textContent = dateLabel;
      fragment.appendChild(sep);
      lastDateLabel = dateLabel;
    }

    const row = document.createElement("div");
    row.className = `message-row ${msg.role}`;
    row.dataset.id = msg.id;

    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.innerHTML = escapeHtml(msg.content).replace(/\n/g, "<br>");

    const ts = document.createElement("div");
    ts.className = "timestamp";
    ts.textContent = formatTime(msg.timestamp);

    row.appendChild(bubble);
    row.appendChild(ts);
    fragment.appendChild(row);
  }

  // Remove typing indicator before appending so new message appears in right place
  removeTyping();
  messagesContainer.appendChild(fragment);

  lastMessageId = latestId;
  scrollToBottom(!isFirstRender);
}

// ── Fetch messages ─────────────────────────────────────────────────────────

async function fetchMessages() {
  try {
    const res = await fetch(`${API_BASE}/api/messages`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const messages = await res.json();
    renderMessages(messages);
  } catch (err) {
    console.warn("Could not fetch messages:", err.message);
  }
}

// ── Send message ───────────────────────────────────────────────────────────

async function sendMessage() {
  const content = messageInput.value.trim();
  if (!content || isSending) return;

  isSending = true;
  sendBtn.disabled = true;
  messageInput.disabled = true;

  // Optimistically render the user message immediately
  const optimisticId = Date.now(); // temp id
  const optimisticMsg = {
    id: optimisticId,
    role: "user",
    content,
    timestamp: new Date().toISOString(),
  };

  // Remove empty state
  const emptyState = messagesContainer.querySelector(".empty-state");
  if (emptyState) emptyState.remove();

  const row = document.createElement("div");
  row.className = "message-row user";
  row.dataset.optimistic = "true";

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = escapeHtml(content).replace(/\n/g, "<br>");

  const ts = document.createElement("div");
  ts.className = "timestamp";
  ts.textContent = formatTime(optimisticMsg.timestamp);

  row.appendChild(bubble);
  row.appendChild(ts);
  messagesContainer.appendChild(row);
  scrollToBottom();

  messageInput.value = "";
  autoResize();

  showTyping();

  try {
    const res = await fetch(`${API_BASE}/api/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ content }),
    });

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.error || `HTTP ${res.status}`);
    }

    // Remove the optimistic message row — a proper fetch will get real IDs
    row.remove();

    // Fetch fresh messages (includes both user msg and AI response)
    await fetchMessages();

  } catch (err) {
    removeTyping();
    row.remove();
    showError("Couldn't send message. Try again.");
    // Restore the message in the input
    messageInput.value = content;
    autoResize();
    console.error("Send error:", err.message);
  } finally {
    isSending = false;
    sendBtn.disabled = false;
    messageInput.disabled = false;
    messageInput.focus();
  }
}

// ── Input auto-resize ──────────────────────────────────────────────────────

function autoResize() {
  messageInput.style.height = "auto";
  messageInput.style.height = Math.min(messageInput.scrollHeight, 120) + "px";

  // Enable/disable send button based on content
  const hasContent = messageInput.value.trim().length > 0;
  sendBtn.disabled = !hasContent || isSending;
}

// ── Polling ────────────────────────────────────────────────────────────────

function startPolling() {
  if (pollInterval) clearInterval(pollInterval);
  pollInterval = setInterval(fetchMessages, 5000);
}

// ── Init ───────────────────────────────────────────────────────────────────

function init() {
  // Initial load
  fetchMessages();
  startPolling();

  // Send on Enter (Shift+Enter for newline)
  messageInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });

  messageInput.addEventListener("input", autoResize);

  sendBtn.addEventListener("click", sendMessage);

  // Initial button state
  sendBtn.disabled = true;

  // Focus input on load
  messageInput.focus();
}

document.addEventListener("DOMContentLoaded", init);
