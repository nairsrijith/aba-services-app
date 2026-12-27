document.querySelectorAll("[data-otp-entry]").forEach((entry) => {
  const input = entry.querySelector(".otp-input");
  const boxes = [...entry.querySelectorAll(".otp-box")];

  function renderOtpBoxes() {
    const rawValue = input.value;
    const cursorPosition = input.selectionStart ?? rawValue.length;
    const code = rawValue.replace(/\D/g, "").slice(0, boxes.length);

    if (code !== rawValue) {
      input.value = code;
      const cleanCursorPosition = rawValue
        .slice(0, cursorPosition)
        .replace(/\D/g, "").length;
      input.setSelectionRange(cleanCursorPosition, cleanCursorPosition);
    }

    const activeIndex = Math.min(input.selectionStart ?? code.length, boxes.length - 1);
    boxes.forEach((box, index) => {
      box.textContent = code[index] || "";
      box.classList.toggle(
        "is-active",
        document.activeElement === input && index === activeIndex
      );
    });
  }

  ["input", "focus", "blur", "click", "keyup", "select"].forEach((eventName) => {
    input.addEventListener(eventName, renderOtpBoxes);
  });
  renderOtpBoxes();
});
