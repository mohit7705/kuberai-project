// The SIP panel and the demo run. The server decides every date and status.
import { changeSip, createSip, newMessageId, runDue, serverNow } from "./api.js";
import { button, dayText, element, errorText, isoDay, setStatus, slip } from "./ui.js";

const FREQUENCY = { daily: "Daily", weekly: "Weekly", monthly: "Monthly" };
const STATUS = { ACTIVE: "Active", PAUSED: "Paused", CANCELLED: "Cancelled" };
const DONE = { pause: "SIP paused.", resume: "SIP resumed.", cancel: "SIP cancelled." };

const planText = (sip) => `₹${sip.amount_inr} ${FREQUENCY[sip.frequency].toLowerCase()}`;

function createForm({ userId, onChange }) {
  const form = document.getElementById("sip-form");
  const fields = document.getElementById("sip-fields");
  const amount = document.getElementById("sip-amount");
  const frequency = document.getElementById("sip-frequency");
  const start = document.getElementById("sip-start");
  const day = document.getElementById("sip-day");
  const dayRow = document.getElementById("sip-day-row");
  const status = document.getElementById("sip-status");
  const review = document.getElementById("sip-review");

  let pending = null; // The plan under review and its one Idempotency-Key.
  let busy = false;
  let unknown = false;

  function closeReview() {
    pending = null;
    review.replaceChildren();
  }

  function showReview() {
    const { plan } = pending;
    const rows = [
      ["Each instalment", `₹${plan.amount_inr}`, "total"],
      ["How often", FREQUENCY[plan.frequency]],
      ["Starts from", plan.start_date ? dayText(plan.start_date) : "Today"],
    ];
    if (plan.day_of_month) rows.push(["Day of month", String(plan.day_of_month)]);
    const box = slip("Check your SIP", rows);
    if (plan.day_of_month > 28) {
      box.append(element("p", "muted", "In a shorter month it runs on the last day."));
    }
    const confirm = button("Confirm SIP", send, "primary");
    const back = button("Back", () => {
      closeReview();
      setStatus(status, "", "Nothing was created.");
      amount.focus();
    });
    const actions = element("div", "actions");
    actions.append(confirm, back);
    box.append(actions, element("p", "muted",
      "Creating a SIP charges nothing. Payment is simulated."));
    review.replaceChildren(box);
    pending.confirm = confirm;
    pending.back = back;
    confirm.focus();
  }

  async function send() {
    if (busy || !pending) return;
    const { plan, key, confirm, back } = pending;
    busy = true;
    fields.disabled = true;
    confirm.disabled = true;
    back.disabled = true;
    setStatus(status, "loading", "Creating your SIP…");
    try {
      const sip = await createSip(userId, plan, key);
      unknown = false;
      closeReview();
      form.reset();
      sync();
      setStatus(status, "success", sip.created
        ? `SIP created. Next instalment on ${dayText(sip.next_due_date)}.`
        : `You already have this SIP (${STATUS[sip.status].toLowerCase()}). `
          + "No second one was created.");
    } catch (error) {
      confirm.disabled = false;
      if (error.retryable) {
        // Same plan and same key, so a retry creates at most one SIP.
        unknown = true;
        confirm.textContent = "Retry";
        setStatus(status, "error", `${errorText(error)} Retry: it cannot create a second SIP.`);
      } else {
        unknown = false;
        closeReview();
        setStatus(status, "error", errorText(error));
      }
    } finally {
      busy = false;
      fields.disabled = unknown;
      onChange();
    }
  }

  function sync() {
    dayRow.hidden = frequency.value !== "monthly";
    start.min = isoDay(serverNow());
  }

  form.addEventListener("input", () => {
    sync();
    if (busy || unknown) return;
    if (pending) {
      closeReview();
      setStatus(status, "", "You changed the SIP. Review it again.");
    }
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (busy || unknown) return;
    closeReview();
    const plan = { amount_inr: amount.value.trim(), frequency: frequency.value };
    if (!plan.amount_inr) {
      setStatus(status, "error", "Enter the amount for each instalment.");
      amount.focus();
      return;
    }
    if (start.validity.badInput) {
      setStatus(status, "error", "Enter a complete start date, or leave it empty.");
      start.focus();
      return;
    }
    if (start.value) plan.start_date = start.value;
    if (plan.frequency === "monthly" && (day.value || day.validity.badInput)) {
      const chosen = day.valueAsNumber;
      if (!Number.isInteger(chosen) || chosen < 1 || chosen > 31) {
        setStatus(status, "error", "Day of month must be a whole number from 1 to 31.");
        day.focus();
        return;
      }
      plan.day_of_month = chosen;
    }
    pending = { plan, key: newMessageId() };
    setStatus(status, "", "Review it, then confirm.");
    showReview();
  });

  sync();
}

function sipList({ userId, onChange }) {
  const list = document.getElementById("sip-list");
  const state = document.getElementById("sip-list-state");
  const note = document.getElementById("sip-list-note");

  let sips = [];
  let shown = "[]"; // What is on screen, so a reload does not move keyboard focus.
  let asking = null; // The SIP whose cancel step is open.
  let busy = false;

  async function change(sip, action) {
    if (busy) return;
    busy = true;
    asking = null;
    render();
    setStatus(note, "loading", "Saving…");
    try {
      await changeSip(userId, sip.sip_id, action);
      setStatus(note, "success", `${DONE[action]} (${planText(sip)})`);
    } catch (error) {
      setStatus(note, "error", errorText(error)
        + (error.retryable ? " It is safe to try again." : ""));
    } finally {
      await onChange();
      busy = false;
      render();
      note.focus();
    }
  }

  function controls(sip) {
    const actions = element("div", "actions");
    if (asking === sip.sip_id) {
      const keep = button("Keep it", () => {
        asking = null;
        render();
      });
      actions.append(
        element("p", "", "Cancel this SIP for good? It cannot be resumed."),
        button("Yes, cancel SIP", () => change(sip, "cancel"), "danger"),
        keep,
      );
      return { actions, focus: keep };
    }
    const toggle = sip.status === "PAUSED"
      ? button("Resume", () => change(sip, "resume"))
      : button("Pause", () => change(sip, "pause"));
    const cancel = button("Cancel SIP", () => {
      asking = sip.sip_id;
      render().focus();
    });
    actions.append(toggle, cancel);
    return { actions, focus: null };
  }

  // Returns the button to focus when a cancel step is open.
  function render() {
    let focus = null;
    list.replaceChildren(...sips.map((sip) => {
      const item = element("li");
      const next = {
        ACTIVE: `Next due ${dayText(sip.next_due_date)}`,
        PAUSED: "No instalments while paused. Resume to set the next date.",
        CANCELLED: "No further instalments.",
      }[sip.status];
      item.append(
        element("strong", "", planText(sip)),
        element("span", `badge ${sip.status.toLowerCase()}`, STATUS[sip.status]),
        element("p", "muted", next),
      );
      if (sip.status !== "CANCELLED") {
        const made = controls(sip);
        made.actions.querySelectorAll("button").forEach((node) => { node.disabled = busy; });
        focus = made.focus || focus;
        item.append(made.actions);
      }
      return item;
    }));
    return focus;
  }

  return {
    loaded(data) {
      sips = data.sips;
      setStatus(state, "", sips.length ? "" : "No SIPs yet. Create one above.");
      const next = JSON.stringify(sips);
      if (next !== shown) {
        shown = next;
        render();
      }
    },
    failed(error) {
      setStatus(state, "error", `Could not load your SIPs. ${errorText(error)}`
        + (sips.length ? " The list below may be out of date." : ""));
      state.append(" ", button("Try again", onChange));
    },
  };
}

function resultText(item, userId) {
  const who = item.user_id === userId ? "You" : "Another user";
  const parts = [`${who}, SIP …${item.sip_id.slice(-6)}`];
  if (item.status === "SUCCESS") {
    parts.push(`charged ₹${item.amount_inr} for ${item.grams} g, due ${dayText(item.due_date)}`);
  } else if (item.status === "PENDING_PRICE") {
    parts.push("price unavailable, nothing charged; run this date again");
  } else if (item.status === "ALREADY_DONE") {
    parts.push(`${dayText(item.due_date)} was already handled, nothing charged`);
  } else if (item.status === "NOT_DUE") {
    parts.push("not due on this date");
  } else {
    parts.push(`failed (${item.error_code}), run again to retry`);
  }
  for (const skipped of item.skipped || []) {
    const why = skipped.status === "SKIPPED_PRICE" ? "no price" : "missed";
    parts.push(`skipped ${dayText(skipped.due_date)} (${why})`);
  }
  if (item.next_due_date) parts.push(`next due ${dayText(item.next_due_date)}`);
  return `${parts.join("; ")}.`;
}

function demoTools({ userId, onChange }) {
  const form = document.getElementById("demo-form");
  const date = document.getElementById("demo-date");
  const run = document.getElementById("demo-run");
  const status = document.getElementById("demo-status");
  const results = document.getElementById("demo-results");

  date.value = isoDay(serverNow());

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (run.disabled) return;
    if (!date.value) {
      setStatus(status, "error", "Choose a date.");
      date.focus();
      return;
    }
    run.disabled = true;
    results.replaceChildren();
    setStatus(status, "loading", "Running due SIPs for all users…");
    try {
      const data = await runDue(date.value);
      results.replaceChildren(
        ...data.results.map((item) => element("li", "", resultText(item, userId))),
      );
      const count = data.results.length;
      setStatus(status, "success", count
        ? `Ran ${dayText(data.as_of)} for all users. Active SIPs checked: ${count}.`
        : `Ran ${dayText(data.as_of)}. There are no active SIPs for any user.`);
    } catch (error) {
      setStatus(status, "error", errorText(error)
        + (error.retryable ? " Running the same date again cannot charge twice." : ""));
    } finally {
      run.disabled = false;
      onChange();
    }
  });
}

export function startSip(options) {
  createForm(options);
  demoTools(options);
  return sipList(options);
}
