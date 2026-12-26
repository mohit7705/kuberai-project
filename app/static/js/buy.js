// The Buy panel. Every figure shown comes from the server's quote or receipt.
import { confirmQuote, createQuote, newMessageId, serverNow } from "./api.js";
import { button, element, errorText, istTime, setStatus, slip } from "./ui.js";

function moneyRows(data) {
  return [
    ["Gold value", `₹${data.taxable_inr}`],
    ["GST", `₹${data.gst_inr}`],
    ["Total", `₹${data.amount_inr}`, "total"],
    ["Gold", `${data.grams} g`],
    ...(data.price_source?.endsWith(":cached") ? [["Source", "Recent cached rate"]] : []),
    ...(data.price_type === "indicative" ? [["Rate type", "Indicative market rate"]] : []),
    ...(data.price_type === "demo" ? [["Rate type", "Fixed demo rate"]] : []),
    ["Rate", `₹${data.rate_inr_per_gram} / g`],
  ];
}

export function startBuy({ userId, onQuote, onConfirmed, onChange }) {
  const form = document.getElementById("buy-form");
  const fields = document.getElementById("buy-fields");
  const input = document.getElementById("buy-value");
  const label = document.getElementById("buy-value-label");
  const status = document.getElementById("buy-status");
  const result = document.getElementById("buy-result");

  // The quote on screen. key is the one Idempotency-Key for confirming it.
  let current = null;
  let asked = null; // What was last asked for, to offer a new quote.
  let busy = false;
  let unknown = false; // A confirm was sent and its outcome is not known.
  let priceDown = false;
  let timer = 0;

  const unit = () => form.elements["buy-unit"].value;

  function stopTimer() {
    clearInterval(timer);
    timer = 0;
  }

  function clear() {
    stopTimer();
    current = null;
    result.replaceChildren();
  }

  // Drop the quote, say why, and offer a fresh one for the same request.
  function close(reason) {
    clear();
    setStatus(status, "error", reason);
    if (asked) result.append(button("Get a new quote", () => quote(asked), "primary"));
  }

  function showConfirm() {
    if (!current || !current.confirm) return;
    const hidden = priceDown && !unknown;
    current.confirm.hidden = hidden;
    current.blocked.hidden = !hidden;
  }

  function tick() {
    if (!current || busy || unknown) return;
    const left = Math.ceil((Date.parse(current.quote.expires_at) - serverNow()) / 1000);
    if (left <= 0) {
      close("This quote has expired. Nothing was charged.");
      return;
    }
    const seconds = String(left % 60).padStart(2, "0");
    current.countdown.textContent = `Expires in ${Math.floor(left / 60)}:${seconds} `
      + `(at ${istTime(current.quote.expires_at)} IST)`;
  }

  function showQuote(data) {
    clear();
    const box = slip("Your quote", moneyRows(data));
    const countdown = element("p", "countdown");
    const confirm = button("Confirm purchase", confirmCurrent, "primary");
    const blocked = element("p", "error-text",
      "The gold price is unavailable, so Confirm is hidden until it is back.");
    box.append(countdown, confirm, blocked,
      element("p", "muted", "Nothing is charged yet. Payment is simulated."));
    result.append(box);
    current = { quote: data, key: newMessageId(), confirm, blocked, countdown };
    showConfirm();
    // An open quote is returned even while the price source is down.
    setStatus(status, "success", priceDown
      ? "This is your open quote. Confirm is hidden while the price is unavailable."
      : "Quote ready. Check the figures, then confirm.");
    tick();
    if (current) timer = setInterval(tick, 1000);
  }

  function showReceipt(data, message) {
    clear();
    const box = slip("Purchase recorded", moneyRows(data));
    box.append(element("p", "muted", `Transaction ${data.txn_id}. Payment is simulated.`));
    result.append(box);
    setStatus(status, "success", message);
  }

  async function quote(value) {
    if (busy || unknown) return;
    busy = true;
    fields.disabled = true;
    asked = value;
    clear();
    setStatus(status, "loading", "Getting a quote…");
    try {
      const data = await createQuote(userId, value);
      showQuote(data);
      onQuote(data.quote_id);
    } catch (error) {
      setStatus(status, "error", errorText(error));
      result.append(button("Try again", () => quote(value)));
    } finally {
      busy = false;
      fields.disabled = false;
      onChange();
    }
  }

  async function confirmCurrent() {
    if (busy || !current) return;
    const { quote: shown, key, confirm } = current;
    busy = true;
    fields.disabled = true;
    confirm.disabled = true;
    setStatus(status, "loading", "Recording your purchase…");
    try {
      const receipt = await confirmQuote(userId, shown.quote_id, key);
      unknown = false;
      showReceipt(receipt, receipt.replay
        ? "This purchase was already recorded. Nothing extra was charged."
        : "Purchase recorded.");
      onConfirmed(shown.quote_id);
    } catch (error) {
      if (error.retryable) {
        // Keep the quote and its key: sending them again cannot buy twice.
        unknown = true;
        confirm.disabled = false;
        confirm.textContent = "Retry confirm";
        setStatus(status, "error", `${errorText(error)} We do not know yet whether it was `
          + "recorded. Retry to find out: it cannot charge twice.");
      } else {
        unknown = false;
        if (error.code === "QUOTE_EXPIRED") {
          close("This quote has expired. Nothing was charged.");
        } else if (error.code === "INVALID_STATE") {
          close(`${error.message}. A newer quote replaced it, or it was cancelled in chat `
            + "or another tab. Nothing was charged for it.");
        } else {
          close(errorText(error));
        }
      }
    } finally {
      busy = false;
      fields.disabled = unknown; // No new purchase until this one is settled.
      showConfirm();
      onChange();
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = input.value.trim();
    if (!value) {
      clear();
      setStatus(status, "error", unit() === "grams" ? "Enter the grams." : "Enter the amount.");
      input.focus();
      return;
    }
    quote(unit() === "grams" ? { grams: value } : { amount_inr: value });
  });

  // A quote for the old figure must not stay beside a new one.
  form.addEventListener("input", () => {
    label.textContent = unit() === "grams" ? "Grams of gold" : "Amount in rupees, with GST";
    if (busy || unknown) return;
    asked = null;
    if (current || result.querySelector("button")) {
      clear();
      setStatus(status, "", "You changed the request. Get a new quote.");
    }
  });

  return {
    chatQuoted(quoteId) {
      if (current && !busy && !unknown && current.quote.quote_id !== quoteId) {
        close("A newer quote from the chat replaced this one.");
      }
    },
    chatConfirmed(receipt) {
      if (current && !busy && current.quote.quote_id === receipt.quote_id) {
        unknown = false;
        fields.disabled = false;
        showReceipt(receipt, "This quote was confirmed in the chat.");
      }
    },
    chatCancelled(quoteId) {
      if (current && !busy && !unknown && current.quote.quote_id === quoteId) {
        close("This quote was cancelled in the chat.");
      }
    },
    setPriceAvailable(available) {
      priceDown = !available;
      showConfirm();
    },
  };
}
