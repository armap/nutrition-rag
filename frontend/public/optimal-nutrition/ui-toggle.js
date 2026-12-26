/* Floating AI assistant toggle and language sync for the static Optimal Nutrition UI. */
(function () {
  var LANGS = ['ca', 'es', 'en'];
  var LABELS = { ca: "Assistent d'IA", es: 'Asistente de IA', en: 'AI Assistant' };
  var launcher = document.getElementById('aiLauncher');
  var chatWindow = document.getElementById('aiChatWindow');
  var frame = document.getElementById('aiChatFrame');
  if (!launcher || !chatWindow || !frame) return;

  function currentLang() {
    var l = (document.documentElement.lang || '').slice(0, 2).toLowerCase();
    return LANGS.indexOf(l) !== -1 ? l : 'ca';
  }
  function srcFor(l) {
    return '/?widget=1&lang=' + l;
  }
  function postLang(l) {
    try {
      if (frame.contentWindow) {
        frame.contentWindow.postMessage({ type: 'nutrition-lang', lang: l }, window.location.origin);
      }
    } catch (e) {}
  }

  var lang = currentLang();
  var frameLoaded = false;
  launcher.setAttribute('aria-label', LABELS[lang] || LABELS.en);
  if (frame.getAttribute('src') !== srcFor(lang)) frame.src = srcFor(lang);

  frame.addEventListener('load', function () {
    frameLoaded = true;
    postLang(lang);
  });

  launcher.addEventListener('click', function (e) {
    e.stopPropagation();
    var open = chatWindow.hidden;
    chatWindow.hidden = !open;
    launcher.setAttribute('aria-expanded', String(open));
  });

  // Clicking anywhere outside the chat window (and not on the launcher)
  // closes/minimizes it the same way as tapping the robot button again.
  document.addEventListener('click', function (e) {
    if (chatWindow.hidden) return;
    if (e.target && launcher.contains(e.target)) return;
    if (e.target && chatWindow.contains(e.target)) return;
    chatWindow.hidden = true;
    launcher.setAttribute('aria-expanded', 'false');
  });

  function syncLang() {
    var l = currentLang();
    if (l === lang) return;
    lang = l;
    launcher.setAttribute('aria-label', LABELS[lang] || LABELS.en);
    // Live-update the assistant without reloading once the iframe is loaded.
    if (frameLoaded) postLang(lang);
    else frame.src = srcFor(lang);
  }

  // The inline script's applyLang() runs on .lang button clicks before this bubble handler.
  document.addEventListener('click', function (e) {
    if (e.target && e.target.closest && e.target.closest('.lang button')) syncLang();
  });
  if (window.MutationObserver) {
    new MutationObserver(syncLang).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['lang']
    });
  }
})();
