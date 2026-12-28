"use strict";

(function () {
  const MAX_LOG_LINES = 500;
  const POLL_INTERVAL_MS = 200;
  const STATE_INTERVAL_MS = 2000;
  const SWAP_GUARD_MS = 700; // Start and Stop share their place: a double click must not press the one that has just appeared
  const BATTLE_SECONDS = 180;
  const AUTO_DEPLOYMENT = "Automatico"; // the saved key has no accent
  const RULES_BY_VILLAGE = {
    // rows the loop of that village never reads; the hidden fields keep their value
    builder: ["rowLoot", "rowSurrender", "rowDeployment", "rowStopFull"],
    clan_games: ["rowUpgrade", "rowStopFull"],
  };

  let currentState = null;
  let activeView = "account"; // "account" | "stuck" | "settings"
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
  let villageSignature = "";
  let stepperSignature = "";
  let readingOpen = false;
  let prepOpen = false;
  let logOpen = false;
  let pickingWindow = false;
  let shownButton = null;
  let shownFor = 0;
  let swappedAt = 0;
  let renderedView = "";
  let focusBeforeModal = null;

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
    appShell: byId("app-shell"),
    appVersion: byId("app-version"),
    accountList: byId("account-list"),
    btnAddAccount: byId("btn-add-account"),
    btnNavStuck: byId("btn-nav-stuck"),
    btnNavSettings: byId("btn-nav-settings"),
    globalBanner: byId("global-banner"),
    globalBannerText: byId("global-banner-text"),
    btnDismissBanner: byId("btn-dismiss-banner"),

    accountView: byId("account-view"),
    stateTitle: byId("state-title"),
    stateHint: byId("state-hint"),
    connection: byId("connection"),
    connectionDot: byId("connection-dot"),
    connectionText: byId("connection-text"),
    btnPickWindow: byId("btn-pick-window"),
    windowPicker: byId("window-picker"),
    winSelect: byId("win-select"),
    btnWinRefresh: byId("btn-win-refresh"),
    btnStart: byId("btn-start"),
    btnStop: byId("btn-stop"),
    btnEndRecord: byId("btn-end-record"),
    dryRow: byId("dry-row"),
    chkDry: byId("chk-dry"),

    setupCard: byId("setup-card"),
    setupSteps: byId("setup-steps"),

    rulesCard: byId("rules-card"),
    villageTiles: byId("village-tiles"),
    ruleVillage: byId("rule-village"),
    villageHelp: byId("village-help"),
    rowLoot: byId("row-loot"),
    ruleGold: byId("rule-gold"),
    ruleElixir: byId("rule-elixir"),
    rowSurrender: byId("row-surrender"),
    rulePct: byId("rule-pct"),
    ruleTime: byId("rule-time"),
    rowUpgrade: byId("row-upgrade"),
    ruleUpgrade: byId("rule-upgrade"),
    upgradeHelp: byId("upgrade-help"),
    rowDeployment: byId("row-deployment"),
    ruleDeployment: byId("rule-deployment"),
    btnRecord: byId("btn-record"),
    rowStopFull: byId("row-stop-full"),
    ruleStopFull: byId("rule-stop-full"),
    rulesError: byId("rules-error"),

    liveCard: byId("live-card"),
    readingHead: byId("reading-head"),
    btnReadNow: byId("btn-read-now"),
    phaseStepper: byId("phase-stepper"),
    readingGrid: byId("reading-grid"),
    tileGoldVal: byId("tile-gold-val"),
    tileGoldHint: byId("tile-gold-hint"),
    tileElixirVal: byId("tile-elixir-val"),
    tileElixirHint: byId("tile-elixir-hint"),
    tileDamageVal: byId("tile-damage-val"),
    tileDamageBar: byId("tile-damage-bar"),
    tileDamageMark: byId("tile-damage-mark"),
    tileDamageHint: byId("tile-damage-hint"),
    tileTimeVal: byId("tile-time-val"),
    tileTimeBar: byId("tile-time-bar"),
    tileTimeMark: byId("tile-time-mark"),
    tileTimeHint: byId("tile-time-hint"),
    liveSummary: byId("live-summary"),

    prepCard: byId("prep-card"),
    btnCalibrate: byId("btn-calibrate"),
    btnCalibrateTimer: byId("btn-calibrate-timer"),
    prepWhy: byId("prep-why"),
    logCard: byId("log-card"),
    logBox: byId("log-box"),
    btnLogMore: byId("btn-log-more"),
    btnToggleReading: byId("btn-toggle-reading"),
    btnTogglePrep: byId("btn-toggle-prep"),
    btnToggleLog: byId("btn-toggle-log"),

    settingsView: byId("settings-view"),
    chkAutoUpdates: byId("chk-auto-updates"),
    updateStatus: byId("update-status"),
    btnCheckUpdates: byId("btn-check-updates"),
    btnOpenLogs: byId("btn-open-logs"),
    settingClose: byId("setting-close"),
    closeAccountTitle: byId("close-account-title"),
    closeAccountHelp: byId("close-account-help"),
    btnCloseAccount: byId("btn-close-account"),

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
    warningError: byId("warning-error"),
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
    dom.globalBannerText.textContent = msg || "";
    dom.globalBanner.hidden = !msg;
  }

  function openModal(modal, focusEl) {
    if (!dom.appShell.inert) {
      focusBeforeModal = document.activeElement;
    }
    modal.hidden = false;
    dom.appShell.inert = true;
    focusEl.focus();
  }

  function closeModal(modal) {
    modal.hidden = true;
    const below = document.querySelector(".modal-backdrop:not([hidden])");
    dom.appShell.inert = Boolean(below);
    if (below) {
      (below.querySelector("input, .btn-gold") || below.querySelector("button")).focus();
    } else if (focusBeforeModal && focusBeforeModal.isConnected) {
      focusBeforeModal.focus();
    }
  }

  function setText(el, text) {
    if (el.textContent !== text) {
      el.textContent = text;
    }
  }

  function justSwapped() {
    return Date.now() - swappedAt < SWAP_GUARD_MS;
  }

  function isRunning(acc) {
    return acc.mode === "running" || acc.mode === "stopping";
  }

  function accountName(acc) {
    return acc.title || ("Cuenta " + acc.index);
  }

  // "500.000" for the eye, "500000" for the controller. Anything else goes as typed, so that it says what is wrong.
  function groupDigits(value) {
    const text = value === undefined || value === null ? "" : String(value);
    return /^\d+$/.test(text) ? text.replace(/\B(?=(\d{3})+$)/g, ".") : text;
  }

  function ungroupDigits(text) {
    const trimmed = text.trim();
    return /^\d{1,3}(\.\d{3})+$/.test(trimmed) ? trimmed.replace(/\./g, "") : trimmed;
  }

  function clockSeconds(text) {
    const parts = /^(\d+):(\d\d)$/.exec(text || "");
    return parts ? Number(parts[1]) * 60 + Number(parts[2]) : 0;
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
    if (isRunning(acc)) {
      return { text: "atacando", cls: "running" };
    }
    if (acc.mode === "setup") {
      return { text: "falta prepararla", cls: "setup" };
    }
    return { text: "lista", cls: "ready" };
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
    dom.appVersion.textContent = currentState.version ? "CoC Macro " + currentState.version : "";
    dom.btnAddAccount.disabled = !currentState.can_add;
    dom.btnAddAccount.title = currentState.can_add ? "" : "Has llegado al máximo de cuentas";
    // the tabs are rebuilt: a keyboard user must not be thrown back to the top of the page
    const focused = Array.from(dom.accountList.children).indexOf(document.activeElement);

    const buttons = (currentState.accounts || []).map(function (acc) {
      const active = activeView === "account" && acc.index === selectedAccount;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "tab" + (active ? " active" : "");
      if (active) {
        btn.setAttribute("aria-current", "page");
      }
      const st = accountShortStatus(acc);
      btn.title = accountName(acc) + ": " + st.text;

      const dot = document.createElement("i");
      dot.className = "dot " + st.cls;
      const name = document.createElement("span");
      name.className = "tab-name";
      name.textContent = accountName(acc);
      const status = document.createElement("span");
      status.className = "sr-only";
      status.textContent = st.text;
      btn.append(dot, name, status);
      btn.addEventListener("click", function () {
        activeView = "account";
        if (selectedAccount !== acc.index) {
          clearRuleEdits(selectedAccount);
          selectedAccount = acc.index;
          clearRuleEdits(selectedAccount);
          pickingWindow = false;
          renderLogsForSelected();
        }
        render();
      });
      return btn;
    });

    dom.accountList.replaceChildren.apply(dom.accountList, buttons);
    if (focused >= 0 && dom.accountList.children[focused]) {
      dom.accountList.children[focused].focus();
    }
    dom.btnNavStuck.classList.toggle("active", activeView === "stuck");
    dom.btnNavSettings.classList.toggle("active", activeView === "settings");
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

  function renderConnection(acc, locked) {
    const found = Boolean(acc.game_found);
    const running = isRunning(acc);
    const picking = !running && (pickingWindow || !found);
    dom.connection.hidden = running && found;
    dom.connectionDot.className = "dot " + (found ? "ok" : "bad");
    setText(dom.connectionText, found ? "Juego conectado" : "No encuentro la ventana del juego");
    dom.btnPickWindow.hidden = running || !found;
    dom.btnPickWindow.disabled = locked;
    dom.btnPickWindow.setAttribute("aria-expanded", String(picking));
    dom.windowPicker.hidden = !picking;
  }

  function heroTexts(acc) {
    const attacks = Number(acc.attacks || 0);
    const recoveries = Number(acc.recoveries || 0);
    const done = attacks === 1 ? "1 ataque en esta sesión." : attacks + " ataques en esta sesión.";
    const saved = recoveries === 0 ? "" :
      recoveries === 1 ? " Se ha recuperado de 1 atasco." : " Se ha recuperado de " + recoveries + " atascos.";
    if (acc.recording) {
      return ["Grabando despliegue", "Despliega tus tropas en el juego y pulsa F9 al terminar."];
    }
    if (isRunning(acc)) {
      if (dryByAccount.get(acc.index)) {
        return [acc.state_title, "Simulación: lee la pantalla, pero no pulsa nada en el juego."];
      }
      return [acc.state_title, done + saved + " Puedes usar otras ventanas; no minimices el juego."];
    }
    if (acc.blocked_by_exclusive) {
      return ["Espera un momento", "Otra cuenta está calibrando o grabando un despliegue."];
    }
    if (acc.busy) {
      return ["Espera un momento", "Si estás calibrando, sigue las instrucciones que aparecen sobre el juego."];
    }
    if (acc.mode === "setup") {
      return ["Prepara esta cuenta", acc.state_title + ". Solo se hace una vez. Ten el juego abierto en tu aldea."];
    }
    if (!acc.game_found) {
      return ["Abre el juego", "Abre Clash of Clans en Google Play Games y elige aquí su ventana."];
    }
    return ["Listo para atacar", (attacks + recoveries > 0 ? done + saved + " " : "") + "Deja el juego en tu aldea y pulsa Empezar."];
  }

  function renderHero(acc) {
    const running = isRunning(acc);
    const recording = Boolean(acc.recording);
    const texts = heroTexts(acc);
    setText(dom.stateTitle, texts[0] || "");
    setText(dom.stateHint, texts[1]);

    const buttons = [dom.btnStart, dom.btnStop, dom.btnEndRecord];
    const wasFocused = buttons.indexOf(document.activeElement) >= 0;
    dom.btnEndRecord.hidden = !recording;
    dom.btnStop.hidden = recording || !running;
    dom.btnStart.hidden = recording || running || acc.mode === "setup";
    dom.btnStart.disabled = !acc.can_start || !acc.game_found;
    dom.btnStop.disabled = acc.mode === "stopping" || !acc.can_stop;
    const shown = buttons.find(function (b) {
      return !b.hidden;
    });
    if (shownFor === acc.index && shown && shownButton && shown !== shownButton) {
      swappedAt = Date.now();
    }
    shownFor = acc.index;
    shownButton = shown;
    if (wasFocused && document.activeElement.hidden && shown) {
      shown.focus();
    }

    dom.dryRow.hidden = dom.btnStart.hidden;
    dom.chkDry.checked = Boolean(dryByAccount.get(acc.index));
    dom.chkDry.disabled = Boolean(acc.busy);
  }

  function renderSetupCard(acc) {
    const signature = JSON.stringify({
      index: acc.index,
      state_title: acc.state_title,
      setup_steps: acc.setup_steps,
      recording: acc.recording,
      busy: acc.busy,
      recordings: acc.recordings,
    });
    if (signature === setupSignature) {
      return;
    }
    setupSignature = signature;
    const steps = Array.isArray(acc.setup_steps) ? acc.setup_steps : [];
    const nodes = steps.map(function (s) {
      const row = document.createElement("div");
      row.className = "setup-step" + (s.done ? " done" : s.active ? " active" : "");

      const num = document.createElement("div");
      num.className = "setup-num";
      num.textContent = s.done ? "✓" : String(s.n);

      const info = document.createElement("div");
      info.className = "setup-info";
      const title = document.createElement("h2");
      title.textContent = s.title || "";
      const help = document.createElement("p");
      help.textContent = s.help || "";
      info.appendChild(title);
      info.appendChild(help);

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn btn-gold";
      btn.hidden = Boolean(s.done);
      if (s.n === 1) {
        btn.textContent = "Calibrar";
        btn.disabled = !s.active || Boolean(acc.busy);
        btn.addEventListener("click", function () {
          runAction(function (api) {
            return api.calibrate(acc.index);
          });
        });
      } else {
        btn.textContent = "Grabar";
        btn.disabled = !s.active || Boolean(acc.recording);
        btn.addEventListener("click", openRecordModal);
      }

      row.appendChild(num);
      row.appendChild(info);
      if (s.n === 2 && !s.done && (acc.recordings || []).indexOf(AUTO_DEPLOYMENT) >= 0) {
        const auto = document.createElement("button");
        auto.type = "button";
        auto.className = "btn-link";
        auto.textContent = "Usar el automático";
        auto.disabled = Boolean(acc.busy);
        auto.addEventListener("click", function () {
          saveRulesPatch({ deployment: AUTO_DEPLOYMENT }, null);
        });
        row.appendChild(auto);
      }
      row.appendChild(btn);
      return row;
    });
    dom.setupSteps.replaceChildren.apply(dom.setupSteps, nodes);
  }

  function renderStepper(acc) {
    const steps = Array.isArray(acc.phase_steps) ? acc.phase_steps : [];
    const current = steps.some(function (st) {
      return st.state === "current";
    });
    // upgrading, waiting for a builder or being in the night village are no step of an attack
    dom.phaseStepper.hidden = !isRunning(acc) || !current;
    const signature = JSON.stringify(steps);
    if (signature === stepperSignature) {
      return current;
    }
    stepperSignature = signature;
    const nodes = steps.map(function (st) {
      const item = document.createElement("li");
      item.className = st.state || "todo";
      if (st.state === "current") {
        item.setAttribute("aria-current", "step");
      }
      item.textContent = st.label || "";
      return item;
    });
    dom.phaseStepper.replaceChildren.apply(dom.phaseStepper, nodes);
    return current;
  }

  function optionLabel(options, key) {
    const found = (Array.isArray(options) ? options : []).find(function (item) {
      return item.key === key;
    });
    return found ? found.label : "";
  }

  function renderLiveCard(acc) {
    const running = isRunning(acc);
    const inAttack = renderStepper(acc);
    dom.readingHead.hidden = running;
    dom.readingGrid.hidden = running && !inAttack;
    renderReadingCard(acc);

    dom.liveSummary.hidden = !running;
    dom.liveSummary.classList.toggle("ruled", inAttack);
    const rules = acc.rules || {};
    const upgrade = optionLabel(rules.upgrades, rules.upgrade);
    let summary = "Aldea: " + optionLabel(rules.villages, rules.village) + ".";
    if (upgrade && rules.village !== "clan_games") {
      summary += " Entre ataques: " + upgrade.charAt(0).toLowerCase() + upgrade.slice(1) + ".";
    }
    setText(dom.liveSummary, summary + " Para cambiar las reglas, para el bot.");
  }

  function placeMark(el, share) {
    el.hidden = !(share > 0 && share < 1);
    el.style.left = (share * 100).toFixed(1) + "%";
  }

  function renderReadingCard(acc) {
    dom.btnReadNow.disabled = Boolean(acc.busy) || !acc.game_found;
    const rules = acc.rules || {};
    const reading = readingsByAccount.get(acc.index) || acc.reading || {};
    const fmt = reading.formatted || {};

    function fill(valueEl, hintEl, part) {
      const data = part || {};
      setText(valueEl, data.value || "—");
      setText(hintEl, data.hint || "");
      hintEl.className = "reading-hint " + (data.level || "");
    }
    fill(dom.tileGoldVal, dom.tileGoldHint, fmt.gold);
    fill(dom.tileElixirVal, dom.tileElixirHint, fmt.elixir);
    fill(dom.tileDamageVal, dom.tileDamageHint, fmt.damage);
    fill(dom.tileTimeVal, dom.tileTimeHint, fmt.time);

    const damage = Math.max(0, Math.min(1, (Number(reading.damage) || 0) / 100));
    const left = Math.max(0, Math.min(1, (Number(reading.time_left) || 0) / BATTLE_SECONDS));
    dom.tileDamageBar.style.width = (damage * 100).toFixed(1) + "%";
    dom.tileTimeBar.style.width = (left * 100).toFixed(1) + "%";
    placeMark(dom.tileDamageMark, Number(rules.surrender_pct) / 100);
    placeMark(dom.tileTimeMark, clockSeconds(rules.surrender_time) / BATTLE_SECONDS);
  }

  function deploymentLabel(name) {
    return name === AUTO_DEPLOYMENT ? "Automático" : name;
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

  function renderVillageTiles(villages, locked) {
    const signature = JSON.stringify(villages);
    if (signature !== villageSignature) {
      villageSignature = signature;
      const tiles = villages.map(function (village) {
        const tile = document.createElement("label");
        tile.className = "village";
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "village";
        radio.value = village.key;
        radio.addEventListener("change", function () {
          dom.ruleVillage.value = radio.value;
          dom.ruleVillage.dispatchEvent(new Event("change"));
        });
        const icon = byId("icon-" + village.key);
        if (icon) {
          tile.appendChild(icon.content.cloneNode(true));
        }
        const name = document.createElement("span");
        name.textContent = village.label;
        tile.append(name, radio);
        return tile;
      });
      dom.villageTiles.replaceChildren.apply(dom.villageTiles, tiles);
    }
    dom.villageTiles.querySelectorAll("input").forEach(function (radio) {
      radio.checked = radio.value === dom.ruleVillage.value;
      radio.disabled = locked;
    });
  }

  function renderRulesCard(acc, locked) {
    const rules = acc.rules || {};
    dom.ruleGold.disabled = locked;
    dom.ruleElixir.disabled = locked;
    dom.rulePct.disabled = locked;
    dom.ruleTime.disabled = locked;
    dom.ruleVillage.disabled = locked;
    dom.ruleUpgrade.disabled = locked;
    dom.ruleStopFull.disabled = locked;
    dom.ruleDeployment.disabled = locked;

    const unused = RULES_BY_VILLAGE[rules.village] || [];
    ["rowLoot", "rowSurrender", "rowUpgrade", "rowDeployment", "rowStopFull"].forEach(function (row) {
      dom[row].hidden = unused.indexOf(row) >= 0;
      if (dom[row].hidden) { // Start sends it too: a wrong value nobody can see goes back to the saved one
        dom[row].querySelectorAll("input[type=text]").forEach(function (input) {
          getDirtySet(acc.index).delete(input.id);
        });
      }
    });

    syncTextInput(dom.ruleGold, acc.index, groupDigits(rules.gold_min));
    syncTextInput(dom.ruleElixir, acc.index, groupDigits(rules.elixir_min));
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
    setText(dom.villageHelp, selectedVillage ? selectedVillage.help : "");
    renderVillageTiles(villages, locked);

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
    setText(dom.upgradeHelp, selectedUpgrade ? selectedUpgrade.help : "");

    dom.ruleStopFull.checked = Boolean(rules.stop_when_full);

    const recordings = Array.isArray(acc.recordings) ? acc.recordings : [];
    const recOptions = recordings.map(function (name) {
      return { value: name, label: deploymentLabel(name) };
    });
    if (rules.deployment && recordings.indexOf(rules.deployment) === -1) {
      recOptions.unshift({ value: rules.deployment, label: deploymentLabel(rules.deployment) });
    }
    syncSelectOptions(dom.ruleDeployment, recOptions, rules.deployment || "");
    dom.btnRecord.disabled = !acc.can_calibrate || !acc.game_found;
  }

  function renderPrepCard(acc) {
    dom.btnCalibrate.disabled = !acc.can_calibrate || !acc.game_found;
    dom.btnCalibrateTimer.disabled = !acc.can_calibrate || !acc.game_found;
    dom.prepWhy.hidden = !(currentState.accounts || []).some(isRunning);
  }

  function renderPanels(acc) {
    const running = isRunning(acc);
    const idle = acc.mode === "idle";
    const hasLog = (logsByAccount.get(acc.index) || []).length > 0;
    dom.liveCard.hidden = !(running || (idle && readingOpen));
    dom.prepCard.hidden = !(idle && prepOpen);
    dom.logCard.hidden = !(logOpen || hasLog);
    dom.logCard.classList.toggle("open", logOpen);
    setText(dom.btnLogMore, logOpen ? "Ver menos" : "Ver todo");
    dom.btnLogMore.setAttribute("aria-expanded", String(logOpen));
    dom.btnToggleReading.hidden = !idle;
    dom.btnToggleReading.setAttribute("aria-expanded", String(readingOpen));
    dom.btnTogglePrep.hidden = !idle;
    dom.btnTogglePrep.setAttribute("aria-expanded", String(prepOpen));
    dom.btnToggleLog.hidden = !dom.logCard.hidden;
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
    if (!nodes.length) {
      nodes.push(makeLogLineNode({ message: "Aquí verás lo que va haciendo el bot.", level: "" }));
    }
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
      if (list.length === 1) { // the first line takes the place of the empty message and shows the panel
        dom.logBox.replaceChildren();
        dom.logCard.hidden = false;
      }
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

  function renderSettingsView() {
    const accounts = currentState && Array.isArray(currentState.accounts) ? currentState.accounts : [];
    const first = accounts[0];
    // the app reads this option from the first account when it opens
    dom.chkAutoUpdates.checked = Boolean(first && first.rules && first.rules.auto_check_updates);
    const acc = currentAccount();
    dom.settingClose.hidden = !acc || acc.index === 1;
    if (acc) {
      setText(dom.closeAccountTitle, accountName(acc));
      setText(dom.closeAccountHelp, acc.can_close
        ? "Quita su pestaña. Sus ajustes se quedan guardados en la carpeta de datos."
        : "Para esta cuenta antes de quitarla.");
      dom.btnCloseAccount.disabled = !acc.can_close;
    }
  }

  function renderAccountView() {
    const acc = currentAccount();
    if (!acc) {
      return;
    }
    const running = isRunning(acc);
    const locked = running || Boolean(acc.busy);
    renderHero(acc);
    renderWindowSelector(acc, locked);
    renderConnection(acc, locked);

    dom.setupCard.hidden = acc.mode !== "setup";
    dom.rulesCard.hidden = acc.mode !== "idle";
    renderPanels(acc);
    if (acc.mode === "setup") {
      renderSetupCard(acc);
    }
    renderRulesCard(acc, locked);
    renderLiveCard(acc);
    renderPrepCard(acc);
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
      const empty = document.createElement("dt");
      empty.textContent = "Sin datos de pantalla.";
      dom.stuckScores.replaceChildren(empty);
    } else {
      const items = entries.map(function (pair) {
        const item = document.createElement("div");
        const name = document.createElement("dt");
        name.textContent = pair[0];
        const val = document.createElement("dd");
        val.textContent = String(pair[1]);
        item.append(name, val);
        return item;
      });
      dom.stuckScores.replaceChildren.apply(dom.stuckScores, items);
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
      if (!dom.modalWarning.hidden) {
        closeModal(dom.modalWarning);
      }
      return;
    }
    dom.modalWarningText.textContent = currentState.warning_text || "";
    if (dom.modalWarning.hidden) {
      openModal(dom.modalWarning, dom.btnWarningAccept);
    }
  }

  function render() {
    renderSidebar();
    dom.accountView.hidden = activeView !== "account";
    dom.stuckView.hidden = activeView !== "stuck";
    dom.settingsView.hidden = activeView !== "settings";
    if (activeView === "stuck") {
      renderStuckView();
    } else if (activeView === "settings") {
      renderSettingsView();
    } else {
      renderAccountView();
      if (renderedView !== activeView) { // lines that came while another view was open
        renderLogsForSelected();
      }
    }
    renderedView = activeView;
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
    openModal(dom.modalRecord, dom.inputRecordName);
  }

  function openCloseAccountModal(acc) {
    pendingCloseIndex = acc.index;
    dom.modalCloseText.textContent = "Se quita la pestaña de " + accountName(acc) +
      ". Sus ajustes se quedan guardados en la carpeta de datos.";
    openModal(dom.modalCloseAccount, dom.btnCloseCancel);
  }

  function openUpdateModal(info) {
    pendingUpdateInfo = info;
    const curVer = currentState && currentState.version ? currentState.version : "";
    dom.modalUpdateText.textContent =
      "Puedes pasar de la " + curVer + " a la " + info.version + ".\n\n" +
      "La app la descarga de GitHub, comprueba que el archivo es el original y se reinicia.";
    if (info.notes) {
      dom.modalUpdateNotes.textContent = info.notes;
      dom.modalUpdateNotes.hidden = false;
    } else {
      dom.modalUpdateNotes.textContent = "";
      dom.modalUpdateNotes.hidden = true;
    }
    openModal(dom.modalUpdate, dom.btnUpdateInstall);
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
        if (ev.topic === "update") {
          setText(dom.updateStatus, ev.message || "");
        }
      } else if (ev.type === "reading") {
        const idx = ev.account || 1;
        readingsByAccount.set(idx, ev);
        if (activeView === "account" && idx === selectedAccount) {
          renderReadingCard(currentAccount() || { index: idx });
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
        setText(dom.updateStatus, "Hay una versión nueva: " + ev.info.version + ".");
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
        clearRuleEdits(selectedAccount);
        selectedAccount = res;
        pickingWindow = false;
        renderLogsForSelected();
        render();
      }
    });

    dom.btnNavStuck.addEventListener("click", function () {
      activeView = "stuck";
      render();
      loadStuckSummary();
    });

    dom.btnNavSettings.addEventListener("click", function () {
      activeView = "settings";
      render();
    });

    dom.btnStuckRefresh.addEventListener("click", loadStuckSummary);

    dom.btnPickWindow.addEventListener("click", function () {
      pickingWindow = !pickingWindow;
      render();
      if (pickingWindow) {
        dom.winSelect.focus();
      }
    });

    function togglePanel(btn, panel, flip) {
      btn.addEventListener("click", function () {
        const open = flip();
        render();
        dom.logBox.scrollTop = dom.logBox.scrollHeight;
        if (open) {
          panel.scrollIntoView({ block: "nearest" });
        }
        if (panel === dom.logCard && (btn.hidden || panel.hidden)) { // the two log buttons take turns: focus goes to the one that stays
          (dom.logCard.hidden ? dom.btnToggleLog : dom.btnLogMore).focus();
        }
      });
    }
    togglePanel(dom.btnToggleReading, dom.liveCard, function () {
      readingOpen = !readingOpen;
      return readingOpen;
    });
    togglePanel(dom.btnTogglePrep, dom.prepCard, function () {
      prepOpen = !prepOpen;
      return prepOpen;
    });
    [dom.btnToggleLog, dom.btnLogMore].forEach(function (btn) {
      togglePanel(btn, dom.logCard, function () {
        logOpen = !logOpen;
        return logOpen;
      });
    });

    dom.winSelect.addEventListener("change", function () {
      const acc = currentAccount();
      if (!acc || !dom.winSelect.value) {
        return;
      }
      const chosen = dom.winSelect.value;
      pickingWindow = false;
      runAction(function (api) {
        return api.select_window(acc.index, chosen);
      });
    });

    dom.btnWinRefresh.addEventListener("click", refreshState);

    [dom.btnStart, dom.btnStop, dom.btnEndRecord].forEach(function (btn) {
      btn.addEventListener("keydown", function (ev) {
        if (ev.repeat) { // a key held down would press every button that takes this place
          ev.preventDefault();
        }
      });
    });

    dom.btnStart.addEventListener("click", async function () {
      const acc = currentAccount();
      if (!acc || justSwapped()) {
        return;
      }
      const dry = dom.chkDry.checked;
      const rules = {
        gold_min: ungroupDigits(dom.ruleGold.value),
        elixir_min: ungroupDigits(dom.ruleElixir.value),
        surrender_pct: dom.rulePct.value,
        surrender_time: dom.ruleTime.value,
        village: dom.ruleVillage.value,
        upgrade: dom.ruleUpgrade.value,
        stop_when_full: dom.ruleStopFull.checked,
        deployment: dom.ruleDeployment.value,
      };
      const res = await runAction(function (api) {
        return api.start(acc.index, dry, rules);
      });
      if (!extractError(res)) {
        clearRuleEdits(acc.index);
      }
    });

    dom.btnStop.addEventListener("click", function () {
      const acc = currentAccount();
      if (!acc || justSwapped()) {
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

    dom.btnRecord.addEventListener("click", openRecordModal);

    dom.btnEndRecord.addEventListener("click", function () {
      const acc = currentAccount();
      if (acc) {
        runAction(function (api) {
          return api.end_record(acc.index);
        });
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
        patch[key] = ungroupDigits(el.value);
        saveRulesPatch(patch, el);
      });
      el.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter") {
          const patch = {};
          patch[key] = ungroupDigits(el.value);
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
      const first = currentState && currentState.accounts ? currentState.accounts[0] : null;
      if (first) {
        runAction(function (api) {
          return api.set_rules(first.index, { auto_check_updates: dom.chkAutoUpdates.checked });
        });
      }
    });

    dom.btnCheckUpdates.addEventListener("click", function () {
      setText(dom.updateStatus, "Buscando…");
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
      dom.warningError.hidden = !err;
      if (err) {
        dom.warningError.textContent = err;
        return;
      }
      closeModal(dom.modalWarning);
      await refreshState();
    });

    dom.btnWarningCancel.addEventListener("click", function () {
      const api = getApi();
      if (api) {
        api.quit();
      }
    });

    dom.btnRecordCancel.addEventListener("click", function () {
      closeModal(dom.modalRecord);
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
        closeModal(dom.modalRecord);
        return;
      }
      closeModal(dom.modalRecord);
      await runAction(function (api) {
        return api.start_record(acc.index, name);
      });
    });

    dom.btnCloseCancel.addEventListener("click", function () {
      pendingCloseIndex = null;
      closeModal(dom.modalCloseAccount);
    });

    dom.btnCloseConfirm.addEventListener("click", async function () {
      const idx = pendingCloseIndex;
      pendingCloseIndex = null;
      closeModal(dom.modalCloseAccount);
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
        activeView = "account";
        renderLogsForSelected();
        render();
      }
    });

    dom.btnUpdateLater.addEventListener("click", function () {
      pendingUpdateInfo = null;
      closeModal(dom.modalUpdate);
    });

    dom.btnUpdateInstall.addEventListener("click", async function () {
      const info = pendingUpdateInfo;
      pendingUpdateInfo = null;
      closeModal(dom.modalUpdate);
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
      if (!dom.modalUpdate.hidden) { // the last in the page, so the one on top
        pendingUpdateInfo = null;
        closeModal(dom.modalUpdate);
      } else if (!dom.modalCloseAccount.hidden) {
        pendingCloseIndex = null;
        closeModal(dom.modalCloseAccount);
      } else if (!dom.modalRecord.hidden) {
        closeModal(dom.modalRecord);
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
    renderLogsForSelected();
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
