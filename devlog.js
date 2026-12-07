// Cat’s Corner – Devlog: project filters on the front page (#waymark etc.) and Copy buttons on code blocks.
(function () {
  // ---- Filters ----
  const filters = Array.from(document.querySelectorAll('.filter'));
  const items = Array.from(document.querySelectorAll('[data-tag]'));
  const empty = document.getElementById('dl-empty');

  function show(tag) {
    if (!filters.some((f) => f.dataset.filter === tag)) tag = 'all';
    filters.forEach((f) => f.setAttribute('aria-pressed', f.dataset.filter === tag ? 'true' : 'false'));
    let shown = 0;
    items.forEach((it) => {
      const on = tag === 'all' || it.dataset.tag === tag;
      it.hidden = !on;
      if (on) shown++;
    });
    if (empty) empty.hidden = shown > 0;
  }

  if (filters.length) {
    filters.forEach((f) => f.addEventListener('click', () => {
      const tag = f.dataset.filter;
      history.replaceState(null, '', tag === 'all' ? location.pathname : '#' + tag);
      show(tag);
    }));
    window.addEventListener('hashchange', () => show(location.hash.slice(1)));
    show(location.hash.slice(1) || 'all');
  }

  // ---- Copy buttons ----
  document.querySelectorAll('.prose pre').forEach((pre) => {
    const wrap = document.createElement('div');
    wrap.className = 'code';
    pre.parentNode.insertBefore(wrap, pre);
    wrap.appendChild(pre);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'copy-btn';
    btn.textContent = 'Copy';
    btn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(pre.innerText);
        btn.textContent = 'Copied';
      } catch (e) {
        btn.textContent = 'Select it to copy';
      }
      setTimeout(() => { btn.textContent = 'Copy'; }, 1800);
    });
    wrap.appendChild(btn);
  });
})();
