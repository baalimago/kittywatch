// The owner's setup form: adding and removing rows.

const zones = document.querySelector("#timezones");
zones.append(...(Intl.supportedValuesOf?.("timeZone") ?? []).map((zone) => new Option("", zone)));

function showWhen(row) {
  const repeats = row.querySelector("[data-repeats]");
  if (!repeats) return;
  for (const part of row.querySelectorAll("[data-when]")) {
    part.hidden = part.dataset.when !== repeats.value;
  }
}

let added = 0;
for (const button of document.querySelectorAll("[data-add-row]")) {
  const kind = button.dataset.addRow;
  const rows = document.querySelector(`[data-rows="${kind}"]`);
  const template = document.querySelector(`[data-template="${kind}"]`);
  button.hidden = false;
  button.addEventListener("click", () => {
    const holder = document.createElement("template");
    holder.innerHTML = template.innerHTML.replaceAll("NEW", `new${++added}`);
    const row = holder.content.firstElementChild;
    rows.append(row);
    showWhen(row);
    row.querySelector("input:not([type=hidden])").focus();
  });
}

document.querySelectorAll(".row").forEach(showWhen);
document.addEventListener("change", (event) => {
  if (event.target.matches("[data-repeats]")) showWhen(event.target.closest(".row"));
});
document.addEventListener("click", (event) => {
  if (event.target.matches("[data-remove-row]")) event.target.closest(".row").remove();
});
