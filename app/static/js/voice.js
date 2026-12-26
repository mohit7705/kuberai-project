// Dictation produces an editable draft. Only the user can submit it.
export function enableVoice(input, isBusy) {
  const button = document.getElementById("dictate");
  const state = document.getElementById("voice-state");
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Speech) {
    button.disabled = true;
    button.title = "Speech recognition is unavailable in this browser";
    button.textContent = "Voice unavailable";
    return;
  }
  let current;
  button.addEventListener("click", () => {
    if (current) {
      current.stop();
      return;
    }
    if (isBusy()) return;
    const recognizer = new Speech();
    const initial = input.value;
    recognizer.lang = document.getElementById("voice-language").value;
    recognizer.continuous = false;
    recognizer.interimResults = false;
    recognizer.onresult = (event) => {
      if (current !== recognizer || isBusy() || initial !== input.value) return;
      const text = event.results[0][0].transcript.trim();
      const draft = (initial + " " + text).trim();
      if (draft.length > input.maxLength) {
        state.textContent = "Too long. Try a shorter message.";
        return;
      }
      input.value = draft;
      state.textContent = "Check the words and amount, then press Send.";
      input.focus();
    };
    recognizer.onerror = () => { state.textContent = "Could not hear you. Try again or type."; };
    recognizer.onend = () => {
      current = null;
      button.textContent = "Speak";
      if (state.textContent === "Listening…") state.textContent = "";
    };
    try {
      recognizer.start();
      current = recognizer;
      button.textContent = "Stop";
      state.textContent = "Listening…";
    } catch {
      state.textContent = "Check your microphone permission or type instead.";
    }
  });
}
