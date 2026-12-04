document.querySelectorAll('.shot').forEach(shot => {
  const open = () => {
    if (document.querySelector('.modal')) return;
    const modal = document.createElement('div');
    modal.className = 'modal';
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');
    modal.setAttribute('aria-label', 'Enlarged annotated screenshot');
    const close = document.createElement('button');
    close.className = 'modal-close';
    close.type = 'button';
    close.textContent = 'Close screenshot';
    const previousOverflow = document.body.style.overflow;
    const dismiss = () => {
      modal.remove();
      document.removeEventListener('keydown', keydown);
      document.body.style.overflow = previousOverflow;
      shot.focus();
    };
    const keydown = event => {
      if (event.key === 'Escape') dismiss();
      if (event.key === 'Tab') { event.preventDefault(); close.focus(); }
    };
    const enlarged = shot.cloneNode(true);
    enlarged.removeAttribute('role');
    enlarged.removeAttribute('tabindex');
    enlarged.removeAttribute('aria-label');
    close.addEventListener('click', dismiss);
    modal.addEventListener('click', event => { if (event.target === modal) dismiss(); });
    modal.append(close, enlarged);
    document.body.append(modal);
    document.body.style.overflow = 'hidden';
    close.focus();
    document.addEventListener('keydown', keydown);
  };
  shot.addEventListener('click', open);
  shot.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); open(); }
  });
});
document.querySelectorAll('[data-print]').forEach(button => {
  button.addEventListener('click', () => window.print());
});
