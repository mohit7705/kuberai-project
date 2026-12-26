// Dictation produces an editable draft. Only the user can submit it.
export function enableVoice(input, isBusy) {
  const button = document.getElementById("dictate");
  const state = document.getElementById("voice-state");
  const language = document.getElementById("voice-language");
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Speech) {
    button.disabled = true;
    button.title = "Speech recognition is unavailable in this browser";
    button.textContent = "Voice unavailable";
    return () => {};
  }

  const review = "Check the words and amount, then press Send.";
  let session = null;

  function finish(message = "") {
    if (!session) return;
    const old = session;
    session = null;
    clearTimeout(old.timer);
    clearTimeout(old.restart);
    button.textContent = "Speak";
    button.setAttribute("aria-pressed", "false");
    state.textContent = message;
    old.recognizer?.abort?.();
  }

  function listen(run) {
    if (session !== run || isBusy()) return;
    const recognizer = new Speech();
    run.recognizer = recognizer;
    const prefix = input.value.trim();
    let received = false;
    const live = () => session === run && run.recognizer === recognizer;
    recognizer.lang = language.value;
    recognizer.continuous = true;
    recognizer.interimResults = true;
    recognizer.onresult = (event) => {
      if (!live() || isBusy()) return;
      const words = Array.from(
        event.results,
        (result) => result[0]?.transcript.trim(),
      )
        .filter(Boolean)
        .join(" ");
      if (words && words === run.lastSegment && !received) return;
      const draft = [prefix, words]
        .filter(Boolean)
        .join(" ")
        .replace(/\s+([?.,!।])/g, "$1");
      if (draft.length > input.maxLength) {
        finish("Too long. Check the draft and try a shorter message.");
        return;
      }
      input.value = draft;
      received = Boolean(words);
      run.segment = words;
      if (run.stopping) return;
      state.textContent = "Listening… Press Stop when finished.";
      clearTimeout(run.timer);
      run.timer = setTimeout(stop, 3500);
    };
    recognizer.onerror = (event) => {
      if (!live()) return;
      const denied = ["not-allowed", "service-not-allowed"].includes(event.error);
      finish(
        denied
          ? "Check your microphone permission or type instead."
          : "Could not hear you. Try again or type.",
      );
    };
    recognizer.onend = () => {
      if (!live()) return;
      run.recognizer = null;
      if (!run.stopping && received && !isBusy() && !document.hidden) {
        run.lastSegment = run.segment;
        run.restart = setTimeout(() => listen(run), 150);
      } else {
        finish(input.value.trim() ? review : "");
      }
    };
    try {
      recognizer.start();
    } catch {
      finish("Check your microphone permission or type instead.");
    }
  }

  function stop() {
    if (!session || session.stopping) return;
    if (!session.recognizer) return finish(review);
    session.stopping = true;
    clearTimeout(session.timer);
    session.timer = setTimeout(() => finish(review), 1200);
    session.recognizer?.stop();
  }

  button.addEventListener("click", () => {
    if (session) return stop();
    if (isBusy()) return;
    button.textContent = "Stop";
    button.setAttribute("aria-pressed", "true");
    state.textContent = "Listening…";
    session = { stopping: false, timer: null, recognizer: null };
    listen(session);
  });
  const cancel = () => finish();
  input.addEventListener("input", cancel);
  language.addEventListener("change", cancel);
  window.addEventListener("pagehide", cancel);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) cancel();
  });
  return cancel;
}
