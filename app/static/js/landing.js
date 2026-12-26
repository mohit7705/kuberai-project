import { USER_ID_PATTERN, checkUser, getPrice, savedUser, saveUser } from "./api.js";

const form = document.getElementById("start-form");
const input = document.getElementById("user-id");
const button = document.getElementById("start");
const problem = document.getElementById("user-id-error");
const heading = document.getElementById("rate-heading");
const rate = document.getElementById("rate");
const note = document.getElementById("rate-note");
const retry = document.getElementById("rate-retry");
const source = document.getElementById("rate-source");

input.value = savedUser() || "";

function showProblem(text) {
  problem.textContent = text;
  input.setAttribute("aria-invalid", text ? "true" : "false");
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const userId = input.value.trim();
  if (!USER_ID_PATTERN.test(userId)) {
    showProblem("Use 1 to 64 letters, numbers, _ or -.");
    input.focus();
    return;
  }
  showProblem("");
  button.disabled = true;
  try {
    await checkUser(userId);
    if (saveUser(userId)) {
      location.assign("/dashboard");
      return;
    }
    showProblem("Your browser is blocking storage. Allow it for this site, then try again.");
  } catch (error) {
    showProblem(error.message);
  }
  button.disabled = false;
});

let loading = false;
async function loadRate() {
  if (loading) return;
  loading = true;
  retry.hidden = true;
  try {
    const price = await getPrice();
    const demo = price.price_type === "demo";
    heading.textContent = demo ? "24K gold · Demo rate" : "24K gold · Indicative rate";
    rate.textContent = `₹${price.rate_24k_inr_per_gram || price.rate_inr_per_gram} / g`;
    source.hidden = !price.source.startsWith("goldprice.dev");
    note.textContent = (demo
      ? "Fixed demo rate for this simulation. Excludes GST."
      : (price.rate_22k_inr_per_gram ? `22K ₹${price.rate_22k_inr_per_gram} / g. ` : "")
        + "Excludes GST, dealer premium and making charges."
        + (price.provider_delay_minutes ? ` Delayed ${price.provider_delay_minutes} minutes.` : ""))
      + (price.cached ? " Last known price." : "");
  } catch (error) {
    heading.textContent = "Gold rate";
    source.hidden = true;
    rate.textContent = "Price unavailable";
    note.textContent = "Nothing can be quoted until the price is back.";
    retry.hidden = false;
  } finally {
    loading = false;
  }
}

retry.addEventListener("click", loadRate);
setInterval(() => {
  if (!document.hidden) loadRate();
}, 60000);
// A page restored by the Back button must not keep a disabled button.
window.addEventListener("pageshow", () => { button.disabled = false; });
loadRate();
