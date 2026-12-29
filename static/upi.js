(function () {
  const root = document.getElementById("upi-payment-tracker");
  if (!root) return;

  const expiresAtIso = root.dataset.expiresAt;
  const statusUrl = root.dataset.statusUrl;
  const receiptUrl = root.dataset.receiptUrl;
  const countdownEl = document.getElementById("upi-countdown");

  if (expiresAtIso && countdownEl) {
    const expiresMs = new Date(expiresAtIso).getTime();
    const updateTimer = function () {
      const diff = Math.max(0, Math.floor((expiresMs - Date.now()) / 1000));
      const mins = String(Math.floor(diff / 60)).padStart(2, "0");
      const secs = String(diff % 60).padStart(2, "0");
      countdownEl.textContent = diff > 0 ? "Expires in " + mins + ":" + secs : "Order expired";
      if (diff === 0) {
        window.location.reload();
      }
    };
    updateTimer();
    setInterval(updateTimer, 1000);
  }

  if (statusUrl) {
    setInterval(async function () {
      try {
        const resp = await fetch(statusUrl, { credentials: "same-origin" });
        if (!resp.ok) return;
        const data = await resp.json();
        if (data.status === "PAID" && receiptUrl) {
          window.location.href = receiptUrl;
        } else if (data.status && data.status !== "PENDING") {
          window.location.reload();
        }
      } catch (_) {
        // Ignore transient polling errors
      }
    }, 5000);
  }
})();
