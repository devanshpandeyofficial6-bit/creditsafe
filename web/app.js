(function () {
  "use strict";

  const config = window.CREDITSAFE_CONFIG || {};
  const apiBase = typeof config.apiBase === "string" ? config.apiBase.replace(/\/+$/, "") : "";

  const tokenInput = document.getElementById("token");
  const promptInput = document.getElementById("prompt");
  const idemInput = document.getElementById("idem-key");
  const generateForm = document.getElementById("generate-form");
  const generateBtn = document.getElementById("generate-btn");
  const balanceBtn = document.getElementById("balance-btn");

  const balanceValue = document.getElementById("balance-value");
  const httpStatus = document.getElementById("http-status");
  const jobIdValue = document.getElementById("job-id");
  const replayedValue = document.getElementById("replayed-value");
  const statusMessage = document.getElementById("status-message");

  function setStatus(message, statusCode) {
    statusMessage.textContent = message;
    if (statusCode !== undefined) {
      httpStatus.textContent = String(statusCode);
    }
  }

  function getAuthHeader() {
    const token = tokenInput.value.trim();
    if (!token) {
      return null;
    }
    return "Bearer " + token;
  }

  function makeIdempotencyKey() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    return "key-" + Date.now() + "-" + Math.random().toString(16).slice(2, 10);
  }

  async function checkBalance() {
    const auth = getAuthHeader();
    if (!auth) {
      setStatus("Enter a bearer token first.", "—");
      return;
    }
    balanceBtn.disabled = true;
    try {
      const res = await fetch(apiBase + "/credits", {
        method: "GET",
        headers: { Authorization: auth },
      });
      const data = await res.json().catch(function () {
        return {};
      });
      httpStatus.textContent = String(res.status);
      if (!res.ok) {
        balanceValue.textContent = "—";
        setStatus("Balance check failed (HTTP " + res.status + ").", res.status);
        return;
      }
      balanceValue.textContent = String(data.balance);
      setStatus("Balance loaded.", res.status);
    } catch (err) {
      httpStatus.textContent = "ERR";
      setStatus("Network error while checking balance: " + err.message, "ERR");
    } finally {
      balanceBtn.disabled = false;
    }
  }

  async function submitGenerate(event) {
    event.preventDefault();
    const auth = getAuthHeader();
    if (!auth) {
      setStatus("Enter a bearer token first.", "—");
      return;
    }
    const prompt = promptInput.value.trim();
    if (!prompt) {
      setStatus("Enter a prompt.", "—");
      return;
    }
    const idemKey = idemInput.value.trim() || makeIdempotencyKey();

    generateBtn.disabled = true;
    setStatus("Submitting job...", "…");
    try {
      const res = await fetch(apiBase + "/generate", {
        method: "POST",
        headers: {
          Authorization: auth,
          "Content-Type": "application/json",
          "Idempotency-Key": idemKey,
        },
        body: JSON.stringify({ prompt: prompt }),
      });
      const data = await res.json().catch(function () {
        return {};
      });
      httpStatus.textContent = String(res.status);
      if (!res.ok) {
        jobIdValue.textContent = "—";
        replayedValue.textContent = "—";
        setStatus("Generate failed (HTTP " + res.status + ").", res.status);
        return;
      }
      jobIdValue.textContent = String(data.job_id || "—");
      replayedValue.textContent = String(Boolean(data.replayed));
      setStatus(
        "Job accepted (replayed=" + Boolean(data.replayed) + ").",
        res.status
      );
    } catch (err) {
      jobIdValue.textContent = "—";
      replayedValue.textContent = "—";
      setStatus("Network error while generating job: " + err.message, "ERR");
    } finally {
      generateBtn.disabled = false;
    }
  }

  generateForm.addEventListener("submit", submitGenerate);
  balanceBtn.addEventListener("click", checkBalance);
})();
