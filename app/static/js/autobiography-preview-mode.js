(() => {
  const panel = document.getElementById('bio-a4-panel');
  const page = panel?.querySelector('.bio-paper-workspace');
  const editor = document.getElementById('bio-editor');
  if (!panel || !page || !editor) return;
  const mobileTools = document.querySelector('.bio-mobile-bottom-bar');

  let activeField;
  const files = panel.querySelector('.bio-material-drawer');
  const filesToggle = panel.querySelector('.bio-a4-files');
  const stage = page.querySelector('[data-a4-stage]');
  const compact = matchMedia('(max-width: 999px)');
  const outline = page.querySelector('#bio-outline details');
  const materialStatus = panel.querySelector('[data-a4-material-status]');
  const side = files?.querySelector('[data-material-side]');
  const expand = files?.querySelector('[data-material-expand]');
  function chooseSide(left) {
    files.classList.toggle('is-left', left);
    side.title = left ? '移到右側' : '移到左側'; side.setAttribute('aria-label', side.title);
  }
  function showFiles(open) {
    if (open && compact.matches && outline) outline.open = false;
    files.hidden = !open;
    filesToggle.setAttribute('aria-expanded', String(open));
  }
  if (files && filesToggle && side && expand) {
    filesToggle.addEventListener('click', () => showFiles(files.hidden));
    try { chooseSide(localStorage.getItem('bio-material-side') === 'left'); } catch {}
    side.addEventListener('click', () => {
      const left = !files.classList.contains('is-left');
      chooseSide(left);
      try { localStorage.setItem('bio-material-side', left ? 'left' : 'right'); } catch {}
    });
    expand.addEventListener('click', () => {
      const large = files.classList.toggle('is-expanded');
      expand.setAttribute('aria-pressed', String(large));
      expand.title = large ? '縮回側欄' : '完整顯示'; expand.setAttribute('aria-label', expand.title);
    });
    function close() {
      showFiles(false);
      filesToggle.focus();
    }
    files.querySelector('[data-material-close]').addEventListener('click', close);
    files.addEventListener('error', event => {
      const image = event.target;
      if (!image.matches('[data-a4-file-thumbnail]')) return;
      image.hidden = true;
      image.nextElementSibling.hidden = false;
    }, true);
    document.addEventListener('keydown', event => {
      const focused = document.activeElement;
      if (event.key === 'Escape' && !panel.hidden && !files.hidden
          && (focused === filesToggle || files.contains(focused))) close();
    });
    files.addEventListener('dragstart', event => {
      const item = event.target.closest('[data-material-item]');
      if (!item) return;
      event.dataTransfer.setData('application/x-portfolio-material', item.querySelector('[data-a4-material]').dataset.a4Material);
      const chapterButton = item.querySelector('[data-chapter-add]');
      if (chapterButton) event.dataTransfer.setData('application/x-portfolio-chapter-key', chapterButton.dataset.chapterAdd);
      event.dataTransfer.effectAllowed = 'copy';
    });
  }
  function insertMaterial(field, text) {
    const start = field.selectionStart;
    const prefix = start && !/\s$/.test(field.value.slice(0, start)) ? '\n' : '';
    field.setRangeText(prefix + text, start, field.selectionEnd, 'end');
    field.dispatchEvent(new Event('input', {bubbles: true}));
    materialStatus.textContent = '已放進「' + field.getAttribute('aria-label') + '」，請儲存備審。';
  }
  files?.addEventListener('click', event => {
    const button = event.target.closest('[data-a4-material]');
    if (!button) return;
    if (!activeField?.isConnected) {
      materialStatus.textContent = '先在 A4 點選要放資料的自傳或讀書計畫段落。';
      return;
    }
    insertMaterial(activeField, button.dataset.a4Material);
  });

  const tools = page?.querySelector('[data-inline-writing]');
  const form = document.getElementById('bio-draft-form');
  if (!tools || !form || tools.dataset.draftId !== form.dataset.outputId) return;

  const status = tools.querySelector('[data-inline-status]');
  const save = tools.querySelector('[data-inline-save]');
  // 走查 P1-9（2026-11-25）：上方狀態列跟著工具列走。文字停 2 秒會自動儲存；素材、圖片、照片要按「儲存備審」
  const savebar = document.querySelector('.bio-savebar [data-unsaved-status]');
  let version = savebar ? savebar.textContent.split('·')[0].trim() : '';
  function showBar(text, dirty) {
    if (!savebar) return;
    savebar.textContent = version ? `${version} · ${text}` : text;
    savebar.parentElement.classList.toggle('alert', dirty);
    savebar.parentElement.classList.toggle('muted', !dirty);
  }
  if (status && savebar && /^第/.test(version)) {
    new MutationObserver(() => {
      const text = status.textContent.trim();
      if (/未儲存|請儲存/.test(text)) showBar(text, true);
    }).observe(status, { childList: true, characterData: true, subtree: true });
    document.addEventListener('bio:autosaved', event => {
      if (status.textContent.trim() !== '有未儲存的文字') return;  // 素材或圖片還沒存，維持提醒
      const message = (event.detail && event.detail.message) || '已自動儲存';
      if (event.detail && event.detail.version) version = `第 ${event.detail.version} 版`;
      status.textContent = message;
      showBar(message, false);
    });
  }
  const chapterSelect = files?.querySelector('[data-material-chapter]');
  const sections = new Map(Array.from(page.querySelectorAll('[data-chapter-materials]')).map(section => {
    const code = section.dataset.chapterMaterials;
    const paper = document.getElementById('chapter-' + code);
    if (paper) paper.append(section);
    return [code, section];
  }));
  const chapterButtons = new Map(Array.from(files?.querySelectorAll('[data-chapter-add]') || [])
    .map(button => [button.dataset.chapterAdd, button]));
  function addToChapter(code, key, imageUrl) {
    const section = sections.get(code);
    const button = chapterButtons.get(key);
    if (!section || (!button && !imageUrl)) return;
    if (Array.from(section.querySelectorAll('[data-material-key]')).some(row => row.dataset.materialKey === key)) {
      materialStatus.textContent = '這筆資料已在本章。';
      return;
    }
    const item = document.createElement('li');
    item.dataset.materialKey = key;
    const content = document.createElement(imageUrl ? 'img' : 'span');
    if (imageUrl) {
      content.src = imageUrl;
      content.alt = '佐證圖片';
      item.className = 'pv-paper-material-image';
    } else {
      content.textContent = button.dataset.materialText;
    }
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'button button--line';
    remove.dataset.removeChapterMaterial = '';
    remove.textContent = '從本章移除';
    item.append(content, remove);
    section.querySelector('ul').append(item);
    section.hidden = false;
    serializeMaterials();
    materialStatus.textContent = '已放入指定章節，請儲存備審。';
    status.textContent = '有未儲存的素材';
  }
  const chapterImageInputs = new Map(Array.from(page.querySelectorAll('[data-chapter-image-upload]'))
    .map(input => [input.dataset.chapterImageUpload, input]));
  const importedImages = new Map();
  const credentialFileTarget = files?.querySelector('[data-credential-file-target]');
  let credentialBox;
  function showSourceFiles() {
    showFiles(true);
    const list = files.querySelector('.bio-source-files');
    list.open = true;
    list.querySelector('summary').focus();
  }
  function showCredentialTarget() {
    const title = chapterSelect.value === '06' && credentialBox?.dataset.credentialTitle;
    credentialFileTarget.hidden = !title;
    credentialFileTarget.textContent = title ? '照片放入「' + title + '」' : '';
  }
  chapterSelect?.addEventListener('change', showCredentialTarget);
  async function addChapterImage(code, url, image) {
    if (!chapterImageInputs.has(code)) {
      materialStatus.textContent = '請先選擇「競賽成果」。';
      return;
    }
    if (save.disabled) return;
    if (sections.get(code).querySelectorAll('.pv-paper-material-image').length >= 6) {
      status.textContent = materialStatus.textContent = '本章最多放 6 張圖片。';
      return;
    }
    save.disabled = true;
    status.textContent = materialStatus.textContent = '正在處理圖片…';
    try {
      let data = !image && importedImages.get(url);
      if (!data) {
        const payload = new FormData();
        payload.set('csrf_token', form.elements.csrf_token.value);
        if (image) payload.set('image', image);
        const response = await fetch(url, {method: 'POST', body: payload});
        data = await response.json().catch(() => ({}));
        if (!response.ok || !data.id || !data.url) throw new Error(data.error || '無法放入這個檔案。');
        if (!image) importedImages.set(url, data);
      }
      addToChapter(code, 'image:' + data.id, data.url);
    } catch (error) {
      status.textContent = materialStatus.textContent = error.message;
    } finally {
      save.disabled = false;
    }
  }
  chapterImageInputs.forEach((input, code) => {
    input.closest('.pv-chapter-image-tools').hidden = false;
    input.addEventListener('change', () => {
      const image = input.files[0];
      if (image) addChapterImage(code, input.dataset.upload, image);
      input.value = '';
    });
  });
  files?.addEventListener('click', event => {
    const add = event.target.closest('[data-chapter-add]');
    if (add) addToChapter(chapterSelect.value, add.dataset.chapterAdd);
    const file = event.target.closest('[data-import-chapter-image]');
    if (file && chapterSelect.value === '06') {
      if (credentialBox) {
        credentialBox.dispatchEvent(new CustomEvent('bio:credential-file', {
          bubbles: true, detail: file.dataset.importChapterImage,
        }));
      } else {
        materialStatus.textContent = '請先在對應證照下點「從我的檔案選擇」。';
      }
    } else if (file) {
      addChapterImage(chapterSelect.value, file.dataset.importChapterImage);
    }
    if (event.target.closest('[data-paper-assistant]')) {
      document.querySelector('.assistant__toggle[data-assistant-toggle]')?.click();
    }
  });
  page.addEventListener('click', event => {
    const choose = event.target.closest('[data-choose-chapter-file]');
    if (choose) {
      chapterSelect.value = choose.dataset.chooseChapterFile;
      showCredentialTarget();
      showSourceFiles();
    }
    const chooseCredential = event.target.closest('[data-choose-credential-file]');
    if (chooseCredential) {
      credentialBox = chooseCredential.closest('[data-credential-photo]');
      chapterSelect.value = '06';
      showCredentialTarget();
      showSourceFiles();
    }
    const remove = event.target.closest('[data-remove-chapter-material]');
    if (!remove) return;
    const section = remove.closest('[data-chapter-materials]');
    remove.closest('li').remove();
    section.hidden = !section.querySelector('[data-material-key]');
    serializeMaterials();
    status.textContent = '已從本章移除，請儲存備審。';
  });
  function dropChapter(event) {
    const paper = event.target.closest('.pv-paper[id^="chapter-"]');
    return paper && sections.has(paper.id.slice(8)) ? paper.id.slice(8) : null;
  }
  page.addEventListener('dragover', event => {
    if (dropChapter(event) && event.dataTransfer.types.includes('application/x-portfolio-chapter-key')) event.preventDefault();
  });
  page.addEventListener('drop', event => {
    if (event.defaultPrevented) return;
    const chapter = dropChapter(event);
    const key = event.dataTransfer.getData('application/x-portfolio-chapter-key');
    if (!chapter || !key) return;
    event.preventDefault();
    addToChapter(chapter, key);
  });
  if (chapterSelect && 'IntersectionObserver' in window) {
    const active = new IntersectionObserver(entries => {
      const entry = entries.find(value => value.isIntersecting);
      if (entry && files.hidden) chapterSelect.value = entry.target.id.slice(8);
    }, {root: null, rootMargin: '-25% 0px -50% 0px'});   // W05：整頁一起捲，用畫面當基準（全景時畫面就是紙張區）
    sections.forEach(section => {
      const paper = section.closest('.pv-paper');
      if (paper) active.observe(paper);
    });
  }
  const identityFields = new Map();
  page.querySelectorAll('[data-paper-identity]').forEach(label => {
    const key = label.dataset.paperIdentity;
    const name = 'paper_' + key;
    let source = form.elements.namedItem(name);
    if (!source) {
      source = document.createElement('input');
      source.type = 'hidden';
      source.name = name;
      source.value = label.dataset.identityValue ?? label.textContent.trim();
      form.append(source);
    }
    const field = document.createElement('input');
    field.className = 'pv-inline-text pv-inline-identity';
    field.maxLength = Number(label.dataset.identityLimit || 80);
    field.value = source.value;
    field.setAttribute('aria-label', label.dataset.identityLabel || (key === 'name' ? '學生姓名' : '就讀班級'));
    if (key === 'contact') field.placeholder = '手機或 Email';
    const peers = identityFields.get(key) || [];
    peers.push({field, label});
    identityFields.set(key, peers);
    field.addEventListener('input', () => {
      source.value = field.value;
      for (const peer of peers) {
        if (peer.field !== field) peer.field.value = field.value;
        const optionalRow = peer.label.closest('[data-cover-optional]');
        if (optionalRow) optionalRow.toggleAttribute('data-cover-empty', !field.value.trim());
        peer.label.textContent = field.value || (peer.label.dataset.identityLabel && !optionalRow ? '（未填寫）' : '');
      }
      status.textContent = '有未儲存的修改';
    });
    label.classList.add('pv-inline-print-text');
    label.before(field);
  });
  const inlinePairs = [];
  page.querySelectorAll('[data-inline-paragraph]').forEach(paragraph => {
    const source = form.elements.namedItem('paragraph_' + paragraph.dataset.inlineParagraph);
    if (!source) return;
    const field = document.createElement('textarea');
    inlinePairs.push({field, source, paragraph});
    field.className = 'pv-inline-text pv-bio-formatted';
    field.dataset.paperParagraphIndex = paragraph.dataset.inlineParagraph;
    field.rows = Math.max(3, Math.ceil(source.value.length / 36));
    field.setAttribute('aria-label', source.getAttribute('aria-label'));
    field.value = source.value;
    if (paragraph.dataset.hint) field.placeholder = paragraph.dataset.hint;
    field.addEventListener('focus', () => { activeField = field; });
    field.addEventListener('dragover', event => {
      if (event.dataTransfer.types.includes('application/x-portfolio-material')) event.preventDefault();
    });
    field.addEventListener('drop', event => {
      const text = event.dataTransfer.getData('application/x-portfolio-material');
      if (!text) return;
      event.preventDefault();
      field.focus();
      insertMaterial(field, text);
    });
    field.addEventListener('input', () => {
      source.value = field.value;
      paragraph.textContent = field.value;
      source.dispatchEvent(new Event('input', { bubbles: true }));
      status.textContent = '有未儲存的文字';
    });
    paragraph.classList.add('pv-inline-print-text');
    paragraph.before(field);
  });

  // 上一步／下一步（從三欄版 87d9cbe4 搬回來，2026-11-25 測試報告 T01）：記錄自傳段落文字的修改，
  // A4 紙面和編輯文字共用同一份紀錄（兩邊改的都是表單裡同一個段落欄位）；連續打字 1 秒內算同一步。
  const undo = [];
  const redo = [];
  const lastText = new WeakMap();
  const historyButtons = document.querySelectorAll('[data-bio-history]');
  let restoring = false;
  let lastPush = {target: null, time: 0};
  function updateHistoryButtons() {
    historyButtons.forEach(button => {
      button.disabled = !(button.dataset.bioHistory === 'undo' ? undo : redo).length;
    });
  }
  form.querySelectorAll('.bio-para-textarea').forEach(source => lastText.set(source, source.value));
  form.addEventListener('input', event => {
    const source = event.target;
    if (restoring || !source.matches('.bio-para-textarea')) return;
    if (!lastText.has(source)) lastText.set(source, source.defaultValue);
    const before = lastText.get(source);
    if (source.value === before) return;
    const now = Date.now();
    if (lastPush.target !== source || now - lastPush.time > 1000) {
      undo.push({source, value: before});
      if (undo.length > 100) undo.shift();
    }
    lastPush = {target: source, time: now};
    redo.length = 0;
    lastText.set(source, source.value);
    updateHistoryButtons();
  });
  function restoreText(from, to) {
    const change = from.pop();
    if (!change) return;
    const {source, value} = change;
    to.push({source, value: source.value});
    source.value = value;
    lastText.set(source, value);
    lastPush = {target: null, time: 0};
    const pair = inlinePairs.find(item => item.source === source);
    if (pair) {
      pair.field.value = value;
      pair.paragraph.textContent = value;
    }
    restoring = true;
    source.dispatchEvent(new Event('input', {bubbles: true}));   // 更新字數、觸發自動儲存
    restoring = false;
    // 捲到被復原的那一段（A4 上不搶焦點，免得手機自動放大成 100%）
    const shown = pair && !panel.hidden ? pair.field : source;
    if (shown.offsetParent) shown.scrollIntoView({block: 'nearest'});
    status.textContent = '已' + (from === undo ? '復原' : '重做') + '一步，停 2 秒會自動儲存';
    updateHistoryButtons();
  }
  historyButtons.forEach(button => button.addEventListener('click', () => {
    if (button.dataset.bioHistory === 'undo') restoreText(undo, redo);
    else restoreText(redo, undo);
  }));
  const photo = page.querySelector('[data-paper-photo]');
  if (photo) {
    photo.closest('label').hidden = false;
    photo.addEventListener('change', async () => {
      const file = photo.files[0];
      if (!file || save.disabled) return;
      const payload = new FormData();
      payload.set('csrf_token', form.elements.csrf_token.value);
      payload.set('image', file);
      save.disabled = true;
      status.textContent = '照片處理中…';
      try {
        const response = await fetch(photo.dataset.upload, {method: 'POST', body: payload});
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || '照片處理失敗');
        let source = form.elements.namedItem('paper_photo');
        if (!source) {
          source = document.createElement('input');
          source.type = 'hidden';
          source.name = 'paper_photo';
          form.append(source);
        }
        source.value = data.id;
        const image = page.querySelector('[data-paper-photo-preview]');
        image.src = data.url;
        image.hidden = false;
        status.textContent = '照片已預覽，請儲存備審';
      } catch (error) {
        status.textContent = error.message;
      } finally {
        save.disabled = false;
      }
    });
  }
  function serializeMaterials() {
    form.querySelector('[data-serialized-materials]')?.remove();
    const container = document.createElement('div');
    container.hidden = true;
    container.dataset.serializedMaterials = '';
    function addValue(name, value) {
      const field = document.createElement('input');
      field.type = 'hidden';
      field.name = name;
      field.value = value;
      container.append(field);
    }
    addValue('paper_materials_present', '1');
    sections.forEach((section, code) => section.querySelectorAll('[data-material-key]').forEach(item => {
      addValue('paper_material_' + code, item.dataset.materialKey);
    }));
    form.append(container);
  }
  save.addEventListener('click', () => {
    form.requestSubmit(document.getElementById('btn-manual-save'));
  });
  tools.hidden = false;
  const outlineToggle = tools.querySelector('a[href="#bio-outline"]');
  if (outline && outlineToggle) {
    outline.open = !compact.matches;
    outlineToggle.addEventListener('click', event => {
      if (!compact.matches) {
        outline.open = true;
        return;
      }
      event.preventDefault();
      showFiles(false);
      outline.open = !outline.open;
      if (outline.open) outline.scrollIntoView({block: 'nearest'});
    });
    outline.addEventListener('click', event => {
      if (compact.matches && event.target.closest('a[href^="#"]')) outline.open = false;
    });
  }

  // 測試報告 T01（2026-11-25）：A4 紙面 ⇄ 編輯文字自由切換，不用先儲存。
  // 兩邊共用同一份表單：A4 上打的字即時寫回編輯器；切回 A4 時再把編輯器的字帶回紙上。
  const modes = document.querySelector('[data-bio-view-modes]');
  function showView(view) {
    const a4 = view !== 'editor';
    if (a4) {
      inlinePairs.forEach(({field, source, paragraph}) => {
        if (field.value === source.value) return;
        field.value = source.value;
        paragraph.textContent = source.value;
      });
      const added = form.querySelectorAll('.bio-para-textarea').length > inlinePairs.length;
      if (added) status.textContent = '剛新增的段落要先儲存，才會排進 A4。';
    }
    editor.hidden = a4;
    panel.hidden = !a4;
    if (mobileTools) mobileTools.hidden = a4;
    modes?.querySelectorAll('[data-bio-view]').forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.bioView === view));
    });
    try { sessionStorage.setItem('bio-view', view); } catch {}
  }
  if (modes) {
    modes.hidden = false;
    modes.addEventListener('click', event => {
      const button = event.target.closest('[data-bio-view]');
      if (!button || button.getAttribute('aria-pressed') === 'true') return;
      showView(button.dataset.bioView);
      modes.scrollIntoView({block: 'start', behavior: 'instant'});
    });
    tools.querySelector('[data-bio-exit-a4]')?.addEventListener('click', () => {
      showView('editor');
      modes.querySelector('[data-bio-view="editor"]').focus();
      modes.scrollIntoView({block: 'start', behavior: 'instant'});
    });
  }
  let view = 'a4';
  try { if (sessionStorage.getItem('bio-view') === 'editor') view = 'editor'; } catch {}
  showView(view);
  function openCommentParagraph() {
    if (!/^#paragraph-\d+$/.test(location.hash)) return;
    const paragraph = document.getElementById(location.hash.slice(1));
    if (!paragraph || !editor.contains(paragraph)) return;
    if (editor.hidden) showView('editor');
    requestAnimationFrame(() => paragraph.scrollIntoView({ block: 'start' }));
  }
  window.addEventListener('hashchange', openCommentParagraph);
  openCommentParagraph();
})();
