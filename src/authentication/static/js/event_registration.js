// Register events for forms belonging to this application.
document.addEventListener("DOMContentLoaded", function () {
  const forms = document.querySelectorAll("form");
  console.log(
    "TAMS validation loaded:",
    document.body.dataset.page,
    forms.length,
    "form(s)",
  );

  forms.forEach(function (form) {
    // Our submit handler checks empty fields too (instead of native validation blocking it).
    form.addEventListener("submit", handleFormSubmit);
    form.querySelectorAll("input, select, textarea").forEach(function (field) {
      field.addEventListener("blur", handleFieldChange);
      field.addEventListener("change", handleFieldChange);
      field.addEventListener("input", handleFieldChange);
    });
  });
});

// Show / Hide password
document.addEventListener("DOMContentLoaded", function () {
  const toggleButton = document.querySelector(".login__password-toggle");

  if (!toggleButton) return;

  toggleButton.addEventListener("click", function () {
    const passwordInput = document.getElementById(
      toggleButton.dataset.passwordTarget,
    );

    if (!passwordInput) return;

    const isHidden = passwordInput.type === "password";

    passwordInput.type = isHidden ? "text" : "password";

    toggleButton.textContent = isHidden ? "Hide password" : "Show password";

    toggleButton.setAttribute("aria-pressed", String(isHidden));
  });
});
