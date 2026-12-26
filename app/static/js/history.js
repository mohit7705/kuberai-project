// Totals, transactions and SIP instalments, exactly as the API gives them.
import { dateTime, dayText, element, errorText, setStatus } from "./ui.js";

const TYPE = { QUOTE: "Purchase", SIP_INSTALMENT: "SIP instalment" };
const OUTCOME = {
  SUCCESS: "Charged",
  PENDING_PRICE: "Waiting for a price",
  SKIPPED_PRICE: "Skipped: no price",
  SKIPPED_MISSED: "Skipped: missed",
};

function row(cells) {
  const line = element("tr");
  for (const [name, value] of cells) {
    const cell = element("td", "", value);
    cell.dataset.label = name; // The column name on a narrow screen.
    line.append(cell);
  }
  return line;
}

export function startHistory() {
  const state = document.getElementById("history-state");
  const totals = document.getElementById("history-totals");
  const table = document.getElementById("transactions");
  const plansState = document.getElementById("instalments-state");
  const plans = document.getElementById("instalments");
  let loaded = false;
  const more = document.getElementById("older-orders");
  let visible = 25;
  let current;
  more.addEventListener("click", () => {
    visible += 25;
    if (current) showLedger(current);
  });

  function showLedger(book) {
    loaded = true;
    current = book;
    more.hidden = book.transactions.length <= visible;
    totals.hidden = false;
    document.getElementById("total-amount").textContent = `₹${book.total_amount_inr}`;
    document.getElementById("total-grams").textContent = `${book.total_grams} g`;
    table.hidden = !book.transactions.length;
    setStatus(state, "", book.transactions.length ? "" : "No purchases yet.");
    // Newest first.
    table.tBodies[0].replaceChildren(...book.transactions.slice(-visible).map((item) => row([
      ["Type", TYPE[item.source_type]],
      ["Time (IST)", dateTime(item.created_at)],
      ["Amount", `₹${item.amount_inr}`],
      ["GST", `₹${item.gst_inr}`],
      ["Rate per g", `₹${item.rate_inr_per_gram}`],
      ["Grams", item.grams],
    ])).reverse());
  }

  function showInstalments(data, book) {
    const bought = new Map((book ? book.transactions : []).map((item) => [item.txn_id, item]));
    const entries = data.sips
      .flatMap((sip) => sip.instalments.map((item) => ({ sip, item })))
      .sort((a, b) => b.item.due_date.localeCompare(a.item.due_date));
    plans.hidden = !entries.length;
    setStatus(plansState, "", entries.length ? "" : "No SIP instalments yet.");
    plans.tBodies[0].replaceChildren(...entries.map(({ sip, item }) => {
      const paid = bought.get(item.txn_id);
      return row([
        ["Due date", dayText(item.due_date)],
        ["SIP", `₹${sip.amount_inr} ${sip.frequency}`],
        ["Result", OUTCOME[item.status]],
        ["Amount", paid ? `₹${paid.amount_inr}` : "–"],
        ["Grams", paid ? paid.grams : "–"],
      ]);
    }));
  }

  return {
    // Each argument is a settled promise: { status, value | reason }.
    show(ledger, sips) {
      if (ledger.status === "fulfilled") {
        showLedger(ledger.value);
      } else {
        setStatus(state, "error", `Could not load your history. ${errorText(ledger.reason)}`
          + (loaded ? " The figures below may be out of date." : ""));
      }
      if (sips.status === "fulfilled") {
        showInstalments(sips.value, ledger.value);
      } else {
        setStatus(plansState, "error", `Could not load instalments. ${errorText(sips.reason)}`);
      }
    },
  };
}
