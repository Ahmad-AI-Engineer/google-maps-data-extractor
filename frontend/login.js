document.addEventListener("DOMContentLoaded", init);

async function init() {
  lucide.createIcons();

  const form = document.querySelector("#login-form");
  const usernameInput = document.querySelector("#username");
  const passwordInput = document.querySelector("#password");
  const toggleBtn = document.querySelector("#toggle-password");
  const submitBtn = document.querySelector("#submit-login");
  const message = document.querySelector("#login-message");

  try {
    const res = await fetch("/api/auth/me", { credentials: "same-origin" });
    if (res.ok) {
      window.location.replace("/");
      return;
    }
  } catch (_) {}

  toggleBtn.addEventListener("click", () => {
    const hidden = passwordInput.type === "password";
    passwordInput.type = hidden ? "text" : "password";
    toggleBtn.title = hidden ? "Hide password" : "Show password";
    toggleBtn.innerHTML = `<i data-lucide="${hidden ? "eye-off" : "eye"}"></i>`;
    lucide.createIcons();
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const username = usernameInput.value.trim();
    const password = passwordInput.value;
    if (!username || !password) {
      setMessage(message, "Enter your username and password.", "error");
      return;
    }

    submitBtn.disabled = true;
    setMessage(message, "Signing you in...");

    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username, password })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.error || `Login failed (${res.status})`);
      }
      setMessage(message, "Welcome back. Redirecting...", "success");
      window.setTimeout(() => window.location.replace("/"), 350);
    } catch (error) {
      setMessage(message, error.message, "error");
      submitBtn.disabled = false;
    }
  });
}

function setMessage(el, text, kind) {
  el.textContent = text;
  el.classList.remove("error", "success");
  if (kind) el.classList.add(kind);
}
