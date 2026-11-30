(() => {
  const picker = document.querySelector('[data-autobiography-layout-picker]');
  if (!picker) return;

  const layoutInputs = [...document.querySelectorAll('input[name="autobiography_layout"]')];
  const buttons = document.querySelectorAll('[data-autobiography-layout-open]');
  const draftLayout = document.querySelector('#bio-draft-form input[name="autobiography_layout"]');
  const savedLayout = draftLayout?.value;
  const feedback = document.createElement('output');
  feedback.className = 'bio-layout-feedback';
  feedback.setAttribute('role', 'status');
  feedback.hidden = true;
  picker.after(feedback);
  let hideFeedback;
  let activeLayout = layoutInputs[0]?.value || document.querySelector('[data-package-layout]')?.dataset.packageLayout || 'classic';

  buttons.forEach(button => button.addEventListener('click', () => {
    const matching = [...picker.querySelectorAll('input[name="layout_choice"]')]
      .find(input => input.value === activeLayout);
    if (matching) matching.checked = true;
    picker.showModal();
  }));

  picker.addEventListener('submit', event => {
    const selected = picker.querySelector('input[name="layout_choice"]:checked');
    if (event.submitter?.value !== 'apply' || !selected) return;
    const packages = [...document.querySelectorAll('[data-package-layout]')];

    if (selected.value !== activeLayout) {
      activeLayout = selected.value;
      const sample = selected.closest('label').querySelector('[data-layout-sample]');
      packages.forEach(documentPages => {
        documentPages.dataset.packageLayout = activeLayout;
        for (const attribute of ['data-layout-motif', 'data-layout-body', 'data-layout-interior']) {
          const value = sample.getAttribute(attribute);
          if (value === null) documentPages.removeAttribute(attribute);
          else documentPages.setAttribute(attribute, value);
        }
        for (const color of ['band', 'band-ink', 'accent', 'panel', 'line']) {
          const property = '--package-' + color;
          const value = sample.style.getPropertyValue(property);
          if (value) documentPages.style.setProperty(property, value);
          else documentPages.style.removeProperty(property);
        }
      });
      document.querySelectorAll('[data-autobiography-layout]').forEach(paper => {
        paper.dataset.autobiographyLayout = activeLayout;
      });
      layoutInputs.forEach(input => {
        input.value = activeLayout;
        input.dispatchEvent(new Event('change', { bubbles: true }));
      });
    }

    const name = selected.closest('label').querySelector('strong').textContent;
    const needsSave = draftLayout && activeLayout !== savedLayout;
    const status = document.querySelector('[data-inline-status]');
    if (status && needsSave) status.textContent = '版型已預覽，請儲存備審';
    if (status && !needsSave && status.textContent === '版型已預覽，請儲存備審') status.textContent = '';
    const note = needsSave ? '按「存成新版本」儲存。' : '';
    feedback.hidden = false;
    feedback.textContent = `整份備審已套用「${name}」。${note}`;
    clearTimeout(hideFeedback);
    hideFeedback = setTimeout(() => { feedback.hidden = true; }, 6000);

    requestAnimationFrame(() => {
      const paper = packages[0]?.querySelector('.pv-toc');
      if (!paper) return;
      const stage = paper.closest('[data-a4-stage]');
      if (stage && stage.scrollHeight > stage.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(stage).overflowY)) {
        const offset = paper.getBoundingClientRect().top - stage.getBoundingClientRect().top;
        stage.scrollTo({ top: stage.scrollTop + offset - 8, behavior: 'instant' });
      } else {
        paper.scrollIntoView({ block: 'start', behavior: 'instant' });
      }
    });
  });
})();
