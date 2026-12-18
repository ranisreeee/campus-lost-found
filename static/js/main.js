/* Campus Lost & Found: small, dependency-free helpers.
   The server re-checks everything; this only gives faster feedback. */
(function () {
  "use strict";

  var MAX_BYTES = 5 * 1024 * 1024;
  var ALLOWED = ["image/jpeg", "image/png", "image/gif", "image/webp"];

  // Mobile menu
  var toggle = document.querySelector(".nav-toggle");
  var nav = document.getElementById("site-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  }

  // Dismiss flash messages
  document.querySelectorAll(".flash-close").forEach(function (btn) {
    btn.addEventListener("click", function () {
      btn.closest(".flash").remove();
    });
  });

  // Confirm before destructive actions: <form data-confirm="Are you sure?">
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.getAttribute("data-confirm"))) {
        e.preventDefault();
      }
    });
  });

  // Character counter: <textarea data-counter="id-of-span">
  document.querySelectorAll("textarea[data-counter]").forEach(function (area) {
    var out = document.getElementById(area.getAttribute("data-counter"));
    function update() { if (out) { out.textContent = area.value.length; } }
    area.addEventListener("input", update);
    update();
  });

  // Show a message under a field and mark it invalid
  function setError(input, box, message) {
    if (box) {
      box.textContent = message;
      box.hidden = !message;
    }
    if (input) { input.setAttribute("aria-invalid", message ? "true" : "false"); }
  }

  // Image: check type/size and show a preview before upload
  var imageInput = document.getElementById("image");
  var preview = document.getElementById("image-preview");
  var imageError = document.getElementById("image-js-error");
  if (imageInput) {
    imageInput.addEventListener("change", function () {
      var file = imageInput.files[0];
      if (preview) { preview.hidden = true; }
      setError(imageInput, imageError, "");
      if (!file) { return; }
      if (ALLOWED.indexOf(file.type) === -1) {
        imageInput.value = "";
        setError(imageInput, imageError, "Choose a JPG, PNG, GIF or WebP image.");
        return;
      }
      if (file.size > MAX_BYTES) {
        imageInput.value = "";
        setError(imageInput, imageError, "That photo is over 5 MB. Choose a smaller one.");
        return;
      }
      if (preview) {
        preview.src = URL.createObjectURL(file);
        preview.hidden = false;
      }
    });
  }

  // Item form: friendly messages instead of the browser's default bubbles
  var itemForm = document.querySelector("form.form-card[enctype]");
  if (itemForm) {
    itemForm.addEventListener("submit", function (e) {
      var firstBad = null;
      itemForm.querySelectorAll("input[required], select[required], textarea[required]").forEach(function (el) {
        var field = el.closest(".field");
        var existing = field.querySelector(".field-error.js");
        if (existing) { existing.remove(); }
        var bad = !el.value.trim() || (el.minLength > 0 && el.value.trim().length < el.minLength);
        if (el.type === "date" && el.max && el.value > el.max) { bad = true; }
        if (bad) {
          var p = document.createElement("p");
          p.className = "field-error js";
          p.textContent = el.type === "date" ? "Pick a date that isn't in the future."
            : el.minLength > 0 ? "Enter at least " + el.minLength + " characters."
            : "This field is required.";
          field.appendChild(p);
          if (!firstBad) { firstBad = el; }
        }
      });
      if (firstBad) {
        e.preventDefault();
        firstBad.focus();
      }
    });
  }

  // Registration: password rules and matching
  var reg = document.querySelector("form[data-validate-register]");
  if (reg) {
    var regError = document.getElementById("register-js-error");
    reg.addEventListener("submit", function (e) {
      var pw = reg.elements.password.value;
      var msg = "";
      if (pw.length < 8 || !/[A-Za-z]/.test(pw) || !/\d/.test(pw)) {
        msg = "Use 8 or more characters with at least one letter and one number.";
      } else if (pw !== reg.elements.confirm.value) {
        msg = "The passwords don't match.";
      }
      setError(null, regError, msg);
      if (msg) { e.preventDefault(); }
    });
  }
})();
