/* Posts a switch request to the parent RAG shell (or falls back to navigation). */
(function () {
  var btn = document.getElementById('switchToRag');
  if (!btn) return;
  btn.addEventListener('click', function () {
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'nutrition-ui-switch', mode: 'rag' }, window.location.origin);
    } else {
      window.location.href = '/?ui=rag';
    }
  });
})();
