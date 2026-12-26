// Shows one panel at a time beside the chat. Layout only: no API calls.
const main = document.querySelector("main.dashboard");
const nav = document.querySelector(".section-nav");
const links = [...nav.querySelectorAll("a")];
const wide = window.matchMedia("(min-width: 60rem)");

main.prepend(nav);
document.body.classList.add("app");

function show(name) {
  // On a wide screen the chat is always visible, so its tab is not needed.
  const tab = wide.matches && name === "chat" ? "buy" : name;
  document.body.dataset.tab = tab;
  for (const link of links) {
    link.setAttribute("aria-current", String(link.hash === `#${tab}`));
  }
}

for (const link of links) {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    show(link.hash.slice(1));
  });
}

// A suggestion button in a side panel sends a chat message: go to the chat.
for (const button of document.querySelectorAll(".side [data-prompt], .history [data-prompt]")) {
  button.addEventListener("click", () => {
    if (!wide.matches) show("chat");
  });
}

wide.addEventListener("change", () => show(document.body.dataset.tab));
show("chat");