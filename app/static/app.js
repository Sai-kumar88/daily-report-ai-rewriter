// Daily Report AI - Single-Box Frontend Controller
document.addEventListener("DOMContentLoaded", () => {
  const reportInput = document.getElementById("reportInput");
  const additionalInputWrapper = document.getElementById("additionalInputWrapper");
  const additionalInput = document.getElementById("additionalInput");
  const additionalCharCounter = document.getElementById("additionalCharCounter");
  const rewriteMode = document.getElementById("rewriteMode");
  const charCounter = document.getElementById("charCounter");
  const rewriteBtn = document.getElementById("rewriteBtn");
  const clearBtn = document.getElementById("clearBtn");
  const copyBtn = document.getElementById("copyBtn");
  const undoBtn = document.getElementById("undoBtn");
  const spinner = document.getElementById("btnSpinner");
  const btnText = document.getElementById("btnText");
  const statusNotice = document.getElementById("statusNotice");
  const statusIcon = document.getElementById("statusIcon");
  const statusText = document.getElementById("statusText");

  let sourceText = "";
  let undoText = "";
  let undoSourceText = "";
  let hasRewritten = false;
  let activeController = null;

  const autoResizeInput = (el = reportInput) => {
    if (!el) return;
    const minHeight = el === reportInput ? 200 : 110;
    el.style.height = "auto";
    el.style.height = `${Math.max(minHeight, el.scrollHeight + 4)}px`;
  };

  const toggleAdditionalInput = () => {
    const isOther = rewriteMode && rewriteMode.value === "other";
    if (additionalInputWrapper) {
      additionalInputWrapper.style.display = isOther ? "flex" : "none";
    }
    if (isOther && reportInput.value.trim().length >= 3 && additionalInput) {
      additionalInput.focus();
    }
  };

  // Update character count and button states
  const updateCharCount = () => {
    const length = reportInput.value.length;
    charCounter.textContent = `${length} / 2000`;

    const isOther = rewriteMode && rewriteMode.value === "other";
    const additionalLength = additionalInput ? additionalInput.value.length : 0;
    if (additionalCharCounter) {
      additionalCharCounter.textContent = `${additionalLength} / 2000`;
      additionalCharCounter.style.color = additionalLength > 2000 ? "var(--error-text)" : "var(--text-muted)";
    }

    if (length > 2000 || (isOther && additionalLength > 2000)) {
      if (length > 2000) {
        charCounter.style.color = "var(--error-text)";
      }
      rewriteBtn.disabled = true;
    } else {
      charCounter.style.color = "var(--text-muted)";
      rewriteBtn.disabled = length < 3;
    }

    if (length === 0) {
      copyBtn.style.display = "none";
      undoBtn.style.display = "none";
      hideNotice();
    }
  };

  // Show warning or error banner
  const showNotice = (message, type = "warning") => {
    statusNotice.className = `status-notice ${type}`;
    statusNotice.style.display = "flex";
    statusIcon.textContent = type === "success" ? "✓" : type === "warning" ? "⚠️" : "✕";
    statusText.textContent = message;
  };

  // Hide status banner
  const hideNotice = () => {
    statusNotice.className = "status-notice";
    statusNotice.style.display = "none";
  };

  // Always use the user's own input text rather than recursively rewriting AI output
  const getInputForRewrite = () => {
    if (hasRewritten && sourceText) {
      return sourceText;
    }
    return reportInput.value.trim();
  };

  // Rewrite action handler (triggered only when user clicks Rewrite or presses Ctrl+Enter)
  const handleRewrite = async () => {
    const selectedMode = (rewriteMode && rewriteMode.value) ? rewriteMode.value : "normal";
    const inputContent = getInputForRewrite();
    const extraContent = additionalInput ? additionalInput.value.trim() : "";

    if (!inputContent || inputContent.length < 3) {
      showNotice("Please enter at least 3 characters before rewriting.", "warning");
      reportInput.focus();
      return;
    }

    if (inputContent.length > 2000) {
      showNotice("Description must not exceed 2000 characters.", "error");
      return;
    }

    if (selectedMode === "other") {
      if (!extraContent) {
        showNotice("Please enter additional content to combine with the previous report.", "warning");
        if (additionalInput) additionalInput.focus();
        return;
      }
      if (extraContent.length > 2000) {
        showNotice("Additional content must not exceed 2000 characters.", "error");
        if (additionalInput) additionalInput.focus();
        return;
      }
    }

    if (!hasRewritten && selectedMode !== "other") {
      sourceText = inputContent;
    }

    if (activeController) {
      activeController.abort();
    }
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    activeController = controller;

    hideNotice();
    rewriteBtn.disabled = true;
    spinner.style.display = "inline-block";
    btnText.textContent = "Rewriting...";

    try {
      const requestPayload = {
        description: inputContent,
        mode: selectedMode,
      };
      if (selectedMode === "other" && extraContent) {
        requestPayload.additional_content = extraContent;
      }

      const response = await fetch("/api/rewrite-daily-report", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json",
        },
        body: JSON.stringify(requestPayload),
        ...(controller ? { signal: controller.signal } : {}),
      });

      const data = await response.json();

      if (!response.ok) {
        let errorMsg = data.detail || data.message || "Failed to rewrite report.";
        if (Array.isArray(data.details) && data.details.length > 0 && data.details[0].message) {
          errorMsg = data.details[0].message;
        }
        if (response.status === 503) {
          errorMsg = "NVIDIA API key error. Please verify NVIDIA_API_KEY in .env.";
        }
        showNotice(errorMsg, "error");
        return;
      }

      if (data.status === "needs_clarification") {
        showNotice(data.rewritten || "Please provide more specific details.", "warning");
        return;
      }

      // Preserve pre-rewrite state for Undo, and reflect generated output directly in the top box
      undoText = reportInput.value;
      undoSourceText = sourceText || inputContent;
      reportInput.value = data.rewritten;
      hasRewritten = true;

      if (selectedMode === "other") {
        // Keep sourceText strictly as combined USER input (never AI-generated text)
        const separator = /[.!?]$/.test(inputContent) ? " " : ". ";
        sourceText = `${inputContent}${separator}${extraContent}`;
        if (additionalInput) {
          additionalInput.value = "";
          additionalInput.style.height = "";
        }
      } else {
        sourceText = inputContent;
      }

      autoResizeInput(reportInput);
      updateCharCount();
      hideNotice();
      copyBtn.style.display = "inline-flex";
      undoBtn.style.display = undoText ? "inline-flex" : "none";
    } catch (err) {
      if (err && err.name === "AbortError") {
        return;
      }
      console.error("Rewrite network failure:", err);
      showNotice("Connection error. Make sure the server is running on port 8080.", "error");
    } finally {
      if (activeController === controller) {
        activeController = null;
        updateCharCount();
        spinner.style.display = "none";
        btnText.textContent = "Rewrite";
      }
    }
  };

  // Manual edits become the new source text
  reportInput.addEventListener("input", () => {
    sourceText = reportInput.value.trim();
    undoText = "";
    undoSourceText = "";
    hasRewritten = false;
    undoBtn.style.display = "none";
    autoResizeInput(reportInput);
    updateCharCount();
  });

  if (additionalInput) {
    additionalInput.addEventListener("input", () => {
      autoResizeInput(additionalInput);
      updateCharCount();
    });

    additionalInput.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
        e.preventDefault();
        handleRewrite();
      }
    });
  }

  // Selecting an option ONLY updates the UI state; user clicks Rewrite to generate
  rewriteMode.addEventListener("change", () => {
    hideNotice();
    toggleAdditionalInput();
    updateCharCount();
  });

  reportInput.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      handleRewrite();
    }
  });

  rewriteBtn.addEventListener("click", handleRewrite);

  undoBtn.addEventListener("click", () => {
    if (!undoText) return;
    reportInput.value = undoText;
    sourceText = undoSourceText || undoText.trim();
    hasRewritten = undoSourceText ? undoText.trim() !== undoSourceText : false;
    undoText = "";
    undoSourceText = "";
    undoBtn.style.display = "none";
    if (!hasRewritten) {
      copyBtn.style.display = "none";
    }
    hideNotice();
    autoResizeInput(reportInput);
    updateCharCount();
    reportInput.focus();
  });

  clearBtn.addEventListener("click", () => {
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
    reportInput.value = "";
    reportInput.style.height = "";
    if (additionalInput) {
      additionalInput.value = "";
      additionalInput.style.height = "";
    }
    sourceText = "";
    undoText = "";
    undoSourceText = "";
    hasRewritten = false;
    copyBtn.style.display = "none";
    undoBtn.style.display = "none";
    spinner.style.display = "none";
    btnText.textContent = "Rewrite";
    hideNotice();
    updateCharCount();
    reportInput.focus();
  });

  copyBtn.addEventListener("click", async () => {
    const textToCopy = reportInput.value.trim();
    if (!textToCopy) return;

    const showCopiedFeedback = () => {
      const originalLabel = copyBtn.textContent;
      copyBtn.textContent = "Copied!";
      setTimeout(() => {
        copyBtn.textContent = originalLabel;
      }, 2000);
    };

    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(textToCopy);
        showCopiedFeedback();
        return;
      }
      const tempTextarea = document.createElement("textarea");
      tempTextarea.value = textToCopy;
      tempTextarea.setAttribute("readonly", "");
      tempTextarea.style.position = "fixed";
      tempTextarea.style.opacity = "0";
      document.body.appendChild(tempTextarea);
      tempTextarea.select();
      document.execCommand("copy");
      document.body.removeChild(tempTextarea);
      showCopiedFeedback();
    } catch (err) {
      console.error("Clipboard copy failed:", err);
      showNotice("Unable to copy automatically. Please copy the text manually.", "warning");
    }
  });

  window.addEventListener("pageshow", () => {
    toggleAdditionalInput();
    updateCharCount();
  });

  toggleAdditionalInput();
  updateCharCount();
});
