// The sign-in page. The server sets the cookie; this only sends the password and says what went wrong.
const form = document.querySelector("[data-login]"), box = form.querySelector("[data-error]"), button = form.querySelector("button");
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  button.disabled = true;
  box.hidden = true;
  let why = "Can't reach Open House. Check your connection.";
  try {
    const r = await fetch("/api/login", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: form.password.value }),
    });
    if (r.ok) { location.replace("/" + location.hash); return; }
    why = (await r.json().catch(() => ({}))).detail || "That didn't work. Try again.";
  } catch { /* offline: say so */ }
  box.textContent = why;
  box.hidden = false;
  button.disabled = false;
  form.password.select();
});
