import { USER_ID_PATTERN, checkUser, getPrice, savedUser, saveUser } from "./api.js";

const form = document.getElementById("start-form");
const input = document.getElementById("user-id");
const button = document.getElementById("start");
const problem = document.getElementById("user-id-error");
const rate = document.getElementById("rate");
const note = document.getElementById("rate-note");
const retry = document.getElementById("rate-retry");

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

async function loadRate() {
  retry.hidden = true;
  try {
    const price = await getPrice();
    rate.textContent = `24K ₹${price.rate_24k_inr_per_gram || price.rate_inr_per_gram} / g`;
    note.textContent = (price.rate_22k_inr_per_gram
      ? `22K ₹${price.rate_22k_inr_per_gram} / g. ` : "")
      + `Indicative spot-derived reference; excludes GST, dealer premium and making charges.`
      + (price.provider_delay_minutes ? ` Delayed ${price.provider_delay_minutes} minutes on the free plan.` : "")
      + (price.cached ? " Last known provider price." : "");
  } catch (error) {
    rate.textContent = "Price unavailable";
    note.textContent = "Nothing can be quoted until the price is back.";
    retry.hidden = false;
  }
}

retry.addEventListener("click", loadRate);
// A page restored by the Back button must not keep a disabled button.
window.addEventListener("pageshow", () => { button.disabled = false; });
loadRate();
