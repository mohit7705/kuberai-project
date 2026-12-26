// The chat panel. It shows what the server says and never works out money.
import { enableVoice } from "./voice.js";
import { newMessageId, sendChat, getChat, serverNow } from "./api.js";
import { dayText, element, istTime, slip } from "./ui.js";

const CARD_ACTIONS = ["quote_created", "sip_proposed", "cancel_proposed"];

// Does this reply leave the server's waiting quote or proposal in place?
function keepsCard(response) {
  if (response.intent === "INJECTION") return true;
  return response.action === "none" && ["UNKNOWN", "GREETING"].includes(response.intent);
}

export function startChat({ userId, onReply, onProblem }) {
  const list = document.getElementById("messages");
  const empty = document.getElementById("empty");
  const typing = document.getElementById("typing");
  const form = document.getElementById("composer");
  const input = document.getElementById("message");
  const send = document.getElementById("send");
  const prompts = document.querySelectorAll("[data-prompt]");

  let busy = false;
  let card = null; // The one card that can still be answered.

  function add(node) {
    empty.hidden = true;
    list.append(node);
    list.scrollTop = list.scrollHeight;
  }

  function setBusy(value) {
    busy = value;
    send.disabled = value;
    prompts.forEach((button) => { button.disabled = value; });
    list.querySelectorAll("button").forEach((button) => {
      button.disabled = value || button.dataset.closed === "true";
    });
    typing.textContent = value ? "Kuber is typing…" : "";
  }

  function closeCard(reason) {
    if (!card) return;
    card.buttons.forEach((button) => {
      button.dataset.closed = "true";
      button.disabled = true;
    });
    card.status.textContent = reason;
    card = null;
  }

  // A failed message may only be retried before anything newer is sent.
  function closeRetries() {
    list.querySelectorAll("button[data-retry]").forEach((button) => {
      button.dataset.closed = "true";
      button.disabled = true;
      button.textContent = "Not sent";
    });
  }

  function makeCard(response) {
    const data = response.data;
    const isQuote = response.action === "quote_created";
    const cancel = response.action === "cancel_proposed";
    const box = cancel ? element("div", "slip") : isQuote
      ? slip("Your quote", [
          ["Gold value", `₹${data.taxable_inr}`],
          [`GST (${data.gst_percent}%)`, `₹${data.gst_inr}`],
          ["Total", `₹${data.amount_inr}`, "total"],
          ["Gold", `${data.grams} g`],
          ["Rate", `₹${data.rate_inr_per_gram} / g`],
          ["Valid until", `${istTime(data.expires_at)} IST`],
        ])
      : slip("Your SIP", [
          ["Each instalment", `₹${data.amount}`, "total"],
          ["How often", data.frequency],
          ["First instalment", dayText(data.first_due_date)],
          ...(data.day_of_month ? [["Day of month", String(data.day_of_month)]] : []),
        ]);
    const ref = isQuote ? data.quote_id : data.proposal_id;
    const actions = element("div", "actions");
    const yes = element("button", "primary", cancel ? "Yes, cancel SIP" : "Confirm");
    const no = element("button", "", cancel ? "Keep SIP" : "Cancel");
    const status = element("p", "muted", "Nothing is charged yet. Payment is simulated.");
    for (const [button, text] of [[yes, "yes"], [no, "no"]]) {
      button.type = "button";
      button.addEventListener("click", () => {
        if (busy || !card || card.ref !== ref) return;
        submit(text, button.textContent);
        input.focus();
      });
      actions.append(button);
    }
    if (cancel) status.textContent = "No changes yet.";
    box.append(actions, status);
    card = { ref, isQuote, buttons: [yes, no], status };
    if (data.expires_at) {
      const original = card;
      setTimeout(() => {
        if (original === card) closeCard("Expired. Ask for a new review.");
      }, Math.max(0, Date.parse(data.expires_at) - serverNow()));
    }
    return box;
  }

  function showReply(response) {
    const answered = card;
    if (answered && !keepsCard(response)) {
      const done = {
        purchase_confirmed: "Confirmed.",
        purchase_replayed: "Already confirmed. Nothing new was charged.",
        sip_created: "SIP created.",
        sip_cancelled: "SIP cancelled.",
        cancelled_pending: "Cancelled. Nothing was charged.",
      };
      closeCard(done[response.action] || "This card is closed.");
    }
    const bubble = element("div", "message bot");
    bubble.append(element("span", "sr-only", "Kuber: "), element("p", "", response.reply));
    if (CARD_ACTIONS.includes(response.action)) bubble.append(makeCard(response));
    add(bubble);
    onReply(response, answered ? answered.ref : null);
  }

  function showProblem(error, request) {
    const bubble = element("div", "message problem");
    bubble.append(element("p", "", `${error.message} (${error.code})`));
    if (error.traceId) bubble.append(element("p", "muted", `Trace ID: ${error.traceId}`));
    if (error.retryable) {
      const retry = element("button", "", "Retry");
      retry.type = "button";
      retry.dataset.retry = "true";
      retry.addEventListener("click", () => {
        if (busy) return;
        bubble.remove();
        deliver(request); // Same message_id, so the server acts at most once.
        input.focus();
      });
      bubble.append(retry);
    }
    add(bubble);
  }

  async function deliver(request) {
    setBusy(true);
    try {
      showReply(await sendChat(request));
    } catch (error) {
      showProblem(error, request);
      onProblem();
    } finally {
      setBusy(false);
      list.scrollTop = list.scrollHeight;
    }
  }

  function submit(text, label = text) {
    if (busy || !text.trim()) return false;
    cancelVoice();
    closeRetries();
    const bubble = element("div", "message user");
    bubble.append(element("span", "sr-only", "You: "), element("p", "", label));
    add(bubble);
    deliver({
      userId,
      message: text,
      messageId: newMessageId(),
      confirmRef: card ? card.ref : null,
    });
    return true;
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (submit(input.value)) input.value = "";
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  prompts.forEach((button) => {
    button.addEventListener("click", () => {
      if (submit(button.dataset.prompt)) input.focus();
    });
  });

  let before = null;
  const older = document.getElementById("older");
  async function restore() {
    if (busy) return;
    const initial = before === null;
    older.disabled = true;
    if (initial) setBusy(true);
    try {
      const page = await getChat(userId, before);
      const group = document.createDocumentFragment();
      // Only the newest matching proposal can be answered after reload.
      let active = null;
      if (initial && page.pending_ref) {
        active = page.turns.slice().reverse().find(({response: r}) =>
          CARD_ACTIONS.includes(r.action) &&
          (r.data.quote_id || r.data.proposal_id) === page.pending_ref);
      }
      for (const turn of page.turns) {
        const reply = turn.response;
        const bot = element("div", "message bot");
        bot.append(element("p", "", reply.reply));
        if (turn === active) bot.append(makeCard(reply));
        group.append(element("div", "message user", turn.message), bot);
      }
      if (page.turns.length) empty.hidden = true;
      const height = list.scrollHeight;
      list.prepend(group);
      list.scrollTop = initial ? list.scrollHeight : list.scrollHeight - height;
      before = page.before;
      older.hidden = !before;
    } catch {
      if (initial) add(element("p", "muted", "History unavailable. Reload to try again."));
      else older.textContent = "Retry earlier messages";
    } finally {
      older.disabled = false;
      if (initial) setBusy(false);
    }
  }
  older.addEventListener("click", restore);
  const cancelVoice = enableVoice(input, () => busy);
  restore();

  // The Buy panel shares the one open quote, so it can settle or replace a card.
  return {
    quoteReplaced(quoteId) {
      if (card && card.isQuote && card.ref !== quoteId) {
        closeCard("Replaced by a newer quote in the Buy panel.");
      }
    },
    quoteConfirmed(quoteId) {
      if (card && card.ref === quoteId) closeCard("Confirmed in the Buy panel.");
    },
  };
}
