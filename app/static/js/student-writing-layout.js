(() => {
  const jump = document.querySelector('[data-writing-jump]');
  if (!jump) return;
  const select = jump.querySelector('select');
  const paragraphs = document.getElementById('bio-paragraphs-container');

  if (paragraphs) {
    function show(index) {
      Array.from(paragraphs.children).forEach((section, position) => {
        section.hidden = position !== index;
      });
      select.value = String(index);
    }

    function sync(selectLast = false) {
      const active = select.selectedIndex;
      select.replaceChildren();
      Array.from(paragraphs.children).forEach((section, index) => {
        const title = section.querySelector('.bio-para-title');
        select.add(new Option(title?.textContent.trim() || ('第 ' + (index + 1) + ' 段'), index));
      });
      jump.hidden = !select.options.length;
      if (!jump.hidden) show(selectLast ? select.options.length - 1 : Math.max(0, active));
    }

    select.addEventListener('change', () => show(select.selectedIndex));
    function showLinkedParagraph() {
      const index = Array.from(paragraphs.children).findIndex(section => '#' + section.id === location.hash);
      if (index < 0) return;
      show(index);
      paragraphs.children[index].scrollIntoView({block: 'start'});
    }

    sync();
    showLinkedParagraph();
    window.addEventListener('hashchange', showLinkedParagraph);
    new MutationObserver(records => {
      sync(records.some(record => record.addedNodes.length));
    }).observe(paragraphs, {childList: true});
    return;
  }

  const pages = Array.from(document.querySelectorAll('.rz-page[data-focus-page]'));
  const labels = ['封面', '履歷表', '自傳', '成績單', '證照', '競賽', '缺曠紀錄'];
  const placeholder = select.options[0];
  pages.forEach((page, index) => {
    const option = new Option(labels[index] || page.getAttribute('aria-label'), index);
    select.add(option);
  });
  select.addEventListener('change', () => {
    const page = pages[Number(select.value)];
    if (!page || select.selectedOptions[0] === placeholder) return;
    page.scrollIntoView({block: 'start'});
    select.selectedIndex = 0;
  });
  jump.hidden = !pages.length;
})();
