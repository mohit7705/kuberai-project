// The only module that calls fetch. Money arrives as strings and stays strings.

export const USER_ID_PATTERN = /^[A-Za-z0-9_-]{1,64}$/;

const TIMEOUT_MS = 8000;
// A chat call may ask a model twice and wait for a busy database.
const CHAT_TIMEOUT_MS = 25000;
const STORAGE_KEY = "kuber.userId";

// The server's clock minus this device's, from the last answer's Date header.
let clockOffset = 0;

export const serverNow = () => Date.now() + clockOffset;

export class ApiError extends Error {
  constructor(code, message, { status = 0, traceId = null } = {}) {
    super(message);
    this.code = code;
    this.status = status;
    this.traceId = traceId;
  }

  // True when sending the same request again is safe and may work.
  get retryable() {
    return this.status === 0 || this.status >= 500 || this.code === "BAD_RESPONSE";
  }
}

async function request(path, { method = "GET", body, headers = {}, timeout = TIMEOUT_MS } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  let response;
  let data = null;
  try {
    response = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json", ...headers } : headers,
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
    const sent = Date.parse(response.headers.get("date") || "");
    if (!Number.isNaN(sent)) clockOffset = sent - Date.now();
    data = await response.json();
  } catch (error) {
    if (controller.signal.aborted) {
      throw new ApiError("TIMEOUT", "The server took too long to answer.");
    }
    if (!response) {
      throw new ApiError("NETWORK", "Could not reach the server. Check your connection.");
    }
    throw new ApiError("BAD_RESPONSE", "The server sent an unreadable answer.", {
      status: response.status,
    });
  } finally {
    clearTimeout(timer);
  }
  if (!response.ok) {
    const error = (data && data.error) || {};
    throw new ApiError(error.code || "BAD_RESPONSE", error.message || "The request failed.", {
      status: response.status,
      traceId: error.trace_id || null,
    });
  }
  return data;
}

export const getPrice = () => request("/price");
export const getHealth = () => request("/health");

// The server applies its own user ID rule to this read; it changes nothing.
export const checkUser = (userId) => request(`/users/${encodeURIComponent(userId)}/ledger`);

export function sendChat({ userId, message, messageId, confirmRef }) {
  const body = { user_id: userId, message, message_id: messageId };
  if (confirmRef) body.confirm_ref = confirmRef;
  return request("/chat", { method: "POST", body, timeout: CHAT_TIMEOUT_MS });
}

const forUser = (userId) => `/users/${encodeURIComponent(userId)}`;
export const getLedger = (userId) => request(`${forUser(userId)}/ledger`);
export const getSips = (userId) => request(`${forUser(userId)}/sips`);

// value is { amount_inr } or { grams }, as the strings the customer typed.
export function createQuote(userId, value) {
  return request("/quotes", { method: "POST", body: { user_id: userId, ...value } });
}

export function confirmQuote(userId, quoteId, key) {
  return request(`/quotes/${encodeURIComponent(quoteId)}/confirm`, {
    method: "POST", body: { user_id: userId }, headers: { "Idempotency-Key": key },
  });
}

export function createSip(userId, plan, key) {
  return request("/sips", {
    method: "POST", body: { user_id: userId, ...plan }, headers: { "Idempotency-Key": key },
  });
}

// action is pause, resume or cancel.
export function changeSip(userId, sipId, action) {
  return request(`/sips/${encodeURIComponent(sipId)}/${action}`, {
    method: "POST", body: { user_id: userId },
  });
}

// Runs every user's due SIPs, so it may take longer than one purchase.
export function runDue(asOf) {
  return request(`/sips/run-due?as_of=${encodeURIComponent(asOf)}`, {
    method: "POST", timeout: CHAT_TIMEOUT_MS,
  });
}

// randomUUID needs HTTPS or localhost; getRandomValues works everywhere.
export function newMessageId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return `web-${Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("")}`;
}

// The remembered ID. Storage can be blocked, so every access is guarded.
export function savedUser() {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    return value && USER_ID_PATTERN.test(value) ? value : null;
  } catch {
    return null;
  }
}

export function saveUser(userId) {
  try {
    localStorage.setItem(STORAGE_KEY, userId);
    return true;
  } catch {
    return false;
  }
}

export function forgetUser() {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Nothing was stored.
  }
}

export function getChat(userId, before) {
  return request(forUser(userId) + "/chat" + (before ? "?before=" + encodeURIComponent(before) : ""));
}
