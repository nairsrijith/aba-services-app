const authBody = document.body;
const authTabs = [...document.querySelectorAll(".auth-tab")];
const authPanels = [...document.querySelectorAll(".auth-panel")];

function showAuthTab(tabName) {
  const activeTab = document.getElementById(`${tabName}-tab`);
  const activePanel = document.getElementById(`${tabName}-panel`);
  if (!activeTab || !activePanel) return;

  authTabs.forEach((tab) => {
    const selected = tab === activeTab;
    tab.classList.toggle("active", selected);
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
  });
  authPanels.forEach((panel) => {
    panel.hidden = panel !== activePanel;
  });
}

authTabs.forEach((tab) => {
  tab.addEventListener("click", () => showAuthTab(tab.id.replace("-tab", "")));
});

document.querySelectorAll("[data-tab-link]").forEach((link) => {
  link.addEventListener("click", (event) => {
    event.preventDefault();
    const tabName = link.dataset.tabLink;
    showAuthTab(tabName);
    const url = new URL(window.location.href);
    if (tabName === "login") {
      url.searchParams.delete("tab");
    } else {
      url.searchParams.set("tab", tabName);
    }
    window.history.replaceState({}, "", url);
  });
});

const requestedTab = new URLSearchParams(window.location.search).get("tab");
const tabWithErrors = ["login", "register", "forgot"].find((tabName) => {
  const panel = document.getElementById(`${tabName}-panel`);
  return panel?.querySelector(".field-error");
});
const setupRequired = authBody.dataset.require2faSetup === "true";
showAuthTab(
  ["login", "register", "forgot"].includes(requestedTab)
    ? requestedTab
    : tabWithErrors || authBody.dataset.activeTab || "login"
);

document.getElementById("loginThemeToggle").addEventListener("click", () => {
  const isDark = document.documentElement.getAttribute("data-theme") === "dark";
  if (isDark) {
    document.documentElement.removeAttribute("data-theme");
  } else {
    document.documentElement.setAttribute("data-theme", "dark");
  }
  try {
    localStorage.setItem("theme", isDark ? "light" : "dark");
  } catch (error) {
    // Theme changes still apply for this page when browser storage is unavailable.
  }
});

function initPasswordToggle(inputId, buttonId) {
  const input = document.getElementById(inputId);
  const button = document.getElementById(buttonId);
  button.addEventListener("click", () => {
    const isHidden = input.type === "password";
    input.type = isHidden ? "text" : "password";
    button.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
    button.setAttribute("aria-pressed", String(isHidden));
  });
}

initPasswordToggle("login-password", "loginPasswordToggle");
initPasswordToggle("register-password", "registerPasswordToggle");

const registrationPassword = document.getElementById("register-password");
const confirmPassword = document.getElementById("confirm-password");
const validatePasswordMatch = () => {
  confirmPassword.setCustomValidity(
    confirmPassword.value && confirmPassword.value !== registrationPassword.value
      ? "Passwords do not match."
      : ""
  );
};
registrationPassword.addEventListener("input", validatePasswordMatch);
confirmPassword.addEventListener("input", validatePasswordMatch);

async function submitTwoFactorForm(form, url, codeInput, errorOutput, fallbackMessage) {
  const code = document.getElementById(codeInput);
  const error = document.getElementById(errorOutput);
  error.hidden = true;

  try {
    const response = await fetch(url, {
      method: "POST",
      body: new FormData(form)
    });
    const data = await response.json();
    if (response.ok && data.status === "success") {
      window.location.href = data.redirect;
      return;
    }
    error.textContent = data.message || fallbackMessage;
  } catch (requestError) {
    error.textContent = fallbackMessage;
  }

  error.hidden = false;
  code.value = "";
  code.dispatchEvent(new Event("input", { bubbles: true }));
  code.focus();
}

document.getElementById("verify2faForm").addEventListener("submit", (event) => {
  event.preventDefault();
  submitTwoFactorForm(
    event.currentTarget,
    authBody.dataset.verifyUrl,
    "verify2faCode",
    "verify2faError",
    "Unable to verify the code. Please try again."
  );
});

document.getElementById("setup2faForm").addEventListener("submit", (event) => {
  event.preventDefault();
  submitTwoFactorForm(
    event.currentTarget,
    authBody.dataset.setupUrl,
    "setup2faCode",
    "setup2faError",
    "Unable to set up two-factor authentication. Please try again."
  );
});

if (authBody.dataset.requireTwoFactor === "true") {
  const dialog = document.getElementById("verify2faModal");
  dialog.showModal();
  document.getElementById("verify2faCode").focus();
}

if (setupRequired) {
  document.getElementById("setup2faCode").focus();
}
