(function () {
  document.documentElement.style.visibility = "hidden";

  window.__authUser = null;

  function reveal() {
    document.documentElement.style.visibility = "";
  }

  function whenReady(fn) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", fn);
    } else {
      fn();
    }
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#039;");
  }

  function formatDate(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (isNaN(d.getTime())) return "—";
    return d.toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "2-digit"
    });
  }

  function injectUserMenu(user) {
    if (document.querySelector(".user-menu")) return;

    const initial = (user.username || "?").trim().charAt(0).toUpperCase() || "?";

    const wrap = document.createElement("div");
    wrap.className = "user-menu";
    wrap.innerHTML = `
      <button type="button" class="user-menu-trigger" id="user-menu-trigger"
              aria-haspopup="menu" aria-expanded="false" title="Account">
        <span class="user-avatar">${escapeHtml(initial)}</span>
        <span class="user-trigger-meta">
          <span class="user-trigger-name">${escapeHtml(user.username)}</span>
          <span class="user-trigger-role">${user.isAdmin ? "Admin" : "User"}</span>
        </span>
        <i data-lucide="chevron-down" class="user-trigger-caret"></i>
      </button>
      <div class="user-menu-dropdown" id="user-menu-dropdown" role="menu" hidden>
        <div class="user-menu-header">
          <span class="user-avatar large">${escapeHtml(initial)}</span>
          <div>
            <strong>${escapeHtml(user.username)}</strong>
            <span>${user.isAdmin ? "Administrator" : "Standard user"}</span>
          </div>
        </div>
        <button type="button" class="user-menu-item" id="logout-button" role="menuitem">
          <i data-lucide="log-out"></i>
          Sign out
        </button>
      </div>
    `;

    document.body.appendChild(wrap);
  }

  function wireUserMenu() {
    const trigger = document.querySelector("#user-menu-trigger");
    const dropdown = document.querySelector("#user-menu-dropdown");
    if (!trigger || !dropdown) return;

    const close = () => {
      dropdown.hidden = true;
      trigger.setAttribute("aria-expanded", "false");
      trigger.classList.remove("open");
    };
    const open = () => {
      dropdown.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      trigger.classList.add("open");
    };

    trigger.addEventListener("click", (event) => {
      event.stopPropagation();
      if (dropdown.hidden) open();
      else close();
    });

    document.addEventListener("click", (event) => {
      if (dropdown.hidden) return;
      if (!dropdown.contains(event.target) && !trigger.contains(event.target)) {
        close();
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") close();
    });
  }

  function injectAdminNavItem() {
    const nav = document.querySelector(".main-nav");
    if (!nav) return;
    if (nav.querySelector('.nav-item[data-view="user-management"]')) return;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "nav-item";
    btn.dataset.view = "user-management";
    btn.innerHTML = '<i data-lucide="users"></i>User Management';
    nav.appendChild(btn);
  }

  function injectUserManagementPanel() {
    const shell = document.querySelector(".app-shell");
    if (!shell) return;
    if (shell.querySelector("#user-management-view")) return;

    const panel = document.createElement("aside");
    panel.className = "sidebar view-panel";
    panel.id = "user-management-view";
    panel.hidden = true;
    panel.innerHTML = `
      <div class="panel-heading">
        <span>Admin</span>
        <strong>User Management</strong>
      </div>

      <form id="create-user-form" class="api-card">
        <label for="new-username">Username</label>
        <input id="new-username" name="new-username" type="text" autocomplete="off" required>

        <label for="new-password">Password</label>
        <div class="key-row">
          <input id="new-password" name="new-password" type="password" autocomplete="new-password" required>
          <button type="button" id="toggle-new-password" class="icon-button secondary" title="Show password">
            <i data-lucide="eye"></i>
          </button>
        </div>

        <label class="switch">
          <input id="new-is-admin" type="checkbox">
          <span></span>
          Grant admin
        </label>

        <button type="submit" class="primary wide-button" id="create-user-button">
          <i data-lucide="user-plus"></i>
          Add user
        </button>

        <p id="user-management-message" class="status">Add or remove users below.</p>
      </form>

      <div class="user-list-wrap">
        <label>Existing users</label>
        <ul id="user-list" class="user-list"><li class="empty-user">Loading...</li></ul>
      </div>
    `;

    const workspace = shell.querySelector(".workspace");
    if (workspace) {
      shell.insertBefore(panel, workspace);
    } else {
      shell.appendChild(panel);
    }
  }

  function wireExistingNavToHideAdminPanel() {
    document
      .querySelectorAll('.nav-item[data-view="scrapper"], .nav-item[data-view="connect-api"]')
      .forEach(btn => {
        btn.addEventListener("click", () => {
          const mgmtBtn = document.querySelector('.nav-item[data-view="user-management"]');
          if (mgmtBtn) mgmtBtn.classList.remove("active");
          const mgmt = document.querySelector("#user-management-view");
          if (mgmt) {
            mgmt.hidden = true;
            mgmt.classList.remove("active");
          }
        });
      });
  }

  function wireAdminNavItem() {
    const btn = document.querySelector('.nav-item[data-view="user-management"]');
    if (!btn) return;
    btn.addEventListener("click", () => {
      document.querySelectorAll(".nav-item").forEach(b => {
        b.classList.toggle("active", b === btn);
      });
      document.querySelectorAll(".view-panel").forEach(p => {
        const active = p.id === "user-management-view";
        p.hidden = !active;
        p.classList.toggle("active", active);
      });
      refreshUserList();
    });
  }

  function wireLogout() {
    const btn = document.querySelector("#logout-button");
    if (!btn) return;
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        await fetch("/api/auth/logout", {
          method: "POST",
          credentials: "same-origin"
        });
      } catch (_) {}
      window.location.replace("/login.html");
    });
  }

  function wireUserManagement() {
    const form = document.querySelector("#create-user-form");
    if (!form) return;

    const message = document.querySelector("#user-management-message");
    const usernameInput = document.querySelector("#new-username");
    const passwordInput = document.querySelector("#new-password");
    const isAdminInput = document.querySelector("#new-is-admin");
    const submitBtn = document.querySelector("#create-user-button");
    const toggle = document.querySelector("#toggle-new-password");

    toggle.addEventListener("click", () => {
      const hidden = passwordInput.type === "password";
      passwordInput.type = hidden ? "text" : "password";
      toggle.title = hidden ? "Hide password" : "Show password";
      toggle.innerHTML = `<i data-lucide="${hidden ? "eye-off" : "eye"}"></i>`;
      if (window.lucide) lucide.createIcons();
    });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const payload = {
        username: usernameInput.value.trim(),
        password: passwordInput.value,
        isAdmin: isAdminInput.checked
      };
      if (!payload.username || !payload.password) {
        setUserMessage(message, "Enter a username and password.", "error");
        return;
      }
      if (payload.password.length < 8) {
        setUserMessage(message, "Password must be at least 8 characters.", "error");
        return;
      }

      submitBtn.disabled = true;
      setUserMessage(message, "Adding user...");
      try {
        const res = await fetch("/api/users", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          credentials: "same-origin",
          body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || `Failed (${res.status})`);
        usernameInput.value = "";
        passwordInput.value = "";
        isAdminInput.checked = false;
        setUserMessage(message, `User "${data.user.username}" added.`, "success");
        refreshUserList();
      } catch (error) {
        setUserMessage(message, error.message, "error");
      } finally {
        submitBtn.disabled = false;
      }
    });
  }

  async function refreshUserList() {
    const list = document.querySelector("#user-list");
    if (!list) return;
    list.innerHTML = '<li class="empty-user">Loading...</li>';
    try {
      const res = await fetch("/api/users", { credentials: "same-origin" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || "Failed to load users");

      if (!data.users || !data.users.length) {
        list.innerHTML = '<li class="empty-user">No users yet.</li>';
        return;
      }

      list.innerHTML = "";
      data.users.forEach(user => {
        const item = document.createElement("li");
        item.className = "user-row";
        const me = window.__authUser && window.__authUser.id === user.id;
        item.innerHTML = `
          <div class="user-meta">
            <strong>${escapeHtml(user.username)}</strong>
            <span>${user.isAdmin ? "Admin" : "User"} &middot; ${formatDate(user.createdAt)}</span>
          </div>
          ${me
            ? '<span class="pill neutral">You</span>'
            : `<button type="button" class="user-delete" data-id="${user.id}" title="Delete user">
                 <i data-lucide="trash-2"></i>
               </button>`}
        `;
        list.appendChild(item);
      });

      if (window.lucide) lucide.createIcons();

      list.querySelectorAll(".user-delete").forEach(btn => {
        btn.addEventListener("click", async () => {
          const id = btn.dataset.id;
          if (!confirm("Delete this user? They will be signed out and removed.")) return;
          btn.disabled = true;
          try {
            const res = await fetch(`/api/users/${id}`, {
              method: "DELETE",
              credentials: "same-origin"
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.error || "Failed");
            refreshUserList();
          } catch (error) {
            alert(error.message);
            btn.disabled = false;
          }
        });
      });
    } catch (error) {
      list.innerHTML = `<li class="empty-user">Error: ${escapeHtml(error.message)}</li>`;
    }
  }

  function setUserMessage(el, text, kind) {
    el.textContent = text;
    el.classList.remove("error", "success");
    if (kind) el.classList.add(kind);
  }

  function applyUiForUser(user) {
    window.__authUser = user;
    whenReady(() => {
      injectUserMenu(user);
      if (user.isAdmin) {
        injectAdminNavItem();
        injectUserManagementPanel();
      }
      wireExistingNavToHideAdminPanel();
      if (user.isAdmin) {
        wireAdminNavItem();
        wireUserManagement();
      }
      wireUserMenu();
      wireLogout();
      if (window.lucide) lucide.createIcons();
    });
  }

  fetch("/api/auth/me", { credentials: "same-origin" })
    .then(res => {
      if (!res.ok) {
        window.location.replace("/login.html");
        return null;
      }
      return res.json();
    })
    .then(user => {
      if (user) {
        applyUiForUser(user);
        reveal();
      }
    })
    .catch(() => {
      reveal();
      window.location.replace("/login.html");
    });
})();
