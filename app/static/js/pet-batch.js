/**
 * 資管科桌寵小助手：批次生成自傳控制器
 * 職責：
 * 1. 待機畫面控制與手動開始按鈕（不自動消耗學生 AI 次數）
 * 2. 批次 API 啟動與每 1.5 秒狀態輪詢
 * 3. 小助手狀態機控制：待機 (idle)、走路 (walking)、施法 (casting)、開心 (happy)、抱歉 (sorry)
 * 4. 小助手在 A4 紙張間的物理跟隨移動與對話泡泡演繹（視界邊界拘束，防止手機水平溢出）
 * 5. 動態失敗提示：顯示後端 items[].message，若為未回答引導題則提供「去回答引導題」連結
 * 6. 單校重試與全部完成引導
 * 7. 嚴格尊重 prefers-reduced-motion 減少動態效果
 */

(() => {
  'use strict';

  // 尋找主容器
  const container = document.querySelector('[data-batch-container]');
  if (!container) return;

  // 讀取設定與後端參數
  const startUrl = container.dataset.startUrl;
  const statusUrlTemplate = container.dataset.statusUrl;
  const retryUrl = container.dataset.retryUrl;
  const doneUrl = container.dataset.doneUrl;
  const csrfToken = container.dataset.csrfToken;

  // DOM 元素引用
  const petRoot = container.querySelector('[data-pet-root]');
  const petActor = container.querySelector('[data-pet-actor]');
  const petBubbleText = container.querySelector('[data-pet-bubble-text]');
  const deck = container.querySelector('[data-batch-deck]');
  const papers = Array.from(container.querySelectorAll('.batch-paper'));
  const headlineEl = container.querySelector('[data-batch-headline]');
  const statusTextEl = container.querySelector('[data-batch-status-text]');
  const progressFill = container.querySelector('[data-batch-progress-fill]');
  const doneCountEl = container.querySelector('[data-batch-done-count]');
  const completionBox = container.querySelector('[data-batch-completion]');
  const muscleBtn = container.querySelector('[data-batch-muscle-toggle]');
  const startPanel = container.querySelector('[data-batch-start-panel]');
  const startBtn = container.querySelector('[data-batch-start-btn]');

  // 狀態變數
  let currentJobId = null;
  let pollTimer = null;
  let isPolling = false;
  let previousActivePaper = null;
  let moveTimeout = null;
  let cialloTimeout = null;
  const itemStates = new Map(); // program_id -> last_status

  // 檢查是否偏好減少動態效果
  const prefersReducedMotion = () => {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  };

  /**
   * 設定小助手表情與對話泡泡
   * @param {string} state - 'idle' | 'walking' | 'casting' | 'happy' | 'sorry'
   * @param {string} text - 泡泡對話內容
   */
  const setPetState = (state, text = '') => {
    if (!petRoot) return;
    petRoot.setAttribute('data-pet-state', state);
    if (text && petBubbleText) {
      petBubbleText.textContent = text;
    }
  };

  /**
   * 計算小助手停留在指定 A4 紙張上方時的安全水平座標 (px)
   * 採用相對於 dock 視界投影，避免橫向可捲動容器造成累加溢出
   * @param {HTMLElement} paperEl
   * @returns {number} safeLeft
   */
  const calculatePetSafeLeft = (paperEl) => {
    if (!petActor || !paperEl || !petActor.parentElement) return 0;
    const dock = petActor.parentElement;
    const dockRect = dock.getBoundingClientRect();
    const paperRect = paperEl.getBoundingClientRect();

    // 紙張中心在 dock 視界中的 X 座標
    const paperCenterX = (paperRect.left - dockRect.left) + (paperRect.width / 2);
    const actorWidth = petActor.offsetWidth || 170;
    const desiredLeft = paperCenterX - (actorWidth / 2);

    // 嚴格拘束小助手在 dock 寬度內，防止撐大 document.documentElement.scrollWidth
    const maxLeft = Math.max(0, dock.clientWidth - actorWidth);
    return Math.max(0, Math.min(desiredLeft, maxLeft));
  };

  /**
   * 移動小助手至指定 A4 紙張上方
   * @param {HTMLElement} paperEl
   * @param {Function} onArrive
   */
  const movePetToPaper = (paperEl, onArrive) => {
    if (!petActor || !paperEl || !deck) {
      if (onArrive) onArrive();
      return;
    }

    // 捲動紙張到視窗可視範圍
    paperEl.scrollIntoView({
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
      inline: 'center',
      block: 'nearest'
    });

    const applyPosition = () => {
      const targetLeft = calculatePetSafeLeft(paperEl);
      if (prefersReducedMotion()) {
        petActor.style.transition = 'none';
        petActor.style.transform = `translateX(${targetLeft}px)`;
        if (onArrive) onArrive();
        return;
      }

      setPetState('walking', '小助手趕路施法中...');
      clearTimeout(moveTimeout);

      petActor.style.transition = 'transform 0.5s cubic-bezier(0.25, 1, 0.5, 1)';
      petActor.style.transform = `translateX(${targetLeft}px)`;

      moveTimeout = setTimeout(() => {
        petActor.style.transition = '';
        if (onArrive) onArrive();
      }, 520);
    };

    // 若為 smooth scroll，稍作微延遲以獲取最準確的視界座標
    if (prefersReducedMotion()) {
      applyPosition();
    } else {
      setTimeout(applyPosition, 50);
    }
  };

  /**
   * 更新全域進度條
   */
  const updateProgress = () => {
    if (!papers.length) return;
    let doneTotal = 0;
    papers.forEach(p => {
      if (p.getAttribute('data-status') === 'done') doneTotal++;
    });

    if (doneCountEl) doneCountEl.textContent = doneTotal;
    const pct = Math.round((doneTotal / papers.length) * 100);
    if (progressFill) progressFill.style.width = `${pct}%`;
  };

  /**
   * 批次啟動流程（由使用者點擊按鈕手動觸發）
   */
  const startBatch = async () => {
    if (!startUrl) {
      if (statusTextEl) statusTextEl.textContent = '缺少啟動網址，請重新整理頁面。';
      setPetState('sorry', '嗚...找不到啟動網址');
      if (startBtn) startBtn.disabled = false;
      return;
    }

    if (startBtn) {
      startBtn.disabled = true;
      startBtn.textContent = '正在啟動中...';
    }

    setPetState('idle', '正在啟動批次生成...');
    if (headlineEl) headlineEl.textContent = '小助手準備中';
    if (statusTextEl) statusTextEl.textContent = '小助手正在向科辦登記批次生成自傳任務...';

    try {
      const formData = new FormData();
      if (csrfToken) formData.append('csrf_token', csrfToken);

      const resp = await fetch(startUrl, {
        method: 'POST',
        body: formData,
        headers: {
          'X-Requested-With': 'XMLHttpRequest'
        }
      });

      if (!resp.ok) {
        throw new Error(`伺服器回應異常 (${resp.status})`);
      }

      const data = await resp.json();
      if (data && data.job_id) {
        currentJobId = data.job_id;
        if (startPanel) startPanel.hidden = true; // 成功啟動後隱藏開始面板
        if (statusTextEl) statusTextEl.textContent = `任務已啟動 (代號: ${currentJobId.slice(0, 8)}...)，小助手即將大顯身手！`;
        startPolling();
      } else {
        throw new Error('未取得有效的任務代號');
      }
    } catch (err) {
      setPetState('sorry', '啟動批次時連線稍微卡住，請點擊重試！');
      if (statusTextEl) {
        statusTextEl.textContent = `啟動失敗：${err.message || '連線錯誤'}。請點擊按鈕再試一次。`;
      }
      if (startBtn) {
        startBtn.disabled = false;
        startBtn.textContent = '請小助手開始';
      }
    }
  };

  /**
   * 開始每 1.5 秒輪詢狀態
   */
  const startPolling = () => {
    if (pollTimer) clearInterval(pollTimer);
    isPolling = true;
    pollStatus(); // 立即輪詢第一次
    pollTimer = setInterval(pollStatus, 1500);
  };

  /**
   * 停止輪詢
   */
  const stopPolling = () => {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    isPolling = false;
  };

  /**
   * 執行一次輪詢
   */
  const pollStatus = async () => {
    if (!currentJobId || !statusUrlTemplate) return;

    const queryUrl = statusUrlTemplate.replace('__JOB__', encodeURIComponent(currentJobId));
    try {
      const resp = await fetch(queryUrl, {
        headers: {
          'X-Requested-With': 'XMLHttpRequest'
        }
      });

      if (!resp.ok) {
        throw new Error(`輪詢失敗 (${resp.status})`);
      }

      const data = await resp.json();
      handleStatusResponse(data);
    } catch (err) {
      // 網路瞬斷不立即報錯中止，容許下個 1.5 秒再嘗試
      console.warn('輪詢狀態遇到暫時性問題：', err);
    }
  };

  /**
   * 處理輪詢收到的 JSON 資料
   * @param {Object} data - { status: 'running'|'done'|'failed', items: [...] }
   */
  const handleStatusResponse = (data) => {
    if (!data || !Array.isArray(data.items)) return;

    const items = data.items;
    let currentlyRunningProgram = null;
    let hasFailedItem = false;
    let newlyDoneItem = null;

    items.forEach(item => {
      const programId = String(item.program_id);
      const newStatus = item.status; // pending | running | done | failed
      const prevStatus = itemStates.get(programId);

      const paperEl = container.querySelector(`.batch-paper[data-program-id="${programId}"]`);
      if (!paperEl) return;

      // 檢查是否剛完成
      if (newStatus === 'done' && prevStatus !== 'done') {
        newlyDoneItem = item;
      }

      // 更新紙張 DOM 屬性與外觀
      paperEl.setAttribute('data-status', newStatus);
      const statusLabelEl = paperEl.querySelector('[data-paper-status-text]');
      const failBox = paperEl.querySelector('.batch-paper__fail-box');
      const failNote = paperEl.querySelector('[data-fail-note]');
      const retryBtn = paperEl.querySelector('[data-retry-btn]');
      const guideLink = paperEl.querySelector('[data-guide-link]');

      if (newStatus === 'done') {
        if (statusLabelEl) statusLabelEl.textContent = '✓ 自傳初稿生成完畢';
        if (failBox) failBox.hidden = true;
      } else if (newStatus === 'running') {
        currentlyRunningProgram = { item, paperEl };
        if (statusLabelEl) statusLabelEl.textContent = '✨ 小助手施法撰寫中...';
        if (failBox) failBox.hidden = true;
      } else if (newStatus === 'failed') {
        hasFailedItem = true;
        if (statusLabelEl) statusLabelEl.textContent = '⚠️ 生成暫時中斷';
        if (failBox) {
          failBox.hidden = false;

          // 讀取後端回傳的 items[].message
          const message = (item.message || '').trim();
          if (failNote) {
            failNote.textContent = message || '這所學校的重點分析暫時中斷，點擊重試讓小助手再試一次！';
          }

          // 判斷是否為「請先用自己的話寫幾句…」這類需要學生補回答的原因
          const needsGuidance = message.includes('自己的話') || message.includes('回答');
          if (needsGuidance) {
            // 不放「重試此校」，改放「去回答引導題」連結
            if (retryBtn) retryBtn.hidden = true;
            if (guideLink) {
              guideLink.hidden = false;
              guideLink.href = `/student/autobiography?program_id=${encodeURIComponent(programId)}&redo=1`;
            }
          } else {
            // 一般錯誤：保留「重試此校」按鈕
            if (retryBtn) retryBtn.hidden = false;
            if (guideLink) guideLink.hidden = true;
          }
        }
      } else {
        if (statusLabelEl) statusLabelEl.textContent = '排隊等待中';
        if (failBox) failBox.hidden = true;
      }

      itemStates.set(programId, newStatus);
    });

    updateProgress();

    // 1. 如果剛剛有某一所學校完成，小助手頭上跳出對話泡泡「Ciallo～(∠・ω<)⌒★」
    if (newlyDoneItem) {
      const schoolName = newlyDoneItem.school_name || '';
      setPetState('happy', 'Ciallo～(∠・ω<)⌒★');
      if (statusTextEl) {
        statusTextEl.textContent = `${schoolName} 自傳生成成功！小助手注入滿滿的熱情！`;
      }

      clearTimeout(cialloTimeout);
      cialloTimeout = setTimeout(() => {
        // 泡泡在 2 秒後恢復正常
      }, 2000);
    }

    // 2. 如果當前有正在執行的學校，小助手移到該張紙上施法
    if (currentlyRunningProgram) {
      const { item, paperEl } = currentlyRunningProgram;
      const schoolName = paperEl.getAttribute('data-school') || '';
      const deptName = paperEl.getAttribute('data-department') || '';

      if (previousActivePaper !== paperEl) {
        previousActivePaper = paperEl;
        movePetToPaper(paperEl, () => {
          setPetState('casting', `正在為 ${schoolName} 凝聚亮點施法中！`);
        });
      } else {
        // 已在紙張上，確保是施法狀態
        if (petRoot && petRoot.getAttribute('data-pet-state') !== 'happy') {
          setPetState('casting', `正在為 ${schoolName} ${deptName} 撰寫自傳中...`);
        }
      }

      if (headlineEl) headlineEl.textContent = `正在生成：${schoolName}`;
      if (statusTextEl) {
        statusTextEl.textContent = `小助手正對 ${schoolName} ${deptName} 的紙張灑下星星，一行行撰寫專屬草稿...`;
      }
    }

    // 3. 處理失敗校系（且當前沒有正在運行的校系）
    if (hasFailedItem && !currentlyRunningProgram) {
      setPetState('sorry', '嗚...有學校遇到狀況，請看各紙張提示處理！');
      if (headlineEl) headlineEl.textContent = '生成遭遇小波折';
      if (statusTextEl) {
        statusTextEl.textContent = '部分校系需要補填引導題或連線暫時不順，請檢視紙張上的提示。';
      }
    }

    // 4. 判斷是否「全部完成」
    const allDone = papers.every(p => p.getAttribute('data-status') === 'done');
    if (allDone || (data.status === 'done' && !hasFailedItem)) {
      handleAllCompleted();
    }
  };

  /**
   * 全部校系完成時的演出與動作
   */
  const handleAllCompleted = () => {
    stopPolling();

    // 演出：小助手開心跳動，泡泡顯示「資管小助手很高興為你服務」
    setPetState('happy', '資管小助手很高興為你服務');
    if (petRoot) petRoot.classList.add('is-celebrating');

    if (headlineEl) headlineEl.textContent = '🎉 全數校系自傳已生成完畢！';
    if (statusTextEl) {
      statusTextEl.textContent = '恭喜！所有目標校系的自傳初稿均已妥善準備好，你可以前往檢視或個別潤飾。';
    }

    // 展開完成區域，出現「前往檢視各校自傳」按鈕
    if (completionBox) {
      completionBox.hidden = false;
      completionBox.scrollIntoView({
        behavior: prefersReducedMotion() ? 'auto' : 'smooth',
        block: 'nearest'
      });
    }
  };

  /**
   * 單校重試
   * @param {string} programId
   * @param {HTMLButtonElement} btn
   */
  const retryProgram = async (programId, btn) => {
    if (!retryUrl || !currentJobId) return;

    if (btn) {
      btn.disabled = true;
      btn.textContent = '重試請求中...';
    }

    const paperEl = container.querySelector(`.batch-paper[data-program-id="${programId}"]`);
    if (paperEl) {
      paperEl.setAttribute('data-status', 'pending');
      const statusLabel = paperEl.querySelector('[data-paper-status-text]');
      if (statusLabel) statusLabel.textContent = '準備重新生成...';
      const failBox = paperEl.querySelector('.batch-paper__fail-box');
      if (failBox) failBox.hidden = true;
    }

    setPetState('walking', '小助手重新整備出發！');

    try {
      const formData = new FormData();
      if (csrfToken) formData.append('csrf_token', csrfToken);
      formData.append('program_id', programId);
      formData.append('job_id', currentJobId);

      const resp = await fetch(retryUrl, {
        method: 'POST',
        body: formData,
        headers: {
          'X-Requested-With': 'XMLHttpRequest'
        }
      });

      if (!resp.ok) {
        throw new Error(`重試失敗 (${resp.status})`);
      }

      // 重啟輪詢以獲取最新狀態
      if (!isPolling) startPolling();
    } catch (err) {
      alert(`重試失敗：${err.message || '連線錯誤'}，請稍候再試。`);
      if (paperEl) {
        paperEl.setAttribute('data-status', 'failed');
        const failBox = paperEl.querySelector('.batch-paper__fail-box');
        if (failBox) failBox.hidden = false;
      }
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = '重試此校';
      }
    }
  };

  // 綁定事件監聽
  // 1. 待機「請小助手開始」按鈕點擊
  if (startBtn) {
    startBtn.addEventListener('click', () => {
      startBatch();
    });
  }

  // 2. 單校重試按鈕委派
  container.addEventListener('click', (event) => {
    const retryBtn = event.target.closest('[data-retry-btn]');
    if (retryBtn) {
      const programId = retryBtn.dataset.programId;
      if (programId) retryProgram(programId, retryBtn);
    }
  });

  // 3. 筋肉模式彩蛋開關
  if (muscleBtn) {
    muscleBtn.addEventListener('click', () => {
      if (!petRoot) return;
      const isMuscle = petRoot.getAttribute('data-muscle') === 'true';
      const nextMuscle = !isMuscle;
      if (nextMuscle) {
        petRoot.setAttribute('data-muscle', 'true');
        muscleBtn.setAttribute('aria-pressed', 'true');
        muscleBtn.classList.add('is-active');
        setPetState('casting', '吼！筋肉加持，自傳品質爆發！');
      } else {
        petRoot.removeAttribute('data-muscle');
        muscleBtn.setAttribute('aria-pressed', 'false');
        muscleBtn.classList.remove('is-active');
      }
    });
  }

  // 頁面載入完成：進入待機畫面（不自動消耗 AI 次數）
  window.addEventListener('DOMContentLoaded', () => {
    // 明確初始化每張紙為 pending，失敗面板只由後端回報 failed 後顯示。
    papers.forEach((paperEl) => {
      paperEl.setAttribute('data-status', 'pending');
      const statusLabel = paperEl.querySelector('[data-paper-status-text]');
      if (statusLabel) statusLabel.textContent = '等待小助手開始';
      const failBox = paperEl.querySelector('.batch-paper__fail-box');
      if (failBox) failBox.hidden = true;
    });

    // 初始位置放置在第一張紙上方（若有），呈現待機打招呼狀態
    if (papers.length > 0) {
      movePetToPaper(papers[0], () => {
        setPetState('idle', '請點擊「請小助手開始」，我馬上為你施法！');
      });
    } else {
      setPetState('idle', '尚未加入目標校系');
    }
  });

  // 當視窗縮放或橫向滑動時，重新校正小助手位置以確保永遠在安全視界內
  let resizeTimer = null;
  const updatePetPositionOnLayout = () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      const targetPaper = previousActivePaper || (papers.length > 0 ? papers[0] : null);
      if (targetPaper) {
        const safeLeft = calculatePetSafeLeft(targetPaper);
        if (petActor) {
          petActor.style.transition = 'none';
          petActor.style.transform = `translateX(${safeLeft}px)`;
        }
      }
    }, 100);
  };

  window.addEventListener('resize', updatePetPositionOnLayout);
  if (deck) {
    deck.addEventListener('scroll', updatePetPositionOnLayout, { passive: true });
  }
})();
