/* Floating AI assistant toggle, language sync, and Summary Why-link bridge for the static Optimal Nutrition UI. */
(function () {
  var LANGS = ['ca', 'es', 'en'];
  var LABELS = { ca: "Assistent d'IA", es: 'Asistente de IA', en: 'AI Assistant' };
  var LANG_MESSAGE_TYPE = 'nutrition-lang';
  var ASK_MESSAGE_TYPE = 'nutrition-ask';
  var READY_MESSAGE_TYPE = 'nutrition-widget-ready';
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
        frame.contentWindow.postMessage({ type: LANG_MESSAGE_TYPE, lang: l }, window.location.origin);
      }
    } catch (e) {}
  }

  var lang = currentLang();
  var frameLoaded = false;
  var widgetReady = false;
  var questionQueue = [];
  launcher.setAttribute('aria-label', LABELS[lang] || LABELS.en);
  if (frame.getAttribute('src') !== srcFor(lang)) frame.src = srcFor(lang);

  frame.addEventListener('load', function () {
    frameLoaded = true;
    postLang(lang);
  });

  function setChatOpen(open) {
    chatWindow.hidden = !open;
    launcher.setAttribute('aria-expanded', String(open));
  }

  function flushQuestionQueue() {
    if (!widgetReady || !frame.contentWindow || !questionQueue.length) return;
    var batch = questionQueue.slice();
    questionQueue.length = 0;
    for (var i = 0; i < batch.length; i++) {
      try {
        frame.contentWindow.postMessage(
          {
            type: ASK_MESSAGE_TYPE,
            question: batch[i].question,
            lang: batch[i].lang
          },
          window.location.origin
        );
      } catch (e) {}
    }
  }

  // Text of the bullet immediately to the left of the Why label, without the Why button or chips.
  // Keeps the statement's original trailing punctuation (e.g. the period before the arrow).
  function statementForWhyButton(btn) {
    var p = btn.closest ? btn.closest('p') : null;
    if (!p) return '';
    var clone = p.cloneNode(true);
    var remove = clone.querySelectorAll('.why-btn, .chip');
    for (var i = 0; i < remove.length; i++) {
      if (remove[i].parentNode) remove[i].parentNode.removeChild(remove[i]);
    }
    var text = (clone.textContent || '').replace(/\s+/g, ' ').trim();
    text = text.replace(/\s*→$/, '').trim();
    return text;
  }

  // Find the section title from the containing <details class="sec"> summary.
  function sectionTitleFor(btn) {
    var sec = btn.closest ? btn.closest('.sec') : null;
    if (!sec) return '';
    var summary = sec.querySelector('summary .ttl, summary [data-i]');
    if (!summary) return '';
    var t = (summary.textContent || '').trim();
    // Remove leading "N. " if present (e.g., "2. Avoid...")
    return t.replace(/^\d+\.\s*/, '');
  }

  // Find the nearest preceding h2/h3 (subtitle) within the same section.
  function subtitleFor(btn) {
    var sec = btn.closest ? btn.closest('.sec') : null;
    if (!sec) return '';
    var container = btn.closest('.sec-body');
    if (!container) return '';
    var elements = Array.from(container.querySelectorAll('h2, h3, p, li'));
    var idx = elements.findIndex(function(el) { return el.contains(btn); });
    if (idx === -1) return '';
    for (var i = idx - 1; i >= 0; i--) {
      if (elements[i].tagName === 'H2' || elements[i].tagName === 'H3') {
        var t = (elements[i].textContent || '').trim();
        return t;
      }
    }
    return '';
  }

  // Find the first sentence with "→" prefix in the current subsection (after the last h2/h3).
  function firstArrowSentenceFor(btn, lang) {
    var sec = btn.closest ? btn.closest('.sec') : null;
    if (!sec) return '';
    var container = btn.closest('.sec-body');
    if (!container) return '';
    var elements = Array.from(container.querySelectorAll('h2, h3, p, li'));
    var idx = elements.findIndex(function(el) { return el.contains(btn); });
    if (idx === -1) return '';
    // Find the last h2/h3 before this element (subsection start)
    var subStart = 0;
    for (var i = idx - 1; i >= 0; i--) {
      if (elements[i].tagName === 'H2' || elements[i].tagName === 'H3') {
        subStart = i + 1;
        break;
      }
    }
    // Scan forward from subsection start for first element with "→" prefix
    for (var i = subStart; i <= idx; i++) {
      var el = elements[i];
      var text = (el.textContent || '').trim();
      // Match sentences starting with → (arrow prefix)
      var match = text.match(/→\s*([^.!?]+[.!?]?)/);
      if (match) {
        // Return the full arrow sentence including the arrow
        return '→ ' + match[1].trim();
      }
    }
    return '';
  }

  function buildWhyQuestion(statement, l) {
    var s = (statement || '').trim();
    if (!s) return '';
    if (l === 'es') return s + ' → ¿Por qué?';
    if (l === 'en') return s + ' → Why?';
    return s + ' → Perquè?';
  }

  function buildFullWhyQuestion(btn, l) {
    var statement = statementForWhyButton(btn);
    if (!statement) return '';

    var sectionTitle = sectionTitleFor(btn);
    var subtitle = subtitleFor(btn);
    var arrowSentence = firstArrowSentenceFor(btn, l);

    var prefix = '';
    if (sectionTitle) {
      prefix += sectionTitle;
      if (subtitle) {
        prefix += '. ' + subtitle;
        if (arrowSentence) {
          prefix += ', ';
        } else {
          prefix += '. ';
        }
      } else {
        prefix += '. ';
      }
    } else if (subtitle) {
      prefix += subtitle;
      if (arrowSentence) {
        prefix += ', ';
      } else {
        prefix += '. ';
      }
    }
    if (arrowSentence) {
      // Avoid double period if arrowSentence already ends with punctuation
      var trimmed = arrowSentence.trim();
      if (trimmed.match(/[.!?]$/)) {
        prefix += trimmed + ' ';
      } else {
        prefix += trimmed + '. ';
      }
    }

    var baseQuestion = buildWhyQuestion(statement, l);
    return prefix + baseQuestion;
  }

  launcher.addEventListener('click', function (e) {
    e.stopPropagation();
    setChatOpen(chatWindow.hidden);
  });

  // Clicking anywhere outside the chat window (and not on the launcher or a Why link)
  // closes/minimizes it the same way as tapping the robot button again.
  document.addEventListener('click', function (e) {
    if (chatWindow.hidden) return;
    if (e.target && launcher.contains(e.target)) return;
    if (e.target && chatWindow.contains(e.target)) return;
    if (e.target && e.target.closest && e.target.closest('.why-btn')) return;
    setChatOpen(false);
  });

  // Clicking a Summary Why link opens the AI assistant and asks why the preceding statement is true.
  document.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest ? e.target.closest('.why-btn') : null;
    if (!btn) return;
    e.preventDefault();
    var l = currentLang();
    var question = buildFullWhyQuestion(btn, l);
    if (!question) return;
    lang = l;
    launcher.setAttribute('aria-label', LABELS[lang] || LABELS.en);
    setChatOpen(true);
    questionQueue.push({ question: question, lang: l });
    if (widgetReady) postLang(l);
    flushQuestionQueue();
  });

  window.addEventListener('message', function (e) {
    if (e.origin !== window.location.origin || !e.data) return;
    if (!frame.contentWindow || e.source !== frame.contentWindow) return;
    if (e.data.type === READY_MESSAGE_TYPE) {
      widgetReady = true;
      postLang(lang);
      flushQuestionQueue();
    }
  });

  function syncLang() {
    var l = currentLang();
    if (l === lang) return;
    lang = l;
    launcher.setAttribute('aria-label', LABELS[lang] || LABELS.en);
    // Live-update the assistant without reloading once the iframe is loaded.
    if (frameLoaded) postLang(lang);
    else {
      widgetReady = false;
      frame.src = srcFor(lang);
    }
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
