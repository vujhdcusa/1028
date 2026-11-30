(() => {
  const outline = document.getElementById('teacher-portfolio-outline');
  const toggle = document.querySelector('[data-teacher-outline-toggle]');
  if (!outline || !toggle) return;
  const links = Array.from(outline.querySelectorAll('a[href^="#"]'));
  const paper = document.querySelector('.teacher-portfolio-paper');
  const workspace = paper?.closest('.teacher-portfolio-layout');
  const fullscreen = workspace?.querySelector('[data-teacher-fullscreen]');
  if (fullscreen && document.fullscreenEnabled && workspace.requestFullscreen) {
    fullscreen.hidden = false;
    fullscreen.addEventListener('click', async () => {
      try {
        if (document.fullscreenElement === workspace) await document.exitFullscreen();
        else await workspace.requestFullscreen();
      } catch {
        fullscreen.focus();
      }
    });
    document.addEventListener('fullscreenchange', () => {
      fullscreen.textContent = document.fullscreenElement === workspace ? '離開全螢幕' : '全螢幕';
    });
  }
  outline.addEventListener('click', event => {
    const link = event.target.closest('a[href^="#"]');
    const target = link && document.getElementById(link.hash.slice(1));
    if (!target || !paper?.contains(target) || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    paper.scrollTop += target.getBoundingClientRect().top - paper.getBoundingClientRect().top - 12;
    history.replaceState(history.state, '', link.hash);
    highlight();
  });
  function toggleOutline() {
    outline.hidden = !outline.hidden;
    toggle.setAttribute('aria-expanded', String(!outline.hidden));
    const label = outline.hidden ? '展開目錄' : '收合目錄';
    toggle.setAttribute('aria-label', label);
    toggle.title = label;
    if (outline.hidden && outline.contains(document.activeElement)) toggle.focus();
  }
  let drag = null;
  let dragged = false;
  function resizeOutline(width) {
    const limit = Math.min(440, workspace.clientWidth * 0.45);
    workspace.style.setProperty('--teacher-outline-width', `${Math.round(Math.max(150, Math.min(limit, width)))}px`);
  }
  toggle.addEventListener('pointerdown', event => {
    dragged = false;
    if (outline.hidden || event.button !== 0 || !matchMedia('(min-width: 721px)').matches) return;
    drag = { id: event.pointerId, start: event.clientX, width: outline.offsetWidth };
    toggle.setPointerCapture(event.pointerId);
  });
  toggle.addEventListener('pointermove', event => {
    if (drag?.id !== event.pointerId) return;
    const delta = event.clientX - drag.start;
    if (!dragged && Math.abs(delta) < 5) return;
    dragged = true;
    resizeOutline(drag.width + delta);
  });
  toggle.addEventListener('lostpointercapture', () => { drag = null; });
  toggle.addEventListener('keydown', event => {
    if (outline.hidden || !matchMedia('(min-width: 721px)').matches) return;
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    resizeOutline(outline.offsetWidth + (event.key === 'ArrowLeft' ? -16 : 16));
  });
  toggle.addEventListener('click', () => {
    if (dragged) { dragged = false; return; }
    toggleOutline();
  });
  outline.querySelector('summary')?.addEventListener('click', event => {
    event.preventDefault();
    toggleOutline();
  });
  function highlight(current = links.find(link => link.hash === location.hash) || links[0]) {
    for (const link of links) {
      if (link === current) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    }
  }
  window.addEventListener('hashchange', () => highlight());
  let frame;
  paper?.addEventListener('scroll', () => {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = null;
      const line = paper.getBoundingClientRect().top + 32;
      let current = links[0];
      for (const link of links) {
        const target = document.getElementById(link.hash.slice(1));
        if (target && target.getBoundingClientRect().top <= line) current = link;
      }
      highlight(current);
    });
  }, { passive: true });
  highlight();
})();
