"use strict";

(function () {
  const MAX_LOG_LINES = 500;
  const POLL_INTERVAL_MS = 200;
  const STATE_INTERVAL_MS = 2000;

  let currentState = null;
  let activeView = "account"; // "account" | "stuck"
  let selectedAccount = 1;
  let pendingCloseIndex = null;
  let pendingUpdateInfo = null;
  let stuckItems = [];
  let selectedStuckIndex = 0;
  let pollingBusy = false;
  let refreshingBusy = false;
  let sidebarSignature = "";
  let setupSignature = "";
  let stuckSignature = "";

  const logsByAccount = new Map();
  const dryByAccount = new Map();
  const readingsByAccount = new Map();
  const dirtyRuleFields = new Map(); // accountIndex -> Set<fieldId>
  const openSelects = new Set();

  function byId(id) {
    return document.getElementById(id);
  }

  function clearRuleEdits(index) {
    dirtyRuleFields.delete(index);
    dom.rulesError.hidden = true;
    dom.rulesError.textContent = "";
    const active = document.activeElement;
    if (active === dom.ruleGold || active === dom.ruleElixir || active === dom.rulePct || active === dom.ruleTime) {
      active.blur();
    }
  }

  const dom = {
    appVersion: byId("app-version"),
    accountList: byId("account-list"),
    btnAddAccount: byId("btn-add-account"),
    btnNavStuck: byId("btn-nav-stuck"),
    globalBanner: byId("global-banner"),
    globalBannerText: byId("global-banner-text"),
    btnDismissBanner: byId("btn-dismiss-banner"),

    accountView: byId("account-view"),
    winSelect: byId("win-select"),
    btnWinRefresh: byId("btn-win-refresh"),
    accountTitle: byId("account-title"),
    chipsRow: byId("chips-row"),

    setupCard: byId("setup-card"),
    setupTitle: byId("setup-title"),
    setupSteps: byId("setup-steps"),

    stateCard: byId("state-card"),
    recoveriesBox: byId("recoveries-box"),
    recoveriesCount: byId("recoveries-count"),
    attacksCount: byId("attacks-count"),
    stateTitle: byId("state-title"),
    phaseStepper: byId("phase-stepper"),
    btnStart: byId("btn-start"),
    btnStop: byId("btn-stop"),
    chkDry: byId("chk-dry"),
    stateHint: byId("state-hint"),

    readingCard: byId("reading-card"),
    btnReadNow: byId("btn-read-now"),
    tileGoldVal: byId("tile-gold-val"),
    tileGoldHint: byId("tile-gold-hint"),
    tileElixirVal: byId("tile-elixir-val"),
    tileElixirHint: byId("tile-elixir-hint"),
    tileDamageVal: byId("tile-damage-val"),
    tileDamageBar: byId("tile-damage-bar"),
    tileDamageHint: byId("tile-damage-hint"),
    tileTimeVal: byId("tile-time-val"),
    tileTimeHint: byId("tile-time-hint"),

    prepCard: byId("prep-card"),
    btnCalibrate: byId("btn-calibrate"),
    btnCalibrateTimer: byId("btn-calibrate-timer"),
    btnRecord: byId("btn-record"),

    rulesCaption: byId("rules-caption"),
    ruleGold: byId("rule-gold"),
    ruleElixir: byId("rule-elixir"),
    rulePct: byId("rule-pct"),
    ruleTime: byId("rule-time"),
    ruleVillage: byId("rule-village"),
    villageHelp: byId("village-help"),
    ruleUpgrade: byId("rule-upgrade"),
    upgradeHelp: byId("upgrade-help"),
    ruleStopFull: byId("rule-stop-full"),
    ruleDeployment: byId("rule-deployment"),
    rulesError: byId("rules-error"),

    logBox: byId("log-box"),
    btnOpenLogs: byId("btn-open-logs"),
    btnCloseAccount: byId("btn-close-account"),
    chkAutoUpdates: byId("chk-auto-updates"),
    btnCheckUpdates: byId("btn-check-updates"),

    stuckView: byId("stuck-view"),
    btnStuckRefresh: byId("btn-stuck-refresh"),
    stuckEmpty: byId("stuck-empty"),
    stuckTableWrap: byId("stuck-table-wrap"),
    stuckTbody: byId("stuck-tbody"),
    stuckDetailCard: byId("stuck-detail-card"),
    stuckDetailTitle: byId("stuck-detail-title"),
    stuckScores: byId("stuck-scores"),

    modalWarning: byId("modal-warning"),
    modalWarningText: byId("modal-warning-text"),
    btnWarningCancel: byId("btn-warning-cancel"),
    btnWarningAccept: byId("btn-warning-accept"),

    modalRecord: byId("modal-record"),
    formRecord: byId("form-record"),
    inputRecordName: byId("input-record-name"),
    recordError: byId("record-error"),
    btnRecordCancel: byId("btn-record-cancel"),

    modalCloseAccount: byId("modal-close-account"),
    modalCloseText: byId("modal-close-text"),
    btnCloseCancel: byId("btn-close-cancel"),
    btnCloseConfirm: byId("btn-close-confirm"),

    modalUpdate: byId("modal-update"),
    modalUpdateText: byId("modal-update-text"),
    modalUpdateNotes: byId("modal-update-notes"),
    btnUpdateLater: byId("btn-update-later"),
    btnUpdateInstall: byId("btn-update-install"),
  };

  function getApi() {
    return window.pywebview && window.pywebview.api ? window.pywebview.api : null;
  }

  function extractError(res) {
    if (typeof res === "string" && res.length > 0) {
      return res;
    }
    if (res && typeof res === "object" && !Array.isArray(res) && typeof res.error === "string" && res.error) {
      return res.error;
    }
    return null;
  }

  function showBanner(msg) {
    if (!msg) {
      dom.globalBanner.hidden = true;
      dom.globalBannerText.textContent = "";
      return;
    }
    dom.globalBannerText.textContent = msg;
    dom.globalBanner.hidden = false;
  }

  function getDirtySet(index) {
    let set = dirtyRuleFields.get(index);
    if (!set) {
      set = new Set();
      dirtyRuleFields.set(index, set);
    }
    return set;
  }

  function trackSelectOpenState(selectEl) {
    selectEl.addEventListener("mousedown", function () {
      openSelects.add(selectEl);
    });
    selectEl.addEventListener("keydown", function (ev) {
      if (ev.key === " " || ev.key === "ArrowDown" || ev.key === "ArrowUp" || ev.key === "F4") {
        openSelects.add(selectEl);
      } else if (ev.key === "Escape" || ev.key === "Enter" || ev.key === "Tab") {
        openSelects.delete(selectEl);
      }
    });
    selectEl.addEventListener("change", function () {
      openSelects.delete(selectEl);
    });
    selectEl.addEventListener("blur", function () {
      openSelects.delete(selectEl);
    });
  }

  function currentAccount() {
    if (!currentState || !Array.isArray(currentState.accounts) || currentState.accounts.length === 0) {
      return null;
    }
    const found = currentState.accounts.find(function (a) {
      return a.index === selectedAccount;
    });
    if (found) {
      return found;
    }
    selectedAccount = currentState.accounts[0].index;
    return currentState.accounts[0];
  }

  function accountShortStatus(acc) {
    if (acc.mode === "running" || acc.mode === "stopping") {
      return { text: "atacando", cls: "running" };
    }
    if (acc.mode === "setup") {
      return { text: "preparar", cls: "setup" };
    }
    return { text: "listo", cls: "ready" };
  }

  function renderSidebar() {
    if (!currentState) {
      return;
    }
    const signature = JSON.stringify({
      accounts: (currentState.accounts || []).map(function (acc) {
        return [acc.index, acc.title, acc.mode];
      }),
      can_add: currentState.can_add,
      activeView: activeView,
      selectedAccount: selectedAccount,
    });
    if (signature === sidebarSignature) {
      return;
    }
    sidebarSignature = signature;
    dom.appVersion.textContent = currentState.version ? "v" + currentState.version : "";
    dom.btnAddAccount.disabled = !currentState.can_add;

    const buttons = (currentState.accounts || []).map(function (acc) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "nav-item" + (activeView === "account" && acc.index === selectedAccount ? " active" : "");

      const nameSpan = document.createElement("span");
      nameSpan.className = "nav-item-name";
      nameSpan.textContent = acc.title || ("Cuenta " + acc.index);

      const st = accountShortStatus(acc);
      const badge = document.createElement("span");
      badge.className = "nav-status " + st.cls;
      badge.textContent = st.text;

      btn.appendChild(nameSpan);
      btn.appendChild(badge);
      btn.addEventListener("click", function () {
        activeView = "account";
        if (selectedAccount !== acc.index) {
          clearRuleEdits(selectedAccount);
          selectedAccount = acc.index;
          clearRuleEdits(selectedAccount);
          renderLogsForSelected();
        }
        render();
      });
      return btn;
    });

    dom.accountList.replaceChildren.apply(dom.accountList, buttons);
    if (activeView === "stuck") {
      dom.btnNavStuck.classList.add("nav-stuck-active");
    } else {
      dom.btnNavStuck.classList.remove("nav-stuck-active");
    }
  }

  function syncSelectOptions(selectEl, items, selectedValue) {
    if (openSelects.has(selectEl)) {
      return;
    }
    const signature = JSON.stringify(items);
    if (selectEl.dataset.optionsSig !== signature) {
      selectEl.dataset.optionsSig = signature;
      const optionNodes = items.map(function (item) {
        const opt = document.createElement("option");
        opt.value = item.value;
        opt.textContent = item.label;
        return opt;
      });
      selectEl.replaceChildren.apply(selectEl, optionNodes);
    }
    if (selectEl.value !== selectedValue) {
      selectEl.value = selectedValue;
    }
  }

  function renderWindowSelector(acc, locked) {
    dom.winSelect.disabled = locked;
    dom.btnWinRefresh.disabled = locked;

    const options = [{ value: "", label: "Selecciona una ventana..." }];
    let matchedValue = "";
    const windows = Array.isArray(acc.windows) ? acc.windows : [];
    windows.forEach(function (w) {
      const value = w.in_use ? w.title + " (en uso)" : w.title;
      options.push({ value: value, label: value });
      if (w.selected || w.title === acc.window_title) {
        matchedValue = value;
      }
    });
    if (acc.window_title && !matchedValue) {
      options.push({ value: acc.window_title, label: acc.window_title });
      matchedValue = acc.window_title;
    }
    syncSelectOptions(dom.winSelect, options, matchedValue);
  }

  function renderChips(acc) {
    const chips = Array.isArray(acc.chips) ? acc.chips : [];
    const nodes = chips.map(function (c) {
      const chip = document.createElement("span");
      chip.className = "chip";
      const dot = document.createElement("span");
      dot.className = "chip-dot " + (c.level || "warn");
      const txt = document.createElement("span");
      txt.textContent = c.text || "";
      chip.appendChild(dot);
      chip.appendChild(txt);
      return chip;
    });
    dom.chipsRow.replaceChildren.apply(dom.chipsRow, nodes);
  }

  function renderSetupCard(acc) {
    const signature = JSON.stringify({
      index: acc.index,
      state_title: acc.state_title,
      setup_steps: acc.setup_steps,
      recording: acc.recording,
    });
    if (signature === setupSignature) {
      return;
    }
    setupSignature = signature;
    dom.setupTitle.textContent = acc.state_title || "";
    const steps = Array.isArray(acc.setup_steps) ? acc.setup_steps : [];
    const nodes = steps.map(function (s) {
      const row = document.createElement("div");
      row.className = "setup-step" + (s.done ? " done" : s.active ? " active" : "");

      const num = document.createElement("div");
      num.className = "setup-num";
      num.textContent = s.done ? "✓" : String(s.n);

      const info = document.createElement("div");
      info.className = "setup-info";
      const title = document.createElement("div");
      title.className = "setup-step-title";
      title.textContent = s.title || "";
      const help = document.createElement("div");
      help.className = "setup-step-help";
      help.textContent = s.help || "";
      info.appendChild(title);
      info.appendChild(help);

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-gold btn-sm";
      if (s.n === 1) {
        btn.textContent = "Calibrar";
        btn.disabled = !s.active;
        btn.addEventListener("click", function () {
          runAction(function (api) {
            return api.calibrate(acc.index);
          });
        });
      } else {
        btn.textContent = acc.recording ? "Terminar grabación (F9)" : "Grabar despliegue";
        btn.disabled = !(s.active || acc.recording);
        btn.addEventListener("click", function () {
          if (acc.recording) {
            runAction(function (api) {
              return api.end_record(acc.index);
            });
          } else {
            openRecordModal();
          }
        });
      }

      row.appendChild(num);
      row.appendChild(info);
      row.appendChild(btn);
      return row;
    });
    dom.setupSteps.replaceChildren.apply(dom.setupSteps, nodes);
  }

  function renderStateCard(acc) {
    const running = acc.mode === "running" || acc.mode === "stopping";
    if (running) {
      dom.stateCard.classList.add("card-gold");
    } else {
      dom.stateCard.classList.remove("card-gold");
    }

    dom.stateTitle.textContent = acc.state_title || "";
    dom.attacksCount.textContent = String(acc.attacks || 0);
    const recoveries = Number(acc.recoveries || 0);
    dom.recoveriesCount.textContent = String(recoveries);
    dom.recoveriesBox.hidden = recoveries <= 0;

    if (running) {
      const steps = Array.isArray(acc.phase_steps) ? acc.phase_steps : [];
      const cells = steps.map(function (st) {
        const cell = document.createElement("div");
        cell.className = "step-cell " + (st.state || "todo");
        const label = document.createElement("div");
        label.className = "step-label";
        label.textContent = st.label || "";
        const bar = document.createElement("div");
        bar.className = "step-bar";
        cell.appendChild(label);
        cell.appendChild(bar);
        return cell;
      });
      dom.phaseStepper.replaceChildren.apply(dom.phaseStepper, cells);
      dom.phaseStepper.hidden = false;
    } else {
      dom.phaseStepper.hidden = true;
    }

    dom.btnStart.disabled = !acc.can_start;
    dom.btnStop.disabled = !acc.can_stop;
    dom.chkDry.checked = Boolean(dryByAccount.get(acc.index));
    dom.chkDry.disabled = running || Boolean(acc.busy);
    dom.stateHint.textContent = acc.hint || "";
  }

  function renderReadingCard(acc) {
    dom.btnReadNow.disabled = Boolean(acc.busy);
    const reading = readingsByAccount.get(acc.index) || acc.reading || null;
    const fmt = reading && reading.formatted ? reading.formatted : null;

    if (!fmt) {
      dom.tileGoldVal.textContent = "—";
      dom.tileGoldHint.textContent = "";
      dom.tileGoldHint.className = "tile-hint";
      dom.tileElixirVal.textContent = "—";
      dom.tileElixirHint.textContent = "";
      dom.tileElixirHint.className = "tile-hint";
      dom.tileDamageVal.textContent = "—";
      dom.tileDamageHint.textContent = "";
      dom.tileDamageBar.style.width = "0%";
      dom.tileTimeVal.textContent = "—";
      dom.tileTimeHint.textContent = "";
      return;
    }

    dom.tileGoldVal.textContent = fmt.gold.value;
    dom.tileGoldHint.textContent = fmt.gold.hint || "";
    dom.tileGoldHint.className = "tile-hint " + (fmt.gold.level || "none");

    dom.tileElixirVal.textContent = fmt.elixir.value;
    dom.tileElixirHint.textContent = fmt.elixir.hint || "";
    dom.tileElixirHint.className = "tile-hint " + (fmt.elixir.level || "none");

    dom.tileDamageVal.textContent = fmt.damage.value;
    dom.tileDamageHint.textContent = fmt.damage.hint || "";
    const pctWidth = Math.max(0, Math.min(100, (Number(fmt.damage.fraction) || 0) * 100));
    dom.tileDamageBar.style.width = pctWidth.toFixed(1) + "%";

    dom.tileTimeVal.textContent = fmt.time.value;
    dom.tileTimeHint.textContent = fmt.time.hint || "";
  }

  function syncTextInput(inputEl, accIndex, value) {
    const dirty = getDirtySet(accIndex);
    if (document.activeElement === inputEl || dirty.has(inputEl.id)) {
      return;
    }
    const nextVal = value === undefined || value === null ? "" : String(value);
    if (inputEl.value !== nextVal) {
      inputEl.value = nextVal;
    }
  }

  function renderRulesCard(acc, locked) {
    const rules = acc.rules || {};
    dom.rulesCaption.textContent = locked ? "Reglas (bloqueadas mientras ataca)" : "Reglas";

    dom.ruleGold.disabled = locked;
    dom.ruleElixir.disabled = locked;
    dom.rulePct.disabled = locked;
    dom.ruleTime.disabled = locked;
    dom.ruleVillage.disabled = locked;
    dom.ruleUpgrade.disabled = locked;
    dom.ruleStopFull.disabled = locked;
    dom.ruleDeployment.disabled = locked;

    syncTextInput(dom.ruleGold, acc.index, rules.gold_min);
    syncTextInput(dom.ruleElixir, acc.index, rules.elixir_min);
    syncTextInput(dom.rulePct, acc.index, rules.surrender_pct);
    syncTextInput(dom.ruleTime, acc.index, rules.surrender_time);

    const villages = Array.isArray(rules.villages) ? rules.villages : [];
    const villageOptions = villages.map(function (village) {
      return { value: village.key, label: village.label };
    });
    syncSelectOptions(dom.ruleVillage, villageOptions, rules.village || "main");
    const selectedVillage = villages.find(function (village) {
      return village.key === (rules.village || "main");
    });
    dom.villageHelp.textContent = selectedVillage ? selectedVillage.help : "";

    const upgrades = Array.isArray(rules.upgrades) ? rules.upgrades : [];
    const upgradeOptions = upgrades.map(function (upgrade) {
      return { value: upgrade.key, label: upgrade.label };
    });
    // the list depends on the village: a choice it does not offer shows as "none"
    const offered = upgrades.some(function (upgrade) {
      return upgrade.key === rules.upgrade;
    });
    const upgradeKey = offered ? rules.upgrade : "none";
    syncSelectOptions(dom.ruleUpgrade, upgradeOptions, upgradeKey);
    const selectedUpgrade = upgrades.find(function (upgrade) {
      return upgrade.key === upgradeKey;
    });
    dom.upgradeHelp.textContent = selectedUpgrade ? selectedUpgrade.help : "";

    dom.ruleStopFull.checked = Boolean(rules.stop_when_full);

    const recordings = Array.isArray(acc.recordings) ? acc.recordings : [];
    const recOptions = recordings.map(function (name) {
      return { value: name, label: name };
    });
    if (rules.deployment && recordings.indexOf(rules.deployment) === -1) {
      recOptions.unshift({ value: rules.deployment, label: rules.deployment });
    }
    syncSelectOptions(dom.ruleDeployment, recOptions, rules.deployment || "");
  }

  function renderPrepCard(acc) {
    dom.btnCalibrate.disabled = !acc.can_calibrate;
    dom.btnCalibrateTimer.disabled = !acc.can_calibrate;
    dom.btnRecord.textContent = acc.recording ? "Terminar grabación (F9)" : "Grabar despliegue nuevo";
    dom.btnRecord.disabled = !(acc.can_calibrate || acc.recording);
  }

  function makeLogLineNode(entry) {
    const line = document.createElement("div");
    line.className = "log-line" + (entry.level ? " " + entry.level : "");
    line.textContent = entry.message;
    return line;
  }

  function renderLogsForSelected() {
    const list = logsByAccount.get(selectedAccount) || [];
    const nodes = list.map(makeLogLineNode);
    dom.logBox.replaceChildren.apply(dom.logBox, nodes);
    dom.logBox.scrollTop = dom.logBox.scrollHeight;
  }

  function appendLog(accountIndex, message, level) {
    let list = logsByAccount.get(accountIndex);
    if (!list) {
      list = [];
      logsByAccount.set(accountIndex, list);
    }
    const entry = { message: String(message), level: level || "" };
    list.push(entry);
    if (list.length > MAX_LOG_LINES) {
      list.shift();
    }
    if (activeView === "account" && accountIndex === selectedAccount) {
      const nearBottom = dom.logBox.scrollHeight - dom.logBox.scrollTop - dom.logBox.clientHeight < 28;
      dom.logBox.appendChild(makeLogLineNode(entry));
      while (dom.logBox.childElementCount > MAX_LOG_LINES) {
        dom.logBox.removeChild(dom.logBox.firstElementChild);
      }
      if (nearBottom) {
        dom.logBox.scrollTop = dom.logBox.scrollHeight;
      }
    }
  }

  function renderFooter(acc) {
    if (acc.index === 1) {
      dom.btnCloseAccount.hidden = true;
    } else {
      dom.btnCloseAccount.hidden = false;
      dom.btnCloseAccount.disabled = !acc.can_close;
    }
    const rules = acc.rules || {};
    dom.chkAutoUpdates.checked = Boolean(rules.auto_check_updates);
  }

  function renderAccountView() {
    const acc = currentAccount();
    if (!acc) {
      return;
    }
    const isSetup = acc.mode === "setup";
    const isRunning = acc.mode === "running" || acc.mode === "stopping";
    const locked = isRunning || Boolean(acc.busy);

    dom.accountTitle.textContent = acc.title || ("Cuenta " + acc.index);
    renderWindowSelector(acc, locked);
    renderChips(acc);

    dom.setupCard.hidden = !isSetup;
    dom.stateCard.hidden = isSetup;
    dom.readingCard.hidden = isSetup;
    dom.prepCard.hidden = isSetup || isRunning;

    if (isSetup) {
      renderSetupCard(acc);
    } else {
      renderStateCard(acc);
      renderReadingCard(acc);
      if (!isRunning) {
        renderPrepCard(acc);
      }
    }

    renderRulesCard(acc, locked);
    renderFooter(acc);
  }

  function renderStuckDetail() {
    if (!stuckItems.length || selectedStuckIndex < 0 || selectedStuckIndex >= stuckItems.length) {
      dom.stuckDetailCard.hidden = true;
      return;
    }
    const item = stuckItems[selectedStuckIndex];
    dom.stuckDetailTitle.textContent = item.reason || "";
    const entries = Object.entries(item.screens || {});
    if (entries.length === 0) {
      const empty = document.createElement("p");
      empty.className = "muted-small";
      empty.textContent = "Sin puntuaciones de pantalla registradas.";
      dom.stuckScores.replaceChildren(empty);
    } else {
      const tiles = entries.map(function (pair) {
        const tile = document.createElement("div");
        tile.className = "score-tile";
        const name = document.createElement("div");
        name.className = "score-name";
        name.textContent = pair[0];
        const val = document.createElement("div");
        val.className = "score-val";
        val.textContent = String(pair[1]);
        tile.appendChild(name);
        tile.appendChild(val);
        return tile;
      });
      dom.stuckScores.replaceChildren.apply(dom.stuckScores, tiles);
    }
    dom.stuckDetailCard.hidden = false;
  }

  function renderStuckView() {
    const signature = JSON.stringify({ items: stuckItems, selected: selectedStuckIndex });
    if (signature === stuckSignature) {
      return;
    }
    stuckSignature = signature;
    if (!stuckItems.length) {
      dom.stuckEmpty.hidden = false;
      dom.stuckTableWrap.hidden = true;
      dom.stuckDetailCard.hidden = true;
      return;
    }
    dom.stuckEmpty.hidden = true;
    dom.stuckTableWrap.hidden = false;
    if (selectedStuckIndex >= stuckItems.length) {
      selectedStuckIndex = 0;
    }

    const rows = stuckItems.map(function (item, idx) {
      const tr = document.createElement("tr");
      tr.className = "stuck-row" + (idx === selectedStuckIndex ? " selected" : "");
      tr.tabIndex = 0;

      const tdReason = document.createElement("td");
      tdReason.textContent = item.reason || "";
      const tdCount = document.createElement("td");
      tdCount.textContent = String(item.count || 0);
      const tdTime = document.createElement("td");
      tdTime.textContent = item.time || "—";

      tr.appendChild(tdReason);
      tr.appendChild(tdCount);
      tr.appendChild(tdTime);

      function selectRow() {
        selectedStuckIndex = idx;
        renderStuckView();
      }
      tr.addEventListener("click", selectRow);
      tr.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          selectRow();
        }
      });
      return tr;
    });

    dom.stuckTbody.replaceChildren.apply(dom.stuckTbody, rows);
    renderStuckDetail();
  }

  function renderWarningModal() {
    if (!currentState) {
      return;
    }
    if (currentState.warning_accepted) {
      dom.modalWarning.hidden = true;
      return;
    }
    dom.modalWarningText.textContent = currentState.warning_text || "";
    if (dom.modalWarning.hidden) {
      dom.modalWarning.hidden = false;
      dom.btnWarningAccept.focus();
    }
  }

  function render() {
    renderSidebar();
    if (activeView === "stuck") {
      dom.accountView.hidden = true;
      dom.stuckView.hidden = false;
      renderStuckView();
    } else {
      dom.stuckView.hidden = true;
      dom.accountView.hidden = false;
      renderAccountView();
    }
    renderWarningModal();
  }

  async function refreshState() {
    const api = getApi();
    if (!api || refreshingBusy) {
      return;
    }
    refreshingBusy = true;
    try {
      const next = await api.get_state();
      const err = extractError(next);
      if (err) {
        showBanner(err);
      }
      if (next && typeof next === "object" && Array.isArray(next.accounts)) {
        currentState = next;
        render();
      }
    } finally {
      refreshingBusy = false;
    }
  }

  async function loadStuckSummary() {
    const api = getApi();
    if (!api) {
      return;
    }
    const res = await api.stuck_summary();
    const err = extractError(res);
    if (err) {
      showBanner(err);
      return;
    }
    stuckItems = Array.isArray(res) ? res : [];
    selectedStuckIndex = 0;
    render();
  }

  async function runAction(fn) {
    const api = getApi();
    if (!api) {
      return null;
    }
    const res = await fn(api);
    const err = extractError(res);
    if (err) {
      showBanner(err);
    }
    await refreshState();
    return res;
  }

  async function saveRulesPatch(patch, sourceInput) {
    const api = getApi();
    const acc = currentAccount();
    if (!api || !acc) {
      return;
    }
    const err = await api.set_rules(acc.index, patch);
    if (typeof err === "string" && err.length > 0) {
      dom.rulesError.textContent = err;
      dom.rulesError.hidden = false;
      if (sourceInput) {
        getDirtySet(acc.index).add(sourceInput.id);
      }
      return;
    }
    dom.rulesError.hidden = true;
    dom.rulesError.textContent = "";
    if (sourceInput) {
      getDirtySet(acc.index).delete(sourceInput.id);
    }
    await refreshState();
  }

  function openRecordModal() {
    dom.recordError.hidden = true;
    dom.recordError.textContent = "";
    dom.inputRecordName.value = "";
    dom.modalRecord.hidden = false;
    dom.inputRecordName.focus();
  }

  function openCloseAccountModal(acc) {
    pendingCloseIndex = acc.index;
    const title = acc.title || ("Cuenta " + acc.index);
    dom.modalCloseText.textContent = "¿Cerrar " + title + "?";
    dom.modalCloseAccount.hidden = false;
    dom.btnCloseConfirm.focus();
  }

  function openUpdateModal(info) {
    pendingUpdateInfo = info;
    const curVer = currentState && currentState.version ? currentState.version : "";
    dom.modalUpdateText.textContent =
      "Hay una versión nueva: v" + info.version + " (tienes v" + curVer + ").\n\n" +
      "Se descarga de GitHub, se comprueba su hash y la app se reinicia.\n" +
      "¿Instalarla ahora?";
    if (info.notes) {
      dom.modalUpdateNotes.textContent = info.notes;
      dom.modalUpdateNotes.hidden = false;
    } else {
      dom.modalUpdateNotes.textContent = "";
      dom.modalUpdateNotes.hidden = true;
    }
    dom.modalUpdate.hidden = false;
    dom.btnUpdateInstall.focus();
  }

  function handleEvents(events) {
    if (!Array.isArray(events) || events.length === 0) {
      return;
    }
    let stateUpdated = false;
    events.forEach(function (ev) {
      if (!ev || typeof ev !== "object") {
        return;
      }
      if (ev.type === "log") {
        appendLog(ev.account || 1, ev.message || "", ev.level || "");
      } else if (ev.type === "reading") {
        const idx = ev.account || 1;
        readingsByAccount.set(idx, ev);
        if (activeView === "account" && idx === selectedAccount) {
          renderReadingCard(currentAccount() || { busy: false, index: idx });
        }
      } else if (ev.type === "state" && ev.state && typeof ev.state === "object") {
        const preservedWarning = currentState ? currentState.warning_accepted : true;
        const preservedText = currentState ? currentState.warning_text : "";
        currentState = Object.assign({}, ev.state, {
          warning_accepted: preservedWarning,
          warning_text: preservedText,
        });
        stateUpdated = true;
      } else if (ev.type === "update" && ev.info) {
        openUpdateModal(ev.info);
      }
    });
    if (stateUpdated) {
      render();
    }
  }

  async function pollEvents() {
    const api = getApi();
    if (!api || pollingBusy) {
      return;
    }
    pollingBusy = true;
    try {
      const events = await api.poll();
      handleEvents(events);
    } finally {
      pollingBusy = false;
    }
  }

  function bindEvents() {
    trackSelectOpenState(dom.winSelect);
    trackSelectOpenState(dom.ruleVillage);
    trackSelectOpenState(dom.ruleUpgrade);
    trackSelectOpenState(dom.ruleDeployment);

    dom.btnDismissBanner.addEventListener("click", function () {
      showBanner("");
    });

    dom.btnAddAccount.addEventListener("click", async function () {
      const res = await runAction(function (api) {
        return api.add_account();
      });
      if (typeof res === "number") {
        activeView = "account";
        selectedAccount = res;
        renderLogsForSelected();
        render();
      }
    });

    dom.btnNavStuck.addEventListener("click", function () {
      activeView = "stuck";
      render();
      loadStuckSummary();
    });

    dom.btnStuckRefresh.addEventListener("click", loadStuckSummary);

    dom.winSelect.addEventListener("change", function () {
      const acc = currentAccount();
      if (!acc || !dom.winSelect.value) {
        return;
      }
      const chosen = dom.winSelect.value;
      runAction(function (api) {
        return api.select_window(acc.index, chosen);
      });
    });

    dom.btnWinRefresh.addEventListener("click", refreshState);

    dom.btnStart.addEventListener("click", async function () {
      const acc = currentAccount();
      if (!acc) {
        return;
      }
      const dry = dom.chkDry.checked;
      const rules = {
        gold_min: dom.ruleGold.value,
        elixir_min: dom.ruleElixir.value,
        surrender_pct: dom.rulePct.value,
        surrender_time: dom.ruleTime.value,
        village: dom.ruleVillage.value,
        upgrade: dom.ruleUpgrade.value,
        stop_when_full: dom.ruleStopFull.checked,
        deployment: dom.ruleDeployment.value,
        auto_check_updates: dom.chkAutoUpdates.checked,
      };
      const res = await runAction(function (api) {
        return api.start(acc.index, dry, rules);
      });
      const err = extractError(res);
      if (err) {
        dom.rulesError.textContent = err;
        dom.rulesError.hidden = false;
      } else {
        clearRuleEdits(acc.index);
      }
    });

    dom.btnStop.addEventListener("click", function () {
      const acc = currentAccount();
      if (!acc) {
        return;
      }
      runAction(function (api) {
        return api.stop(acc.index);
      });
    });

    dom.chkDry.addEventListener("change", function () {
      const acc = currentAccount();
      if (acc) {
        dryByAccount.set(acc.index, dom.chkDry.checked);
      }
    });

    dom.btnReadNow.addEventListener("click", function () {
      const acc = currentAccount();
      if (!acc) {
        return;
      }
      runAction(function (api) {
        return api.read_now(acc.index);
      });
    });

    dom.btnCalibrate.addEventListener("click", function () {
      const acc = currentAccount();
      if (!acc) {
        return;
      }
      runAction(function (api) {
        return api.calibrate(acc.index);
      });
    });

    dom.btnCalibrateTimer.addEventListener("click", function () {
      const acc = currentAccount();
      if (!acc) {
        return;
      }
      runAction(function (api) {
        return api.calibrate_timer(acc.index);
      });
    });

    dom.btnRecord.addEventListener("click", function () {
      const acc = currentAccount();
      if (!acc) {
        return;
      }
      if (acc.recording) {
        runAction(function (api) {
          return api.end_record(acc.index);
        });
      } else {
        openRecordModal();
      }
    });

    [
      [dom.ruleGold, "gold_min"],
      [dom.ruleElixir, "elixir_min"],
      [dom.rulePct, "surrender_pct"],
      [dom.ruleTime, "surrender_time"],
    ].forEach(function (pair) {
      const el = pair[0];
      const key = pair[1];
      el.addEventListener("input", function () {
        const acc = currentAccount();
        if (acc) {
          getDirtySet(acc.index).add(el.id);
        }
      });
      el.addEventListener("change", function () {
        const patch = {};
        patch[key] = el.value;
        saveRulesPatch(patch, el);
      });
      el.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") {
          const patch = {};
          patch[key] = el.value;
          saveRulesPatch(patch, el);
        }
      });
    });

    dom.ruleVillage.addEventListener("change", function () {
      saveRulesPatch({ village: dom.ruleVillage.value }, null);
    });

    dom.ruleUpgrade.addEventListener("change", function () {
      saveRulesPatch({ upgrade: dom.ruleUpgrade.value }, null);
    });

    dom.ruleStopFull.addEventListener("change", function () {
      saveRulesPatch({ stop_when_full: dom.ruleStopFull.checked }, null);
    });

    dom.ruleDeployment.addEventListener("change", function () {
      saveRulesPatch({ deployment: dom.ruleDeployment.value }, null);
    });

    dom.chkAutoUpdates.addEventListener("change", function () {
      saveRulesPatch({ auto_check_updates: dom.chkAutoUpdates.checked }, null);
    });

    dom.btnCheckUpdates.addEventListener("click", function () {
      runAction(function (api) {
        return api.check_update(true);
      });
    });

    dom.btnOpenLogs.addEventListener("click", function () {
      runAction(function (api) {
        return api.open_logs_folder();
      });
    });

    dom.btnCloseAccount.addEventListener("click", function () {
      const acc = currentAccount();
      if (acc && acc.index !== 1) {
        openCloseAccountModal(acc);
      }
    });

    // Modals
    dom.btnWarningAccept.addEventListener("click", async function () {
      const api = getApi();
      if (!api) {
        return;
      }
      const res = await api.accept_warning();
      const err = extractError(res);
      if (err) {
        showBanner(err);
        return;
      }
      dom.modalWarning.hidden = true;
      await refreshState();
    });

    dom.btnWarningCancel.addEventListener("click", function () {
      const api = getApi();
      if (api) {
        api.quit();
      }
    });

    dom.btnRecordCancel.addEventListener("click", function () {
      dom.modalRecord.hidden = true;
    });

    dom.formRecord.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      const name = dom.inputRecordName.value.trim();
      if (!name) {
        dom.recordError.textContent = "Escribe un nombre para el despliegue.";
        dom.recordError.hidden = false;
        dom.inputRecordName.focus();
        return;
      }
      const acc = currentAccount();
      if (!acc) {
        dom.modalRecord.hidden = true;
        return;
      }
      dom.modalRecord.hidden = true;
      await runAction(function (api) {
        return api.start_record(acc.index, name);
      });
    });

    dom.btnCloseCancel.addEventListener("click", function () {
      pendingCloseIndex = null;
      dom.modalCloseAccount.hidden = true;
    });

    dom.btnCloseConfirm.addEventListener("click", async function () {
      const idx = pendingCloseIndex;
      pendingCloseIndex = null;
      dom.modalCloseAccount.hidden = true;
      if (idx === null) {
        return;
      }
      const res = await runAction(function (api) {
        return api.close_account(idx);
      });
      if (res === true) {
        logsByAccount.delete(idx);
        dryByAccount.delete(idx);
        readingsByAccount.delete(idx);
        dirtyRuleFields.delete(idx);
        selectedAccount = 1;
        renderLogsForSelected();
        render();
      }
    });

    dom.btnUpdateLater.addEventListener("click", function () {
      pendingUpdateInfo = null;
      dom.modalUpdate.hidden = true;
    });

    dom.btnUpdateInstall.addEventListener("click", async function () {
      const info = pendingUpdateInfo;
      pendingUpdateInfo = null;
      dom.modalUpdate.hidden = true;
      if (!info) {
        return;
      }
      await runAction(function (api) {
        return api.install_update();
      });
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key !== "Escape") {
        return;
      }
      if (!dom.modalRecord.hidden) {
        dom.modalRecord.hidden = true;
      } else if (!dom.modalCloseAccount.hidden) {
        pendingCloseIndex = null;
        dom.modalCloseAccount.hidden = true;
      } else if (!dom.modalUpdate.hidden) {
        pendingUpdateInfo = null;
        dom.modalUpdate.hidden = true;
      }
    });
  }

  let initialized = false;
  function init() {
    if (initialized || !getApi()) {
      return;
    }
    initialized = true;
    bindEvents();
    refreshState();
    setInterval(pollEvents, POLL_INTERVAL_MS);
    setInterval(refreshState, STATE_INTERVAL_MS);
  }

  window.addEventListener("pywebviewready", init);
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
