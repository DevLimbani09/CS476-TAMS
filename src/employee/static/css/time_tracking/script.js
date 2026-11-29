(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const pad = (n) => String(n).padStart(2, "0");
  const dateKey = (d) =>
    `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const parseDate = (s) => {
    const [y, m, d] = s.split("-").map(Number);
    return new Date(y, m - 1, d);
  };
  const addDays = (d, n) => {
    const x = new Date(d);
    x.setDate(x.getDate() + n);
    return x;
  };
  const monday = (d) =>
    addDays(
      new Date(d.getFullYear(), d.getMonth(), d.getDate()),
      -((d.getDay() + 6) % 7),
    );
  const minutes = (s) => {
    const [h, m] = s.split(":").map(Number);
    return h * 60 + m;
  };
  const fmtHours = (n) => `${Number((n / 60).toFixed(2))}h`;
  const fmtTime = (s) => {
    const [h, m] = s.split(":").map(Number);
    return `${((h + 11) % 12) + 1}:${pad(m)} ${h >= 12 ? "PM" : "AM"}`;
  };
  const fmtDate = (d) =>
    d.toLocaleDateString("en-CA", { month: "short", day: "numeric" });
  const today = dateKey(new Date());
  const startHour = 7,
    endHour = 19,
    pxPerHour = 50;
  const escapeHTML = (s) =>
    String(s).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  const dialog = $("entry-dialog");
  const form = $("entry-form");
  const saveUrl = $("tracking-config")?.dataset.saveUrl;
  const initialData = $("tracking-entries-data");
  if (!dialog || !form || !saveUrl || !initialData) {
    console.error(
      "Time Tracking configuration is missing. Check tracking-config and tracking-entries-data.",
    );
    return;
  }
  let entries = [];
  try {
    entries = JSON.parse(initialData.textContent || "[]");
  } catch (err) {
    console.error("Could not read saved time entries:", err);
  }
  const params = new URLSearchParams(window.location.search);
  let week = monday(
    params.get("week") ? parseDate(params.get("week")) : new Date(),
  );
  if (Number.isNaN(week.getTime())) week = monday(new Date());
  let editingId = null;
  let busy = false;
  // Draw the selected week and total work and break hours separately.
  function render() {
    const last = addDays(week, 6);
    $("week-label").textContent =
      `${fmtDate(week)} – ${fmtDate(last)}, ${last.getFullYear()}`;
    let head = '<div class="time-tracking__time-label">Time</div>';
    let body = '<div class="time-tracking__hour-axis">';
    for (let h = startHour; h <= endHour; h++)
      body += `<span style="top:${(h - startHour) * pxPerHour}px">${((h + 11) % 12) + 1} ${h >= 12 ? "PM" : "AM"}</span>`;
    body += "</div>";
    let work = 0,
      breaks = 0;
    for (let i = 0; i < 7; i++) {
      const day = addDays(week, i),
        key = dateKey(day);
      const daily = entries.filter((e) => e.date === key);
      const total = daily.reduce(
        (n, e) => n + minutes(e.end) - minutes(e.start),
        0,
      );
      work += daily
        .filter((e) => e.category !== "break")
        .reduce((n, e) => n + minutes(e.end) - minutes(e.start), 0);
      breaks += daily
        .filter((e) => e.category === "break")
        .reduce((n, e) => n + minutes(e.end) - minutes(e.start), 0);
      head += `<div class="time-tracking__day-heading ${key === today ? "is-today" : ""}"><strong>${day.toLocaleDateString("en-CA", { weekday: "short" })}</strong><span>${fmtDate(day)}</span><small>${fmtHours(total)} logged</small></div>`;
      body += `<div class="time-tracking__day-column ${key === today ? "is-today" : ""}">`;
           // Use the start time to place each block and its duration to set the height.
      for (const e of daily) {
        const top = ((minutes(e.start) - startHour * 60) * pxPerHour) / 60;
        const height = ((minutes(e.end) - minutes(e.start)) * pxPerHour) / 60;
        body += `<button type="button" class="time-tracking__entry time-tracking__entry--${escapeHTML(e.category)}" data-edit="${Number(e.id)}" style="top:${top}px;height:${Math.max(22, height - 2)}px"><span>${fmtTime(e.start)} – ${fmtTime(e.end)}</span><strong>${escapeHTML(e.description)}</strong></button>`;
      }
      body += `<button type="button" class="time-tracking__day-add" data-add="${key}" aria-label="Add entry for ${fmtDate(day)}">+</button></div>`;
    }
    $("calendar-header").innerHTML = head;
    $("calendar-body").innerHTML = body;
    $("total-hours").textContent = fmtHours(work + breaks);
    $("work-hours").textContent = fmtHours(work);
    $("break-hours").textContent = fmtHours(breaks);
  }
  function showError(message) {
    const error = $("entry-error");
    error.textContent = message;
    error.hidden = false;
  }
  function openEntry(entry = null, date = dateKey(week)) {
    editingId = entry?.id ?? null;
    $("dialog-title").textContent = entry
      ? "Edit time entry"
      : "Add time entry";
    $("entry-date").value = entry?.date ?? date;
    $("entry-start").value = entry?.start ?? "09:00";
    $("entry-end").value = entry?.end ?? "10:00";
    $("entry-category").value = entry?.category ?? "work";
    $("entry-description").value = entry?.description ?? "";
    if ($("entry-project"))
      $("entry-project").value = entry?.project_name ?? "";
    $("delete-entry").hidden = !entry;
    $("entry-error").hidden = true;
    dialog.showModal();
  }
  function navigateToWeek(d) {
    const url = new URL(window.location.href);
    url.searchParams.set("week", dateKey(monday(d)));
    window.location.assign(url.toString());
  }
    // Send the save or delete request to Django and pass any error back to the form.
  async function sendAction(data) {
    const csrf = form.querySelector('[name="csrfmiddlewaretoken"]')?.value;
    if (!csrf)
      throw new Error(
        "CSRF token missing. Add {% csrf_token %} inside entry-form.",
      );
    const response = await fetch(saveUrl, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": csrf, "X-Requested-With": "XMLHttpRequest" },
      body: data,
    });
    const result = await response.json().catch(() => null);
    if (!response.ok || !result?.success)
      throw new Error(result?.error || `Request failed (${response.status}).`);
    return result;
  }
  function setBusy(value) {
    busy = value;
    form.querySelectorAll("button").forEach((button) => {
      button.disabled = value;
    });
  }
  $("previous-week").addEventListener("click", () =>
    navigateToWeek(addDays(week, -7)),
  );
  $("next-week").addEventListener("click", () =>
    navigateToWeek(addDays(week, 7)),
  );
  $("today-week").addEventListener("click", () => navigateToWeek(new Date()));
  $("add-entry").addEventListener("click", () => openEntry());
  $("calendar-body").addEventListener("click", (event) => {
    const edit = event.target.closest("[data-edit]");
    const add = event.target.closest("[data-add]");
    if (edit) {
      const entry = entries.find(
        (e) => Number(e.id) === Number(edit.dataset.edit),
      );
      if (entry) openEntry(entry);
    } else if (add) openEntry(null, add.dataset.add);
  });
  $("close-dialog").addEventListener("click", () => {
    if (!busy) dialog.close();
  });
  $("cancel-entry").addEventListener("click", () => {
    if (!busy) dialog.close();
  });
  $("delete-entry").addEventListener("click", async () => {
    if (
      busy ||
      editingId === null ||
      !window.confirm("Delete this time entry?")
    )
      return;
    setBusy(true);
    try {
      const data = new FormData();
      data.set("action", "delete");
      data.set("entry_id", String(editingId));
      await sendAction(data);
      window.location.reload();
    } catch (err) {
      showError(err.message);
      setBusy(false);
    }
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const date = $("entry-date").value,
      start = $("entry-start").value,
      end = $("entry-end").value;
    const category = $("entry-category").value,
      description = $("entry-description").value.trim();
    $("entry-error").hidden = true;
    if (
      !date ||
      !start ||
      !end ||
      !description ||
      minutes(end) <= minutes(start)
    )
      return showError(
        "Provide a date, description, and an end time after the start time.",
      );
    if (minutes(start) < startHour * 60 || minutes(end) > endHour * 60)
      return showError(
        "This calendar supports entries from 7:00 AM to 7:00 PM.",
      );
          // Check for overlaps on the same day. Skip the entry we're editing.
    if (
      entries.some(
        (e) =>
          Number(e.id) !== Number(editingId) &&
          e.date === date &&
          minutes(start) < minutes(e.end) &&
          minutes(end) > minutes(e.start),
      )
    )
      return showError("This entry overlaps another activity.");
    const data = new FormData();
    data.set("action", "save");
    data.set("entry_id", editingId === null ? "" : String(editingId));
    data.set("date", date);
    data.set("start_time", start);
    data.set("end_time", end);
    data.set("category", category);
    data.set("description", description);
    data.set("project_name", $("entry-project")?.value.trim() || "");
    setBusy(true);
    try {
      await sendAction(data);
      navigateToWeek(parseDate(date));
    } catch (err) {
      showError(err.message);
      setBusy(false);
    }
  });
  render();
})();
