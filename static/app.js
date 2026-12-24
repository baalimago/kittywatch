// Shared by every page.

for (const input of document.querySelectorAll("[data-local-timezone]")) {
  input.value = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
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

for (const button of document.querySelectorAll("[data-share]")) {
  const { share: url, shareTitle: title } = button.dataset;
  const phone = matchMedia("(pointer: coarse)").matches && navigator.share;
  if (!phone) button.textContent = button.textContent.replace("Share", "Copy");
  const label = button.textContent;
  if (!phone && !navigator.clipboard) continue;
  button.hidden = false;
  button.addEventListener("click", async () => {
    try {
      if (phone) return await navigator.share({ title, url });
      await navigator.clipboard.writeText(url);
      button.textContent = "Link copied";
    } catch (error) {
      if (error.name === "AbortError") return;
      button.textContent = "Couldn't copy";
    }
    setTimeout(() => (button.textContent = label), 2500);
  });
}
