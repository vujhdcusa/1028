(() => {
  document.querySelectorAll('[data-chapter-materials]').forEach(section => {
    document.getElementById('chapter-' + section.dataset.chapterMaterials)?.append(section);
  });
  const back = document.querySelector('[data-portfolio-back]');
  if (!back) return;
  const original = back.href;
  function update() {
    const visible = Array.from(document.querySelectorAll('.pv-paper[id]')).find(paper => {
      const rect = paper.getBoundingClientRect();
      return rect.bottom > 140 && rect.top < innerHeight;
    });
    const target = document.getElementById(location.hash.slice(1));
    back.href = original + (visible ? '#' + visible.id : (target ? location.hash : ''));
  }
  back.addEventListener('click', update);
})();
