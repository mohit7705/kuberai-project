import { forgetUser, getHealth, getLedger, getPrice, getSips, savedUser } from "./api.js";
import { startBuy } from "./buy.js";
import { startChat } from "./chat.js";
import { startHistory } from "./history.js";
import { startSip } from "./sip.js";

const PRICE_REFRESH_MS = 60000;
const userId = savedUser();
let buy;
let sipList;
let historyPanel;
let latest = 0;

// Reload everything that a purchase or a SIP change can alter.
async function refresh() {
  latest += 1;
  const run = latest;
  const [ledger, sips] = await Promise.allSettled([getLedger(userId), getSips(userId)]);
  if (run !== latest) return; // A newer reload is on its way.
  if (sips.status === "fulfilled") sipList.loaded(sips.value);
  else sipList.failed(sips.reason);
  historyPanel.show(ledger, sips);
}

async function showPrice() {
  const text = document.getElementById("price");
  const retry = document.getElementById("price-retry");
  try {
    const price = await getPrice();
    const value = `Gold ₹${price.rate_inr_per_gram} per gram, plus ${price.gst_percent}% GST`
      + (price.price_type === "demo" ? " (fixed demo rate)" : "")
      + (price.cached ? " (last known price)" : "")
      + (price.price_type === "indicative" ? " (indicative market rate)" : "");
    // Rewrite only on change, so screen readers are not told every minute.
    if (text.textContent !== value) text.textContent = value;
    retry.hidden = true;
    buy.setPriceAvailable(true);
  } catch {
    text.textContent = "The gold price is unavailable. Nothing can be quoted right now.";
    retry.hidden = false;
    buy.setPriceAvailable(false);
  }
}

async function showModel() {
  const status = document.getElementById("model-status");
  try {
    const health = await getHealth();
    status.textContent = health.llm_model_configured
      ? `Model: ${health.llm_provider}`
      : "No model: built-in rules";
  } catch {
    status.textContent = "Server status unknown";
  }
}

function start() {
  document.getElementById("user-name").textContent = userId;
  document.getElementById("switch-user").addEventListener("click", () => {
    forgetUser();
    location.assign("/");
  });
  document.getElementById("price-retry").addEventListener("click", showPrice);
  // Back button or another tab may have changed the user: never show a stale one.
  window.addEventListener("pageshow", (event) => {
    if (event.persisted && savedUser() !== userId) location.reload();
  });
  historyPanel = startHistory();
  sipList = startSip({ userId, onChange: refresh });
  let chat = null;
  buy = startBuy({
    userId,
    onQuote: (quoteId) => chat.quoteReplaced(quoteId),
    onConfirmed: (quoteId) => chat.quoteConfirmed(quoteId),
    onChange: () => {
      refresh();
      showPrice();
    },
  });
  chat = startChat({
    userId,
    onReply: (response, cardRef) => {
      const data = response.data || {};
      if (data.error_code === "PRICE_UNAVAILABLE") showPrice();
      if (response.action === "quote_created") buy.chatQuoted(data.quote_id);
      if (["purchase_confirmed", "purchase_replayed"].includes(response.action)) {
        buy.chatConfirmed(data);
      }
      if (response.action === "cancelled_pending" && cardRef) buy.chatCancelled(cardRef);
      refresh();
    },
    onProblem: refresh, // The message may have been acted on before the failure.
  });
  // Another tab may have changed something while this one was hidden.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refresh();
  });
  document.getElementById("history-retry").addEventListener("click", refresh);
  refresh();
  showPrice();
  showModel();
  setInterval(showPrice, PRICE_REFRESH_MS);
  setInterval(() => {
    if (document.visibilityState === "visible") refresh();
  }, 15000);
}

if (userId) start();
else location.replace("/");
