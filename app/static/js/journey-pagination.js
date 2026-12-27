(() => {
  const px = value => parseFloat(value) || 0;

  for (const firstPage of document.querySelectorAll('.pv-pages > #chapter-03')) {
    const firstYears = firstPage.querySelector('.pv-journey__years');
    if (!firstYears) continue;

    const stack = firstPage.parentElement;
    const title = firstPage.querySelector('.pv-paper__title');
    const extras = Array.from(firstPage.querySelectorAll('[data-chapter-materials], [data-paper-note]'));
    // 成績單掃描圖接在最後一個年級後面，和年級一起分頁；圖載入後高度改變會重新分頁
    const years = [...firstYears.children, ...firstPage.querySelectorAll('[data-transcript-scans]')];
    const sheets = [{ paper: firstPage, content: firstYears }];
    const outline = stack.closest('.bio-paper-workspace, .teacher-portfolio-layout')
      ?.querySelector('#bio-outline, #teacher-portfolio-outline');

    function newSheet(number) {
      const paper = firstPage.cloneNode(false);
      paper.id = `journey-03-${number}`;
      const heading = title.cloneNode(true);
      heading.id = `pv-journey-title-${number}`;
      paper.setAttribute('aria-labelledby', heading.id);
      const content = firstYears.cloneNode(false);
      paper.append(heading, content);
      return { paper, content };
    }

    function updateOutline() {
      const pages = Array.from(stack.querySelectorAll(':scope > .pv-paper'));
      for (const link of outline?.querySelectorAll('a[href^="#chapter-"]') || []) {
        const index = pages.findIndex(page => '#' + page.id === link.getAttribute('href'));
        const label = link.querySelector('small');
        if (index < 0 || !label) continue;
        const text = `第 ${index + 1} 頁`;
        if (label.textContent !== text) label.textContent = text;
      }
      // 紙上目錄頁的頁碼跟著實際分頁改（2026-12-27：和左邊目錄同一個算法，兩邊才不會不一樣）
      for (const link of stack.querySelectorAll('.pv-toc__link[href^="#chapter-"]')) {
        const index = pages.findIndex(page => '#' + page.id === link.getAttribute('href'));
        const number = link.querySelector('.pv-toc__page');
        if (index >= 0 && number && number.textContent !== String(index + 1)) number.textContent = String(index + 1);
      }
    }

    function paginate() {
      if (!firstPage.offsetWidth) return;
      const page = firstPage.getBoundingClientRect();
      const style = getComputedStyle(firstPage);
      const pageHeight = px(style.minHeight);
      if (!pageHeight) return;
      const zoom = page.width / firstPage.offsetWidth;
      const start = (firstYears.getBoundingClientRect().top - page.top) / zoom;
      const capacity = pageHeight - start - px(style.paddingBottom) - px(style.borderBottomWidth);
      const gap = px(getComputedStyle(firstYears).rowGap);
      const extraSpace = extras.reduce((space, extra) => {
        if (!extra.offsetHeight) return space;
        return space + extra.offsetHeight + px(getComputedStyle(extra).marginTop) + px(style.rowGap);
      }, 0);

      const groups = [[]];
      let room = capacity - extraSpace;
      for (const year of years) {
        let group = groups.at(-1);
        const height = year.getBoundingClientRect().height / zoom;
        if (group.length && height + gap > room + 1) {
          groups.push(group = []);
          room = capacity;
        }
        room -= height + (group.length ? gap : 0);
        group.push(year);
      }

      groups.forEach((group, index) => {
        if (!sheets[index]) {
          sheets[index] = newSheet(index + 1);
          sheets[index - 1].paper.after(sheets[index].paper);
        }
        const { content } = sheets[index];
        if (content.children.length !== group.length || group.some((year, i) => content.children[i] !== year)) {
          content.replaceChildren(...group);
        }
      });
      for (const sheet of sheets.splice(groups.length)) sheet.paper.remove();
      updateOutline();
    }

    let pending;
    function schedule() {
      if (pending) return;
      pending = requestAnimationFrame(() => {
        pending = undefined;
        paginate();
      });
    }

    if ('ResizeObserver' in window) {
      const observer = new ResizeObserver(schedule);
      [firstYears, title, ...years, ...extras].forEach(element => observer.observe(element));
    }
    new MutationObserver(schedule).observe(stack, { attributes: true, attributeFilter: ['data-package-layout'] });
    window.addEventListener('resize', schedule);
    window.addEventListener('beforeprint', paginate);
    window.addEventListener('afterprint', schedule);
    schedule();
  }
})();
