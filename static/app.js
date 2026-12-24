const localToday = new Date().toLocaleDateString("sv-SE"); // YYYY-MM-DD

// The server only knows UTC, so "today" is settled here, in the guard's time zone.
const day = document.querySelector("#day[data-today]");
if (day) day.value = localToday;

const status = document.querySelector("#status");
if (status) {
  if (status.dataset.day === localToday) {
    status.textContent = `Checked in today by ${status.dataset.guard}`;
    status.classList.add("ok");
  } else if (status.dataset.day) {
    status.textContent = `No check-in yet today. ${status.textContent.trim()}`;
  }
}

const guard = document.querySelector("#guard_name");
if (guard) {
  try {
    guard.value ||= localStorage.getItem("guard_name") || "";
    guard.form.addEventListener("submit", () => localStorage.setItem("guard_name", guard.value));
  } catch {
    // Storage is blocked: the guard types their name each time.
  }
}

const copy = document.querySelector("#copy");
if (copy && navigator.clipboard) {
  copy.hidden = false;
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(location.href.split("#")[0]);
      copy.textContent = "Link copied";
    } catch {
      copy.textContent = "Copy it from the address bar";
    }
    setTimeout(() => (copy.textContent = "Copy link"), 2500);
  });
}
