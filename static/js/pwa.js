(() => {
  const trigger = document.querySelector("[data-pwa-install]");
  const dialog = document.querySelector("[data-pwa-install-dialog]");
  if (!trigger || !dialog) return;

  const standalone = window.matchMedia("(display-mode: standalone)");
  const appleMobile = /iPad|iPhone|iPod/.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const help = dialog.querySelector("[data-pwa-install-help]");
  let installEvent;
  let installed = false;

  function updateButton() {
    trigger.hidden = installed || standalone.matches || navigator.standalone === true;
  }

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    installEvent = event;
    updateButton();
  });
  window.addEventListener("appinstalled", () => {
    installed = true;
    installEvent = undefined;
    updateButton();
  });
  standalone.addEventListener?.("change", updateButton);
  updateButton();

  function showInstructions() {
    if (!window.isSecureContext) {
      help.textContent = "برای نصب، برنامه را از طریق نشانی HTTPS یا localhost باز کنید.";
    } else if (appleMobile) {
      help.textContent = "در Safari دکمه اشتراک‌گذاری را بزنید، سپس «افزودن به صفحه اصلی» (Add to Home Screen) و «افزودن» را انتخاب کنید.";
    } else {
      help.textContent = "از منوی مرورگر گزینه «نصب برنامه» یا «افزودن به صفحه اصلی» را انتخاب کنید. اگر گزینه را نمی‌بینید، این صفحه را در Chrome یا Edge باز کنید.";
    }
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }

  dialog.querySelector("[data-pwa-install-close]").addEventListener("click", () => {
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
  });

  trigger.addEventListener("click", async () => {
    if (!installEvent) {
      showInstructions();
      return;
    }
    const prompt = installEvent;
    installEvent = undefined;
    try {
      await prompt.prompt();
      const {outcome} = await prompt.userChoice;
      if (outcome === "accepted") {
        installed = true;
        updateButton();
      }
    } catch {
      showInstructions();
    }
  });

  const worker = document.querySelector("[data-pwa-worker]")?.dataset.pwaWorker;
  if (worker && window.isSecureContext && "serviceWorker" in navigator) {
    navigator.serviceWorker.register(worker).catch((error) => {
      console.warn("Could not register the app service worker.", error);
    });
  }
})();
