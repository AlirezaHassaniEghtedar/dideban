const form = document.querySelector("#source-form");
const message = document.querySelector("#admin-message");
let selectedSource = null;

async function api(path, method = "GET", data = undefined) {
  const response = await fetch("/api/v1/admin" + path, {
    method,
    headers: data === undefined ? {} : { "Content-Type": "application/json" },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) {
    const detail = typeof result.detail === "string" ? result.detail : JSON.stringify(result.detail);
    throw new Error(detail || String(response.status));
  }
  return result;
}

function withFeedback(action) {
  return async () => {
    try {
      await action();
    } catch (error) {
      message.textContent = `خطا: ${error.message}`;
    }
  };
}

function item(list, text) {
  const entry = document.createElement("li");
  entry.textContent = text;
  list.append(entry);
  return entry;
}

function button(parent, label, action) {
  const control = document.createElement("button");
  control.type = "button";
  control.textContent = label;
  control.addEventListener("click", withFeedback(action));
  parent.append(" ", control);
}

function edit(source) {
  form.reset();
  selectedSource = source.id ?? null;
  for (const input of form.querySelectorAll("input, select")) {
    const value = source[input.name];
    if (value === undefined) continue;
    if (input.type === "checkbox") input.checked = value;
    else input.value = Array.isArray(value) ? value.join(", ") : value;
  }
  form.elements.entry_url.focus();
}

async function refresh() {
  const [status, candidates, review] = await Promise.all([api("/status"), api("/candidates"), api("/review")]);
  for (const id of ["health", "sources", "jobs", "candidates", "review"]) {
    document.getElementById(id).replaceChildren();
  }
  const get = id => document.getElementById(id);
  const unknown = "ثبت نشده";
  item(get("health"), `صف: ${JSON.stringify(status.queue)} | قدیمی‌ترین کار آماده: ${status.oldest_due_job ?? unknown}`);
  item(get("health"), `زمان‌بند: ${status.beat_heartbeat ?? unknown} | پردازشگر: ${status.worker_heartbeat ?? unknown}`);
  for (const source of status.sources) {
    const row = item(get("sources"), `${source.host} · ${source.enabled ? "فعال" : "غیرفعال"} · `
      + `تلاش: ${source.last_attempt ?? unknown} · موفق: ${source.last_success ?? unknown} · `
      + `نوبت: ${source.next_due} · خطای اخیر: ${source.last_error ?? "—"}`);
    button(row, "ویرایش", () => edit(source));
    if (source.policy_status === "approved") button(row, source.enabled ? "غیرفعال‌سازی" : "فعال‌سازی", async () => {
      await api(`/sources/${source.id}`, "PUT", { ...source, enabled: !source.enabled });
      await refresh();
    });
    if (source.enabled) button(row, "پایش اکنون", async () => {
      const job = await api(`/sources/${source.id}/crawl`, "POST", {});
      await refresh();
      message.textContent = `کار ${job.job_id} در صف قرار گرفت.`;
    });
  }
  for (const job of status.jobs) {
    const row = item(get("jobs"), `#${job.id} · ${job.kind} · ${job.state} · ${job.last_error ?? "—"}`);
    if (job.state === "failed" && job.source_id) button(row, "تلاش دوباره", async () => {
      await api(`/jobs/${job.id}/retry`, "POST", {});
      await refresh();
    });
  }
  for (const candidate of candidates.items) {
    const row = item(get("candidates"), `${candidate.url} · ${candidate.route} · ${candidate.parent}`);
    button(row, "بررسی برای ثبت", () => edit({ entry_url: candidate.url, enabled: false }));
  }
  for (const notice of review.items) {
    const row = item(get("review"), `${notice.title} · ${notice.url} · ${notice.evidence.deadline ?? unknown}`);
    const reason = document.createElement("input");
    reason.setAttribute("aria-label", "دلیل تصمیم");
    reason.placeholder = "دلیل تصمیم";
    row.append(reason);
    for (const [decision, label] of [["approve", "تأیید"], ["reject", "رد"]]) {
      button(row, label, async () => {
        await api(`/opportunities/${notice.id}/moderate`, "POST", {
          document_id: notice.document_id, decision, reason: reason.value,
        });
        await refresh();
      });
    }
  }
  message.textContent = "وضعیت به‌روز شد.";
}

form.addEventListener("reset", () => { selectedSource = null; });
form.addEventListener("submit", event => {
  event.preventDefault();
  void withFeedback(async () => {
    const values = Object.fromEntries(new FormData(form));
    values.allowed_path_prefixes = values.allowed_path_prefixes.split(",").map(value => value.trim()).filter(Boolean);
    for (const name of ["enabled", "primary_source", "auto_publish"]) values[name] = form.elements[name].checked;
    await api(selectedSource ? `/sources/${selectedSource}` : "/sources", selectedSource ? "PUT" : "POST", values);
    form.reset();
    await refresh();
  })();
});
document.querySelector("#reload-admin").addEventListener("click", withFeedback(refresh));
void withFeedback(refresh)();
