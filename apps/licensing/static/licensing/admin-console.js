(() => {
  const root = document.documentElement;
  const preference = window.matchMedia('(prefers-color-scheme: dark)');
  const syncTheme = () => {
    root.dataset.consoleTheme = root.dataset.theme === 'dark' || (root.dataset.theme === 'auto' && preference.matches) ? 'dark' : 'light';
  };
  syncTheme();
  new MutationObserver(syncTheme).observe(root, {attributes:true,attributeFilter:['data-theme']});
  preference.addEventListener('change', syncTheme);
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') document.querySelectorAll('.console-save-options[open]').forEach(menu => {menu.open=false;});
  });
  const openButton = document.querySelector('[data-console-open]');
  const sidebar = document.getElementById('nav-sidebar');
  const backdrop = document.querySelector('.console-backdrop');
  if (!openButton || !sidebar || !backdrop) return;
  const closeButton = sidebar.querySelector('[data-console-close]');
  const setOpen = open => {
    document.body.classList.toggle('console-nav-open', open);
    openButton.setAttribute('aria-expanded', String(open));
    backdrop.hidden = !open;
    if (open) closeButton?.focus();
    else openButton.focus();
  };
  openButton.addEventListener('click', () => setOpen(!document.body.classList.contains('console-nav-open')));
  document.querySelectorAll('[data-console-close]').forEach(button => button.addEventListener('click', () => setOpen(false)));
  document.addEventListener('keydown', event => {
    if (!document.body.classList.contains('console-nav-open')) return;
    if (event.key === 'Escape') { setOpen(false); return; }
    if (event.key !== 'Tab') return;
    const focusable = [...sidebar.querySelectorAll('a[href],button:not([disabled])')];
    const first = focusable[0], last = focusable.at(-1);
    if (event.shiftKey && document.activeElement === first) {event.preventDefault();last.focus();}
    if (!event.shiftKey && document.activeElement === last) {event.preventDefault();first.focus();}
  });
  window.matchMedia('(min-width:901px)').addEventListener('change', event => {
    if (event.matches) {document.body.classList.remove('console-nav-open');backdrop.hidden=true;openButton.setAttribute('aria-expanded','false');}
  });
})();
