(() => {
  const bar = document.querySelector('[data-bio-format-bar]');
  const form = document.getElementById('bio-draft-form');
  if (!bar || !form) return;

  const workspace = bar.closest('.bio-paper-workspace');
  const toggle = workspace.querySelector('[data-bio-format-toggle]');
  const picker = bar.querySelector('[data-bio-edit-paragraph]');
  const paragraphTools = bar.querySelector('[data-bio-paragraph-tools]');
  const insertPhoto = bar.querySelector('[data-bio-insert-photo]');
  const photoDestination = bar.querySelector('[data-bio-photo-destination]');
  const notes = new Map([...workspace.querySelectorAll('[data-paper-note]')].map(note => [
    note.dataset.paperNote, note,
  ]));
  const credentialTools = bar.querySelector('[data-bio-credential-tools]');
  const credentialPicker = bar.querySelector('[data-bio-photo-credential]');
  const credentialBoxes = new Map([...workspace.querySelectorAll('[data-credential-photo]')].map(box => [
    box.dataset.credentialPhoto, box,
  ]));
  credentialPicker.add(new Option('選擇證照', ''));
  for (const [id, box] of credentialBoxes) credentialPicker.add(new Option(box.dataset.credentialTitle, id));
  const selections = new Map();
  let currentKey;
  const status = bar.querySelector('[data-bio-format-status]');
  const saveStatus = workspace.querySelector('[data-inline-status]');
  const toggles = [...bar.querySelectorAll('[data-bio-format]')];
  const choices = [...bar.querySelectorAll('[data-bio-format-value]')];
  const paragraphs = new Map();

  for (const preview of workspace.querySelectorAll('[data-inline-paragraph]')) {
    const index = preview.dataset.inlineParagraph;
    const field = workspace.querySelector(`[data-paper-paragraph-index="${index}"]`);
    const source = form.elements.namedItem(`paragraph_${index}`);
    const input = form.elements.namedItem(`paragraph_${index}_format`);
    const photos = preview.parentElement.querySelector('[data-paragraph-photos]');
    const gallery = source?.closest('.bio-paper-para')?.querySelector('[data-image-box]');
    if (!field || !source || !input || !gallery || !photos) continue;
    const label = source.getAttribute('aria-label') || `第 ${Number(index) + 1} 段`;
    const key = preview.closest('.pv-plan') ? '05' : '04';
    const positionInput = gallery.querySelector('[data-image-positions]');
    const edit = document.createElement('button');
    edit.type = 'button';
    edit.className = 'button button--line pv-edit-placed-text';
    edit.textContent = '編輯文字／選擇插圖位置';
    edit.hidden = true;
    photos.after(edit);
    const item = {key, label, preview, field, input, photos, gallery, positionInput, source, edit, text: source.value};
    edit.addEventListener('click', () => {
      field.hidden = false;
      field.focus();
    });
    field.addEventListener('focus', () => { item.caret = field.selectionStart; });
    field.addEventListener('blur', () => {
      item.caret = field.selectionStart;
      field.hidden = !edit.hidden;
    });
    paragraphs.set(index, item);
  }
  if (!notes.size && !paragraphs.size) return;
  toggle.hidden = false;
  function setExpanded(expanded) {
    bar.hidden = !expanded;
    toggle.setAttribute('aria-expanded', String(expanded));
  }
  toggle.addEventListener('click', () => {
    const opening = bar.hidden;
    if (opening && (currentKey === 'cover' || currentKey === 'toc') && paragraphs.size) {
      workspace.querySelector('#bio-outline a[href="#chapter-04"]')?.click();
      showPaper('04');
    }
    setExpanded(opening);
  });
  bar.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    event.stopPropagation();
    setExpanded(false);
    toggle.focus();
  });

  const keys = ['bold', 'italic', 'underline', 'align', 'size'];
  function renderFormat(item) {
    const format = JSON.parse(item.input.value);
    for (const target of [item.preview, item.field]) {
      for (const key of keys) {
        const attribute = `data-bio-format-${key}`;
        if (format[key]) target.setAttribute(attribute, format[key]);
        else target.removeAttribute(attribute);
      }
      if (format.size) target.style.setProperty('--bio-format-size', `${format.size}pt`);
      else target.style.removeProperty('--bio-format-size');
    }
    return format;
  }

  function photoInput() {
    const gallery = currentKey === '06'
      ? credentialBoxes.get(credentialPicker.value)
      : paragraphs.get(picker.value)?.gallery || notes.get(currentKey);
    return gallery?.querySelector('[data-image-file]');
  }

  function updateControls() {
    const paragraph = paragraphs.get(picker.value);
    const note = notes.get(currentKey);
    const title = note?.dataset.paperNoteTitle;
    const destination = currentKey === '06' ? credentialBoxes.get(credentialPicker.value)?.dataset.credentialTitle : title;
    const allowed = currentKey !== 'cover' && currentKey !== 'toc';
    insertPhoto.hidden = !allowed;
    insertPhoto.disabled = !photoInput();
    photoDestination.textContent = !allowed ? '' : paragraph
      ? '插入至 ' + title + ' · ' + paragraph.label
      : destination ? '插入至 ' + destination : '請先選擇證照';
    if (!paragraph) return;
    const format = renderFormat(paragraph);
    for (const button of toggles) button.setAttribute('aria-pressed', String(Boolean(format[button.dataset.bioFormat])));
    for (const select of choices) select.value = format[select.dataset.bioFormatValue] || '';
  }

  function markChanged(message) {
    status.textContent = message;
    if (saveStatus) saveStatus.textContent = '有未儲存的格式或照片';
  }

  function setFormat(key, value) {
    const item = paragraphs.get(picker.value);
    const format = JSON.parse(item.input.value);
    if ((format[key] || '') === (value || '')) return;
    if (value) format[key] = value;
    else delete format[key];
    item.input.value = JSON.stringify(format);
    item.input.dispatchEvent(new Event('change', {bubbles: true}));
    updateControls();
    renderPhotos(item);
    markChanged('段落格式已更新，請按「存成新版本」。');
  }

  function renderPhotos(item) {
    const positions = JSON.parse(item.positionInput.value);
    const figures = [...item.gallery.querySelectorAll('[data-image]')].map(source => {
      const figure = document.createElement('figure');
      const image = source.querySelector('img').cloneNode();
      image.alt = '段落照片';
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = '移除照片';
      remove.addEventListener('click', () => source.querySelector('[data-image-remove]').click());
      figure.append(image, remove);
      const id = source.querySelector('input[type="hidden"]').value;
      return {figure, offset: positions[id]};
    });
    const placed = figures.filter(item => Number.isInteger(item.offset)).sort((a, b) => a.offset - b.offset);
    const trailing = figures.filter(item => !Number.isInteger(item.offset)).map(item => item.figure);
    item.edit.hidden = !placed.length;
    item.preview.parentElement.classList.toggle('pv-has-placed-photos', !!placed.length);
    item.photos.classList.toggle('pv-placed-photo-flow', !!placed.length);
    item.field.hidden = !!placed.length && item.field !== document.activeElement;
    if (!placed.length) {
      item.photos.replaceChildren(...trailing);
      return;
    }
    const characters = [...item.source.value];
    let start = 0;
    const flow = [];
    const addText = end => {
      if (end <= start) return;
      const line = item.preview.cloneNode(false);
      line.classList.remove('pv-inline-print-text');
      line.removeAttribute('data-inline-paragraph');
      line.textContent = characters.slice(start, end).join('');
      flow.push(line);
      start = end;
    };
    for (const entry of placed) {
      addText(entry.offset);
      flow.push(entry.figure);
    }
    addText(characters.length);
    item.photos.replaceChildren(...flow, ...trailing);
  }

  function showPaper(key) {
    if (key === currentKey) return;
    currentKey = key;
    const options = [];
    for (const [index, paragraph] of paragraphs) {
      if (paragraph.key === key) options.push(new Option(paragraph.label, index));
    }
    picker.replaceChildren(...options);
    if (selections.has(key)) picker.value = selections.get(key);
    paragraphTools.hidden = !options.length;
    credentialTools.hidden = key !== '06' || !credentialBoxes.size;
    status.textContent = '';
    updateControls();
  }

  function showOutlinePaper(anchor) {
    const paper = anchor && workspace.querySelector(anchor)?.closest('.pv-paper');
    const paragraph = paper?.querySelector('[data-inline-paragraph]');
    showPaper(paragraphs.get(paragraph?.dataset.inlineParagraph)?.key
      || paper?.querySelector('[data-paper-note]')?.dataset.paperNote || 'cover');
  }

  paragraphs.forEach(item => { renderFormat(item); renderPhotos(item); });
  showOutlinePaper(workspace.querySelector('#bio-outline [aria-current="location"]')?.hash);
  workspace.addEventListener('bio:active-paper', event => showOutlinePaper(event.detail));
  workspace.addEventListener('focusin', event => {
    const index = event.target.dataset.paperParagraphIndex;
    const paragraph = paragraphs.get(index);
    if (!paragraph) return;
    selections.set(paragraph.key, index);
    showPaper(paragraph.key);
    picker.value = index;
    updateControls();
  });
  picker.addEventListener('change', () => {
    selections.set(currentKey, picker.value);
    updateControls();
    paragraphs.get(picker.value).field.scrollIntoView({block: 'nearest'});
  });
  for (const button of toggles) {
    button.addEventListener('click', () => setFormat(button.dataset.bioFormat, button.getAttribute('aria-pressed') !== 'true'));
  }
  for (const select of choices) {
    select.addEventListener('change', () => {
      const key = select.dataset.bioFormatValue;
      if (key === 'size') return;
      setFormat(key, select.value);
    });
  }
  const size = bar.querySelector('[data-bio-format-value="size"]');
  function applySize(showError) {
    if (!size.validity.valid) {
      if (showError) {
        updateControls();
        status.textContent = '請輸入 8 到 72 點的字級，可用半點，例如 15.5。';
      }
      return;
    }
    setFormat('size', size.value === '' ? '' : size.valueAsNumber);
  }
  size.addEventListener('input', () => applySize(false));
  size.addEventListener('blur', () => applySize(true));
  size.addEventListener('keydown', event => {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    event.currentTarget.blur();
  });
  credentialPicker.addEventListener('change', updateControls);
  insertPhoto.addEventListener('click', () => {
    const item = paragraphs.get(picker.value);
    if (item?.key === '04' && item.caret !== undefined) {
      item.gallery.dataset.insertOffset = [...item.field.value.slice(0, item.caret)].length;
    }
    photoInput()?.click();
  });
  form.addEventListener('input', event => {
    const item = paragraphs.get(event.target.dataset.paraIdx);
    if (!item) return;
    const before = [...item.text];
    const after = [...item.source.value];
    if (item.text === item.source.value) return;
    item.text = item.source.value;
    const positions = JSON.parse(item.positionInput.value);
    if (!Object.keys(positions).length) return;
    let start = 0;
    let oldEnd = before.length;
    let newEnd = after.length;
    while (start < Math.min(oldEnd, newEnd) && before[start] === after[start]) start++;
    while (oldEnd > start && newEnd > start && before[oldEnd - 1] === after[newEnd - 1]) {
      oldEnd--;
      newEnd--;
    }
    for (const id of Object.keys(positions)) {
      if (positions[id] >= start) positions[id] = newEnd + Math.max(0, positions[id] - oldEnd);
    }
    item.positionInput.value = JSON.stringify(positions);
    renderPhotos(item);
  });
  workspace.addEventListener('bio:paper-note-photo', event => {
    const note = event.target.closest('[data-paper-note]');
    const credential = event.target.closest('[data-credential-photo]');
    if ((credential ? '06' : note?.dataset.paperNote) !== currentKey) return;
    status.textContent = event.detail;
    if (event.detail.startsWith('照片已加入')) {
      if (note && !event.target.hasAttribute('data-review-photo-gallery')) note.querySelector('details').open = true;
      (credential || note).scrollIntoView({block: 'nearest'});
    }
  });
  form.addEventListener('bio:paragraph-photo', event => {
    const {index, text, changed} = event.detail;
    const item = paragraphs.get(index);
    if (!item) return;
    if (changed) {
      if (text.startsWith('照片已加入') && item.field === document.activeElement) item.field.blur();
      renderPhotos(item);
      form.dispatchEvent(new Event('change', {bubbles: true}));
      if (item.key === currentKey) markChanged(text);
      else if (saveStatus) saveStatus.textContent = '有未儲存的格式或照片';
    } else if (item.key === currentKey) {
      status.textContent = text;
    }
  });
})();
