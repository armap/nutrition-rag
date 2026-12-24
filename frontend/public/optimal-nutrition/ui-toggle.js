/* Posts switch/install requests to the parent RAG shell (or falls back to navigation). */
(function () {
  // Remove any legacy service worker scoped to this iframe path so cached UI files never go stale.
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.getRegistrations().then(function (regs) {
      regs.forEach(function (reg) {
        if (reg.scope.indexOf('/optimal-nutrition/') !== -1) reg.unregister();
      });
    }).catch(function () {});
  }

  var btn = document.getElementById('switchToRag');
  if (btn) {
    btn.addEventListener('click', function () {
      if (window.parent && window.parent !== window) {
        window.parent.postMessage({ type: 'nutrition-ui-switch', mode: 'rag' }, window.location.origin);
      } else {
        window.location.href = '/?ui=rag';
      }
    });
  }
})();
