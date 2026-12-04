const checkpointSelect = document.querySelector("#checkpoint");
const loraStack = document.querySelector("#lora-stack");
const ratioBox = document.querySelector("#ratios");
const resolutionSelect = document.querySelector("#resolution");
const customWidth = document.querySelector("#custom-width");
const customHeight = document.querySelector("#custom-height");
const countInput = document.querySelector("#count");
const statusLine = document.querySelector("#status");
const form = document.querySelector("#composer");
const promptBox = document.querySelector("#prompt");
const negativeBox = document.querySelector("#negative");
const DEFAULT_NEGATIVE = "worst quality, low quality, bad anatomy, bad hands, missing fingers, extra digits, text, watermark, blurry, empty eyes, dull eyes, flat color";
negativeBox.value = DEFAULT_NEGATIVE;
const faceRefineToggle = document.querySelector("#face-refine");
const colorGradeToggle = document.querySelector("#color-grade-v5");
// 高級設定のスイッチは前回の状態を覚える（顔リファインは既定ON、色グレーディング V5 は既定OFF）。
let faceRefineOn = (() => { try { return localStorage.getItem("atelier.faceRefine") !== "0"; } catch (e) { return true; } })();
let colorGradeOn = (() => { try { return localStorage.getItem("atelier.colorGradeV5") === "1"; } catch (e) { return false; } })();
if (faceRefineToggle) {
  faceRefineToggle.checked = faceRefineOn;
  faceRefineToggle.addEventListener("change", () => {
    faceRefineOn = faceRefineToggle.checked;
    try { localStorage.setItem("atelier.faceRefine", faceRefineOn ? "1" : "0"); } catch (e) { /* 保存できなくても切り替えは効く */ }
  });
}
if (colorGradeToggle) {
  colorGradeToggle.checked = colorGradeOn;
  colorGradeToggle.addEventListener("change", () => {
    colorGradeOn = colorGradeToggle.checked;
    try { localStorage.setItem("atelier.colorGradeV5", colorGradeOn ? "1" : "0"); } catch (e) { /* 保存できなくても切り替えは効く */ }
  });
}
/* 最後に使ったモデル＋LoRAセット（強さ込み）を localStorage に残し、
   次に開いたとき初期表示へ復元する。保存は生成を実行したタイミングで行う。 */
const LAST_SET_KEY = "atelier.lastModelSet";
function saveLastUsedSet(settings) {
  try {
    localStorage.setItem(LAST_SET_KEY, JSON.stringify({
      checkpoint: settings.checkpoint,
      loras: (settings.loras || []).map((item) => ({ id: item.id, strength: item.strength })),
    }));
  } catch (e) { /* 保存できなくても生成は続く */ }
}
function restoreLastUsedSet(data) {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(LAST_SET_KEY) || "null"); } catch (e) { saved = null; }
  if (!saved) return;
  if (saved.checkpoint && data.checkpoints.some((item) => item.id === saved.checkpoint)) {
    checkpointSelect.value = saved.checkpoint;
    renderCheckpointCurrent();
  }
  if (Array.isArray(saved.loras)) {
    selectedLoras = saved.loras
      .filter((item) => item && data.loras.some((lora) => lora.id === item.id))
      .slice(0, 5)
      .map((item) => {
        const strength = Number(item.strength);
        return { id: item.id, strength: Number.isFinite(strength) ? strength : 0.8 };
      });
  }
}

const generateButton = document.querySelector("#generate");
const randomButton = document.querySelector("#random-prompt");
const gallery = document.querySelector("#gallery");
const outputDir = document.querySelector("#output-dir");
const openFolder = document.querySelector("#open-folder");
const progressWrap = document.querySelector("#progress-wrap");
const detail = document.querySelector("#detail");
const detailImage = document.querySelector("#detail-image");
const detailFacts = document.querySelector("#detail-facts");
const detailPrompt = document.querySelector("#detail-prompt");

const NAMED_SIZES = {
  note: [1280, 670],
  fhd: [1920, 1080],
  wqhd: [2560, 1440],
  "4k": [3840, 2160],
  "8k": [7680, 4320],
};

/* 幅が狭い縦画面と、高さが足りない横画面の両方をスマホ扱いする。 */
const phoneMedia = "(max-width: 800px), (max-height: 520px) and (max-width: 1100px) and (hover: none)";

let selectedRatio = "9:16";
let orientation = "portrait";
let applyingNamedSize = false;
let selectedCount = 1;
let selectedSteps = 28;
let ratioItems = [];
let checkpointItems = [];
let loraInfo = [];
let selectedLoras = [];
let appliedLoraNegativeKey = null;
const MAX_LORAS = 5;
const STEPS_CHOICES = [8, 20, 28];
let reuseSeed = null;
let outputFolder = "";
const stepsBox = document.querySelector("#steps");

// ---- ベースモデル（FLUX / SDXL / SD1.5 など）ごとの表示 ----
const BASE_ORDER_FALLBACK = [
  { id: "flux2", label: "FLUX.2" },
  { id: "flux", label: "FLUX.1" },
  { id: "sdxl", label: "SDXL" },
  { id: "sd3", label: "SD3" },
  { id: "sd2", label: "SD2.x" },
  { id: "sd15", label: "SD1.5" },
  { id: "unknown", label: "不明" },
];
let baseGroups = BASE_ORDER_FALLBACK;
let fluxDefaults = { steps: 20, guidance: 3.5 };
const fluxSection = document.querySelector("#flux-settings");
const fluxGuidance = document.querySelector("#flux-guidance");
const negativeNote = document.querySelector("#negative-flux-note");
const brandEyebrow = document.querySelector(".brand .eyebrow");

function baseOf(item) {
  return (item && item.base) || "unknown";
}

function baseLabel(base) {
  const found = baseGroups.find((group) => group.id === base);
  return found ? found.label : "不明";
}

function currentCheckpointBase() {
  return baseOf(checkpointItems.find((entry) => entry.id === checkpointSelect.value));
}

// サーバーと同じ考え方: はっきり別のベースモデル用と分かる LoRA だけを外す。
function loraFits(lora, checkpointBase = currentCheckpointBase()) {
  const loraBase = baseOf(lora);
  if (checkpointBase === "unknown" || loraBase === "unknown") return true;
  return checkpointBase === loraBase;
}

function groupByBase(items) {
  return baseGroups
    .map((group) => ({ ...group, items: items.filter((item) => baseOf(item) === group.id) }))
    .filter((group) => group.items.length);
}

function baseBadge(base) {
  const badge = document.createElement("span");
  badge.className = `base-badge base-${base}`;
  badge.textContent = baseLabel(base);
  return badge;
}

function groupHeading(text, note) {
  const heading = document.createElement("h3");
  heading.className = "picker-group";
  heading.textContent = text;
  if (note) {
    const small = document.createElement("small");
    small.textContent = note;
    heading.appendChild(small);
  }
  return heading;
}

function paintBaseUi() {
  const base = currentCheckpointBase();
  const item = checkpointItems.find((entry) => entry.id === checkpointSelect.value);
  const isFlux = base === "flux";
  // FLUX.1 と FLUX.2 Klein 蒸留版はネガティブを使わない。サーバーが uses_negative を返すときはそれに従う。
  const ignoresNegative = isFlux || (item && item.uses_negative === false);
  if (brandEyebrow) brandEyebrow.textContent = baseLabel(base) === "不明" ? "MODEL" : baseLabel(base);
  if (fluxSection) fluxSection.hidden = !isFlux;
  if (negativeNote) {
    negativeNote.hidden = !ignoresNegative;
    negativeNote.textContent = `${item ? item.name : "このモデル"} ではこの欄は使われません。`;
  }
}

function fluxGuidanceValue() {
  const value = Number(fluxGuidance && fluxGuidance.value);
  if (!Number.isFinite(value)) return fluxDefaults.guidance;
  return Math.min(10, Math.max(0, value));
}

function addLora(id) {
  if (!id || selectedLoras.some((item) => item.id === id)) return;
  if (selectedLoras.length >= MAX_LORAS) {
    statusLine.classList.add("error");
    statusLine.textContent = "LoRA は同時に 5 つまでです。";
    return;
  }
  selectedLoras.push({ id, strength: 1 });
  renderLoraStack();
}

window.chooseLoraForCreate = function (id, name) {
  const known = loraById(id);
  if (known && !loraFits(known)) {
    statusLine.classList.add("error");
    statusLine.textContent = "今の基礎モデルでは、この LoRA は使えません。";
    return false;
  }
  if (!selectedLoras.some((entry) => entry.id === id)) {
    if (selectedLoras.length >= MAX_LORAS) selectedLoras.shift();
    selectedLoras.push({ id, strength: 1 });
  }
  renderLoraStack();
  paintTriggers();
  statusLine.classList.remove("error");
  statusLine.textContent = `${name || "LoRA"} を選びました。`;
  promptBox.focus();
  return true;
};

window.reloadLoraWords = async function () {
  const response = await fetch("/api/options");
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.ready || !Array.isArray(data.loras)) return;
  loraInfo = data.loras.map((item) => ({ ...item, kind: "loras" }));
  renderLoraStack();
  paintTriggers();
};
promptBox.addEventListener("input", paintTriggers);

function loraById(id) {
  return loraInfo.find((item) => item.id === id);
}

function characterHints() {
  return selectedLoras.flatMap((item) => {
    const info = loraById(item.id);
    const first = info && Array.isArray(info.triggers) ? info.triggers[0] : "";
    return first ? [first] : [];
  });
}

function shortLabel(text) {
  return text.length > 18 ? `${text.slice(0, 16)}...` : text;
}

function uniqueWords(words) {
  const unique = [];
  const seen = new Set();
  (Array.isArray(words) ? words : []).forEach((text) => {
    const word = String(text || "").trim();
    if (!word || seen.has(word)) return;
    seen.add(word);
    unique.push(word);
  });
  return unique;
}

function boundaryBefore(source, index) {
  if (index === 0) return true;
  let cursor = index - 1;
  while (cursor >= 0 && source[cursor] === " ") cursor -= 1;
  return cursor >= 0 && source[cursor] === ",";
}

function boundaryAfter(source, index) {
  if (index === source.length) return true;
  let cursor = index;
  while (cursor < source.length && source[cursor] === " ") cursor += 1;
  return cursor === source.length || source[cursor] === ",";
}

function findTag(source, word) {
  let from = 0;
  while (from <= source.length) {
    const index = source.indexOf(word, from);
    if (index < 0) return -1;
    const end = index + word.length;
    if (boundaryBefore(source, index) && boundaryAfter(source, end)) return index;
    from = index + 1;
  }
  return -1;
}

function wordInPrompt(source, word) {
  return Boolean(word) && findTag(source, word) >= 0;
}

function removeTag(source, word) {
  const index = findTag(source, word);
  if (index < 0) return null;
  const before = source.slice(0, index);
  const after = source.slice(index + word.length);
  if (/,\s*$/.test(before)) return `${before.replace(/,\s*$/, "")}${after}`;
  if (/^\s*,\s*/.test(after)) return `${before}${after.replace(/^\s*,\s*/, "")}`;
  return `${before}${after}`;
}

function removeWord(source, word) {
  let current = source;
  let next = removeTag(current, word);
  while (next !== null) {
    current = next;
    next = removeTag(current, word);
  }
  return current.replace(/\s+,/g, ",").replace(/,\s*,/g, ",").replace(/^[\s,]+|[\s,]+$/g, "").replace(/,\s*/g, ", ");
}

function finishPrompt(value) {
  promptBox.value = value;
  paintTriggers();
  if (window.matchMedia(phoneMedia).matches) {
    promptBox.blur();
    setTimeout(() => promptBox.blur(), 0);
    return;
  }
  promptBox.focus();
}

function toggleTrigger(text) {
  const word = String(text || "").trim();
  if (!word) return;
  const source = promptBox.value.trim();
  if (wordInPrompt(source, word)) {
    finishPrompt(removeWord(source, word));
    return;
  }
  finishPrompt(source ? `${source}, ${word}` : word);
}

function toggleTriggerGroup(words) {
  const unique = uniqueWords(words);
  if (!unique.length) return;
  const source = promptBox.value.trim();
  const allIn = unique.every((word) => wordInPrompt(source, word));
  if (allIn) {
    const longestFirst = unique.slice().sort((left, right) => right.length - left.length);
    finishPrompt(longestFirst.reduce((current, word) => removeWord(current, word), source));
    return;
  }
  const missing = unique.filter((word) => !wordInPrompt(source, word));
  finishPrompt(missing.reduce((current, word) => (current ? `${current}, ${word}` : word), source));
}

function paintTriggers() {
  const source = promptBox.value;
  document.querySelectorAll(".lora-card .trigger, #extra-word-list .trigger").forEach((button) => {
    button.setAttribute("aria-pressed", String(wordInPrompt(source, button.dataset.trigger)));
  });
  document.querySelectorAll(".trigger-all").forEach((button) => {
    let words = [];
    try {
      words = JSON.parse(button.dataset.words || "[]");
    } catch (error) {
      words = [];
    }
    button.setAttribute("aria-pressed", String(words.length > 0 && words.every((word) => wordInPrompt(source, word))));
  });
}

function renderExtraWords(words) {
  const list = document.querySelector("#extra-word-list");
  const empty = document.querySelector("#extra-word-empty");
  list.replaceChildren();
  const items = Array.isArray(words) ? words : [];
  empty.hidden = items.length > 0;
  items.forEach((text) => {
    const item = document.createElement("span");
    item.className = "extra-item";
    const button = document.createElement("button");
    button.type = "button";
    button.className = "trigger";
    button.dataset.trigger = text;
    button.textContent = text;
    button.addEventListener("click", () => toggleTrigger(text));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "extra-remove";
    remove.setAttribute("aria-label", "この言葉を一覧から外す");
    remove.textContent = "×";
    remove.addEventListener("click", () => saveExtraWord(text, true));
    item.append(button, remove);
    list.appendChild(item);
  });
  paintTriggers();
}

async function saveExtraWord(word, remove) {
  const note = document.querySelector("#extra-word-note");
  const input = document.querySelector("#extra-word-input");
  note.classList.remove("is-error");
  note.textContent = remove ? "外しています..." : "登録しています...";
  try {
    const response = await fetch("/api/extra-words", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(remove ? { word, remove: true } : { word }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "言葉を保存できませんでした。");
    if (!remove) input.value = "";
    renderExtraWords(data.extra_words);
    note.classList.remove("is-error");
    note.textContent = remove
      ? "一覧から外しました。描きたい内容に入っている文は、そのまま残ります。"
      : "1つのボタンとして登録しました。押すと、この言葉がまとめて入ります。";
  } catch (error) {
    note.classList.add("is-error");
    note.textContent = error.message;
  }
}

document.querySelector("#extra-word-save").addEventListener("click", () => {
  saveExtraWord(document.querySelector("#extra-word-input").value, false);
});
document.querySelector("#extra-word-input").addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  saveExtraWord(document.querySelector("#extra-word-input").value, false);
});

const checkpointCurrent = document.querySelector("#checkpoint-current");
const picker = document.querySelector("#picker");
const pickerGrid = document.querySelector("#picker-grid");
const pickerTitle = document.querySelector("#picker-title");
const cardEditor = document.querySelector("#card-editor");
const cardForm = document.querySelector("#card-form");
const cardHeading = document.querySelector("#card-heading");
const cardFile = document.querySelector("#card-file");
const cardUrl = document.querySelector("#card-url");

function modelTile(item, pressed, onPick, options = {}) {
  const tile = document.createElement("div");
  tile.className = "model-tile";
  if (pressed) tile.classList.add("is-selected");
  if (options.disabled) tile.classList.add("is-disabled");
  const hit = document.createElement("button");
  hit.type = "button";
  hit.className = "tile-hit";
  hit.setAttribute("aria-pressed", String(pressed));
  hit.setAttribute("aria-label", item.name);
  if (item.preview) {
    const image = document.createElement("img");
    image.src = item.preview;
    image.alt = "";
    hit.appendChild(image);
  } else {
    const fallback = document.createElement("span");
    fallback.className = "tile-fallback";
    fallback.textContent = item.name.slice(0, 2);
    hit.appendChild(fallback);
  }
  const name = document.createElement("span");
  name.className = "tile-name";
  name.textContent = item.name;
  hit.appendChild(name);
  hit.appendChild(baseBadge(baseOf(item)));
  if (options.disabled) {
    hit.disabled = true;
    hit.title = options.disabledReason || "";
  } else {
    hit.addEventListener("click", onPick);
  }
  tile.appendChild(hit);
  const actions = document.createElement("div");
  actions.className = "tile-actions";
  if (item.url) {
    const detail = document.createElement("a");
    detail.className = "tile-detail";
    detail.href = item.url;
    detail.target = "_blank";
    detail.rel = "noopener noreferrer";
    detail.textContent = "詳細";
    actions.appendChild(detail);
  }
  const thumb = document.createElement("button");
  thumb.type = "button";
  thumb.className = "tile-thumb";
  thumb.textContent = "サムネ";
  thumb.addEventListener("click", (event) => {
    event.stopPropagation();
    openCardEditor(item);
  });
  actions.appendChild(thumb);
  tile.appendChild(actions);
  return tile;
}

function renderCheckpointCurrent() {
  checkpointCurrent.replaceChildren();
  const item = checkpointItems.find((entry) => entry.id === checkpointSelect.value);
  if (!item) return;
  const card = document.createElement("div");
  card.className = "current-model";
  if (item.preview) {
    const image = document.createElement("img");
    image.src = item.preview;
    image.alt = "";
    card.appendChild(image);
  } else {
    const fallback = document.createElement("span");
    fallback.className = "current-fallback";
    fallback.textContent = item.name.slice(0, 2);
    card.appendChild(fallback);
  }
  const name = document.createElement("strong");
  name.textContent = item.name;
  name.appendChild(baseBadge(baseOf(item)));
  const button = document.createElement("button");
  button.type = "button";
  button.className = "switch-model";
  button.textContent = "切り替え";
  button.addEventListener("click", () => openPicker("checkpoints"));
  card.append(name, button);
  checkpointCurrent.appendChild(card);
  paintBaseUi();
}

function renderPicker() {
  if (!picker.open) return;
  pickerGrid.replaceChildren();
  if (picker.dataset.kind === "checkpoints") {
    const current = checkpointSelect.value;
    groupByBase(checkpointItems).forEach((group) => {
      pickerGrid.appendChild(groupHeading(group.label, `${group.items.length}件`));
      group.items.forEach((item) => {
        pickerGrid.appendChild(modelTile(item, item.id === current, () => {
          checkpointSelect.value = item.id;
          renderCheckpointCurrent();
          renderLoraStack();
          picker.close();
        }));
      });
    });
    return;
  }
  const used = new Set(selectedLoras.map((item) => item.id));
  const checkpointBase = currentCheckpointBase();
  const groups = groupByBase(loraInfo);
  const fitting = groups.filter((group) => group.items.some((item) => loraFits(item, checkpointBase)));
  const other = groups.filter((group) => !group.items.some((item) => loraFits(item, checkpointBase)));
  fitting.forEach((group) => {
    pickerGrid.appendChild(groupHeading(group.label, `${group.items.length}件`));
    group.items.forEach((item) => {
      pickerGrid.appendChild(modelTile(item, used.has(item.id), () => addLora(item.id)));
    });
  });
  other.forEach((group) => {
    pickerGrid.appendChild(groupHeading(group.label, `今の基礎モデル（${baseLabel(checkpointBase)}）では使えません`));
    group.items.forEach((item) => {
      pickerGrid.appendChild(modelTile(item, used.has(item.id), () => {}, {
        disabled: true,
        disabledReason: `${baseLabel(baseOf(item))} 用の LoRA です。${baseLabel(checkpointBase)} では使えません。`,
      }));
    });
  });
}

function openPicker(kind) {
  picker.dataset.kind = kind;
  pickerTitle.textContent = kind === "checkpoints" ? "基礎モデル" : "LoRA を追加";
  if (!picker.open) picker.showModal();
  renderPicker();
}

function closePicker() {
  if (picker.open) picker.close();
}

document.querySelector("#lora-add").addEventListener("click", () => openPicker("loras"));
document.querySelector("#picker-close").addEventListener("click", closePicker);
document.querySelector("#picker-scrim").addEventListener("click", closePicker);

function openCardEditor(item) {
  cardEditor.dataset.kind = item.kind;
  cardEditor.dataset.id = item.id;
  cardHeading.textContent = item.name;
  cardUrl.value = item.url || "";
  cardFile.value = "";
  document.querySelector("#card-error").hidden = true;
  if (!cardEditor.open) cardEditor.showModal();
}

cardForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const kind = cardEditor.dataset.kind;
  const id = cardEditor.dataset.id;
  const body = new FormData();
  body.set("kind", kind);
  body.set("id", id);
  body.set("url", cardUrl.value.trim());
  if (cardFile.files[0]) body.set("image", cardFile.files[0]);
  cardForm.querySelector("#card-save").disabled = true;
  try {
    const response = await fetch("/api/model-card", { method: "POST", body });
    const data = await response.json();
    const cardError = document.querySelector("#card-error");
    if (!response.ok) {
      cardError.hidden = false;
      cardError.textContent = data.error || "保存できませんでした。";
      return;
    }
    const list = kind === "checkpoints" ? checkpointItems : loraInfo;
    const item = list.find((entry) => entry.id === id);
    if (item) {
      item.preview = data.preview || "";
      item.url = data.url || "";
    }
    renderCheckpointCurrent();
    renderLoraStack();
    cardEditor.close();
    statusLine.classList.remove("error");
    statusLine.textContent = "サムネイルを保存しました。";
  } catch (error) {
    const cardError = document.querySelector("#card-error");
    cardError.hidden = false;
    cardError.textContent = error.message;
  } finally {
    cardForm.querySelector("#card-save").disabled = false;
  }
});
document.querySelector("#card-cancel").addEventListener("click", () => cardEditor.close());

function triggerSection(title, actionLabel, insertWords, chipWords) {
  const section = document.createElement("div");
  const head = document.createElement("div");
  head.className = "trigger-head";
  const label = document.createElement("span");
  label.textContent = title;
  const action = document.createElement("button");
  action.type = "button";
  action.className = "trigger-all";
  action.textContent = actionLabel;
  action.dataset.words = JSON.stringify(uniqueWords(insertWords));
  action.addEventListener("click", () => toggleTriggerGroup(insertWords));
  head.append(label, action);
  const list = document.createElement("div");
  list.className = "trigger-list";
  chipWords.forEach((text) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "trigger";
    button.dataset.trigger = text;
    button.title = text;
    button.textContent = `${shortLabel(text)} ↑`;
    button.addEventListener("click", () => toggleTrigger(text));
    list.appendChild(button);
  });
  section.append(head, list);
  return section;
}

function renderLoraStack() {
  loraStack.replaceChildren();
  selectedLoras.forEach((item, index) => {
    const info = loraById(item.id);
    const name = info ? info.name : item.id;
    const card = document.createElement("div");
    card.className = "lora-card";
    const top = document.createElement("div");
    top.className = info && info.preview ? "lora-top" : "lora-top no-preview";
    if (info && info.preview) {
      const image = document.createElement("img");
      image.src = info.preview;
      image.alt = name;
      top.appendChild(image);
    }
    const title = document.createElement("div");
    const strong = document.createElement("strong");
    strong.textContent = name;
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "lora-remove";
    remove.setAttribute("aria-label", `${name} を外す`);
    remove.textContent = "×";
    remove.addEventListener("click", () => {
      selectedLoras.splice(index, 1);
      renderLoraStack();
    });
    strong.appendChild(baseBadge(baseOf(info)));
    title.append(strong, remove);
    top.appendChild(title);
    card.appendChild(top);
    if (info && !loraFits(info)) {
      card.classList.add("is-unfit");
      const warn = document.createElement("p");
      warn.className = "lora-unfit";
      warn.textContent = `${baseLabel(baseOf(info))} 用なので、今の基礎モデル（${baseLabel(currentCheckpointBase())}）では使われません。`;
      card.appendChild(warn);
    }

    const row = document.createElement("div");
    row.className = "strength-row";
    const range = document.createElement("input");
    range.type = "range";
    range.min = "0";
    range.max = "2";
    range.step = "0.1";
    range.value = String(item.strength);
    range.setAttribute("aria-label", `${name} の強さ`);
    const number = document.createElement("input");
    number.type = "number";
    number.min = "0";
    number.max = "2";
    number.step = "0.1";
    number.value = Number(item.strength).toFixed(1);
    number.setAttribute("aria-label", `${name} の強さの数値`);
    const setStrength = (value) => {
      const next = Math.min(2, Math.max(0, Number(value) || 0));
      item.strength = next;
      range.value = String(next);
      number.value = next.toFixed(1);
    };
    range.addEventListener("input", () => setStrength(range.value));
    number.addEventListener("input", () => setStrength(number.value));
    row.append(range, number);
    card.appendChild(row);
    card.appendChild(loraNegativeSection(item.id, name, info && info.negative ? info.negative : ""));

    const triggers = info && info.triggers ? info.triggers : [];
    const shared = info && info.shared ? info.shared : [];
    const outfits = info && info.outfits ? info.outfits : [];
    if (triggers.length) {
      card.append(triggerSection("Trigger Words", "すべて使用", triggers, triggers));
    }
    if (shared.length) {
      card.append(triggerSection("見た目", "まとめて入れる", [...triggers, ...shared], shared));
    }
    outfits.forEach((outfit) => {
      const words = outfit.triggers || [];
      card.append(triggerSection(
        outfit.name,
        "この衣装",
        [...triggers, ...shared, ...words],
        words,
      ));
    });
    card.appendChild(loraTriggerEditor(item.id, name, info));
    loraStack.appendChild(card);
  });
  applyLoraNegative();
  renderPicker();
  paintTriggers();
}

function loraTriggerEditor(id, name, info) {
  const details = document.createElement("details");
  details.className = "lora-trigger-edit";
  const summary = document.createElement("summary");
  const extras = info && Array.isArray(info.extra_triggers) ? info.extra_triggers : [];
  summary.textContent = extras.length ? `呼び方を登録（${extras.length}）` : "呼び方を登録";
  const nameForm = document.createElement("form");
  nameForm.className = "made-add";
  const nameInput = document.createElement("input");
  nameInput.type = "text";
  nameInput.maxLength = 40;
  nameInput.value = name || "";
  nameInput.placeholder = "表示名";
  nameInput.setAttribute("aria-label", "表示名");
  const nameSave = document.createElement("button");
  nameSave.type = "submit";
  nameSave.textContent = "名前を保存";
  nameForm.append(nameInput, nameSave);
  nameForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const text = nameInput.value.trim();
    if (!text) {
      note.classList.add("is-error");
      note.textContent = "表示名を入力してください。";
      return;
    }
    nameSave.disabled = true;
    note.classList.remove("is-error");
    note.textContent = "表示名を保存しています...";
    try {
      const response = await fetch("/api/train/name", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, name: text }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "保存できませんでした。");
      const target = loraById(id);
      if (target) target.name = data.name || text;
      renderLoraStack();
      statusLine.classList.remove("error");
      statusLine.textContent = `表示名を「${data.name || text}」にしました。`;
    } catch (error) {
      note.classList.add("is-error");
      note.textContent = error.message;
      nameSave.disabled = false;
    }
  });
  const words = document.createElement("div");
  words.className = "made-words";
  const form = document.createElement("form");
  form.className = "made-add";
  const input = document.createElement("input");
  input.type = "text";
  input.maxLength = 80;
  input.placeholder = "足したい呼び方";
  input.setAttribute("aria-label", `${name} に足す呼び方`);
  const save = document.createElement("button");
  save.type = "submit";
  save.textContent = "登録";
  const note = document.createElement("p");
  note.className = "hint made-note";
  note.textContent = "外から入れた LoRA にも使えます。登録した言葉は、この LoRA のボタンになります。ファイル自体は変わりません。";
  const paint = (list) => {
    words.replaceChildren();
    summary.textContent = list.length ? `呼び方を登録（${list.length}）` : "呼び方を登録";
    list.forEach((text) => {
      const chip = document.createElement("span");
      chip.className = "made-word";
      const label = document.createElement("span");
      label.textContent = text;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", `${text} を外す`);
      remove.addEventListener("click", () => send(text, true));
      chip.append(label, remove);
      words.append(chip);
    });
  };
  const send = async (word, remove) => {
    const text = String(word || "").trim();
    if (!text) {
      note.classList.add("is-error");
      note.textContent = "足したい呼び方を入力してください。";
      return;
    }
    save.disabled = true;
    note.classList.remove("is-error");
    note.textContent = remove ? "外しています..." : "登録しています...";
    try {
      const response = await fetch("/api/train/trigger", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, word: text, remove: Boolean(remove) }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "保存できませんでした。");
      const target = loraById(id);
      if (target) {
        target.triggers = data.triggers || [];
        target.extra_triggers = data.extra_triggers || [];
      }
      if (!remove) input.value = "";
      renderLoraStack();
      paintTriggers();
      statusLine.classList.remove("error");
      statusLine.textContent = remove
        ? `${name} から、その呼び方を外しました。`
        : `${name} に呼び方を登録しました。上のボタンからプロンプトへ入れられます。`;
    } catch (error) {
      note.classList.add("is-error");
      note.textContent = error.message;
      save.disabled = false;
    }
  };
  paint(extras);
  form.append(input, save);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    send(input.value, false);
  });
  details.append(summary, nameForm, words, form, note);
  return details;
}

function loraNegativeSection(id, name, saved) {
  const details = document.createElement("details");
  details.className = "lora-negative";
  const summary = document.createElement("summary");
  summary.textContent = saved.trim() ? "避けたい内容（このLoRA用）" : "避けたい内容";
  const box = document.createElement("textarea");
  box.rows = 3;
  box.value = saved;
  box.placeholder = "空のまま保存すると、いつもの文になります";
  box.setAttribute("aria-label", `${name} の避けたい内容`);
  const save = document.createElement("button");
  save.type = "button";
  save.className = "text-button";
  save.textContent = "このLoRAに保存";
  const note = document.createElement("p");
  note.className = "hint";
  note.textContent = "LoRA を1つだけ選んでいるときに、この文章が下の避けたい内容になります。2つ以上のときは、いつもの文です。空で保存すると、その1つのときもいつもの文です。";
  save.addEventListener("click", async () => {
    save.disabled = true;
    try {
      const response = await fetch("/api/lora-negative", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, negative: box.value }),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "保存できませんでした。");
      const info = loraById(id);
      if (info) info.negative = data.negative || "";
      appliedLoraNegativeKey = null;
      renderLoraStack();
      statusLine.classList.remove("error");
      statusLine.textContent = data.negative
        ? `${name} の避けたい内容を保存しました。`
        : `${name} は、いつもの避けたい内容を使います。`;
    } catch (error) {
      note.textContent = error.message;
      save.disabled = false;
    }
  });
  details.append(summary, box, save, note);
  return details;
}

function applyLoraNegative() {
  const only = selectedLoras.length === 1 ? loraById(selectedLoras[0].id) : null;
  const text = only && only.negative ? only.negative.trim() : "";
  const key = selectedLoras.length === 1
    ? `one\u0001${selectedLoras[0].id}\u0001${text}`
    : `many\u0001${selectedLoras.map((item) => item.id).join(",")}`;
  if (key === appliedLoraNegativeKey) return;
  appliedLoraNegativeKey = key;
  negativeBox.value = text || DEFAULT_NEGATIVE;
}

function choose(container, value, setter) {
  container.querySelectorAll(".choice").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.value === value));
  });
  setter(value);
}

function selectSteps(value) {
  const steps = Number(value);
  if (!STEPS_CHOICES.includes(steps)) return;
  if (!stepsBox) return;
  choose(stepsBox, String(steps), () => { selectedSteps = steps; });
}

if (stepsBox) {
  stepsBox.querySelectorAll(".choice").forEach((button) => {
    button.addEventListener("click", () => selectSteps(button.dataset.value));
  });
  selectSteps(selectedSteps);
}

function isNoteSize(width, height) {
  return (width === 1280 && height === 670) || (width === 670 && height === 1280);
}

function renderRatios(items, options = {}) {
  if (items && items.some((item) => item.width)) ratioItems = items;
  if (!ratioItems.some((item) => item.id === "note")) {
    const note = { id: "note", label: "noteアイキャッチ", width: 1280, height: 670, column: "full" };
    const customIndex = ratioItems.findIndex((item) => item.id === "custom");
    if (customIndex >= 0) ratioItems.splice(customIndex, 0, note);
    else ratioItems.push(note);
  }
  ratioBox.replaceChildren();
  ratioItems.forEach((item) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = item.column === "full" ? "choice full" : "choice";
    button.dataset.value = item.id;
    button.textContent = item.label;
    button.addEventListener("click", () => selectRatio(item.id));
    ratioBox.appendChild(button);
  });
  choose(ratioBox, selectedRatio, (value) => { selectedRatio = value; });
  if (!options.keepSize) applyRatioSize(selectedRatio);
}

function selectRatio(id) {
  choose(ratioBox, id, (value) => { selectedRatio = value; });
  applyRatioSize(id);
  resolutionSelect.value = id === "note" ? "note" : "";
  const item = ratioItems.find((entry) => entry.id === id);
  if (id === "note") paintOrientation("landscape");
  else if (item && (item.column === "portrait" || item.column === "landscape")) {
    paintOrientation(item.column);
  }
}

function paintOrientation(value) {
  orientation = value;
  document.querySelectorAll("[data-orient]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.orient === value));
  });
}

function applyNamedSize() {
  const pair = NAMED_SIZES[resolutionSelect.value];
  if (!pair) return;
  if (resolutionSelect.value === "note") {
    applyingNamedSize = true;
    selectRatio("note");
    applyingNamedSize = false;
    return;
  }
  const [wide, tall] = pair;
  applyingNamedSize = true;
  const width = orientation === "portrait" ? tall : wide;
  const height = orientation === "portrait" ? wide : tall;
  customWidth.step = width % 8 === 0 ? "8" : "1";
  customHeight.step = height % 8 === 0 ? "8" : "1";
  customWidth.value = String(width);
  customHeight.value = String(height);
  useCustomRatio();
  applyingNamedSize = false;
}

function rememberNamedSize() {
  const width = Number(customWidth.value);
  const height = Number(customHeight.value);
  const match = Object.entries(NAMED_SIZES).find(([, size]) => {
    return (width === size[0] && height === size[1]) || (width === size[1] && height === size[0]);
  });
  resolutionSelect.value = match ? match[0] : "";
  if (width !== height) paintOrientation(height > width ? "portrait" : "landscape");
}

document.querySelectorAll("[data-orient]").forEach((button) => {
  button.addEventListener("click", () => {
    paintOrientation(button.dataset.orient);
    applyNamedSize();
  });
});
resolutionSelect.addEventListener("change", applyNamedSize);

function applyRatioSize(id) {
  const item = ratioItems.find((entry) => entry.id === id);
  if (!item || !item.width || !item.height) return;
  const note = id === "note" || isNoteSize(item.width, item.height);
  customWidth.step = note || item.width % 8 ? "1" : "8";
  customHeight.step = note || item.height % 8 ? "1" : "8";
  customWidth.value = item.width;
  customHeight.value = item.height;
}

function clampCount() {
  const number = Math.round(Number(countInput.value));
  if (!Number.isFinite(number) || number < 1) countInput.value = "1";
  else if (number > 99) countInput.value = "99";
  else countInput.value = String(number);
  selectedCount = Number(countInput.value);
}

countInput.addEventListener("input", () => {
  if (countInput.value === "" || countInput.value === "-") return;
  const number = Number(countInput.value);
  if (!Number.isFinite(number)) return;
  if (number > 99) countInput.value = "99";
  if (number < 1) countInput.value = "1";
  selectedCount = Number(countInput.value);
});
countInput.addEventListener("change", clampCount);
function useCustomRatio() {
  choose(ratioBox, "custom", (value) => { selectedRatio = value; });
}
customWidth.addEventListener("input", () => {
  if (!applyingNamedSize) resolutionSelect.value = "";
  useCustomRatio();
});
customHeight.addEventListener("input", () => {
  if (!applyingNamedSize) resolutionSelect.value = "";
  useCustomRatio();
});

function snapSize(input) {
  if (input.value === "") return;
  const width = Number(customWidth.value);
  const height = Number(customHeight.value);
  if (isNoteSize(width, height)) {
    customWidth.step = "1";
    customHeight.step = "1";
    return;
  }
  let number = Math.round(Number(input.value) / 8) * 8;
  if (!Number.isFinite(number)) return;
  number = Math.min(7680, Math.max(512, number));
  input.value = String(number);
  input.step = "8";
}

customWidth.addEventListener("change", () => snapSize(customWidth));
customHeight.addEventListener("change", () => snapSize(customHeight));

async function loadOptions() {
  let data;
  try {
    const response = await fetch("/api/options");
    data = await response.json();
  } catch (error) {
    statusLine.textContent = "画面の準備に失敗しました。もう一度確認しています。";
    setTimeout(loadOptions, 2000);
    return;
  }
  if (data.output_dir) {
    outputFolder = data.output_dir;
    outputDir.textContent = "outputフォルダ";
  }
  renderExtraWords(data.extra_words);
  if (!data.ready) {
    statusLine.textContent = "画像エンジンを起動しています。30 秒ほど待ってください。";
    setTimeout(loadOptions, 2000);
    return;
  }
  if (Array.isArray(data.base_groups) && data.base_groups.length) baseGroups = data.base_groups;
  if (data.flux_defaults) {
    fluxDefaults = { ...fluxDefaults, ...data.flux_defaults };
    if (fluxGuidance && !fluxGuidance.dataset.touched) fluxGuidance.value = String(fluxDefaults.guidance);
  }
  checkpointItems = data.checkpoints.map((item) => ({ ...item, kind: "checkpoints" }));
  checkpointSelect.replaceChildren();
  groupByBase(checkpointItems).forEach((group) => {
    const optgroup = document.createElement("optgroup");
    optgroup.label = group.label;
    group.items.forEach((item) => {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.name;
      if (item.name === "AnimeMix v8") option.selected = true;
      optgroup.appendChild(option);
    });
    checkpointSelect.appendChild(optgroup);
  });
  if (!checkpointSelect.value && checkpointItems[0]) checkpointSelect.value = checkpointItems[0].id;
  renderCheckpointCurrent();
  loraInfo = data.loras.map((item) => ({ ...item, kind: "loras" }));
  selectedLoras = selectedLoras.filter((item) => data.loras.some((lora) => lora.id === item.id));
  if (!selectedLoras.length && data.loras.some((item) => item.id === "olivia_v2_character_e07.safetensors")) {
    selectedLoras = [{ id: "olivia_v2_character_e07.safetensors", strength: 0.8 }];
  }
  restoreLastUsedSet(data);
  renderLoraStack();
  renderRatios(data.ratios);
  statusLine.textContent = "準備できました。トリガーワードをクリックして、生成するを押してください。";
  /* 履歴フィードが先に組まれていたら、モデル名・LoRA名が解決できる状態で組み直す。 */
  if (typeof window.refreshHistoryFeed === "function") {
    window.refreshHistoryFeed(false);
  }
}

function currentSettings(seed) {
  clampCount();
  const checkpoint = checkpointSelect.selectedOptions[0];
  const loras = selectedLoras.map((item) => {
    const info = loraById(item.id);
    return {
      id: item.id,
      name: info ? info.name : item.id,
      strength: Number(item.strength),
    };
  });
  const first = loras[0];
  const ratioButton = ratioBox.querySelector(`[data-value="${selectedRatio}"]`);
  return {
    checkpoint: checkpointSelect.value,
    checkpointName: checkpoint ? checkpoint.textContent : "",
    loras,
    lora: first ? first.id : "",
    loraName: first ? first.name : "なし",
    strength: first ? first.strength : 1,
    prompt: promptBox.value,
    negative: negativeBox.value,
    ratio: selectedRatio,
    ratioLabel: ratioButton ? ratioButton.textContent : selectedRatio,
    width: Number(customWidth.value),
    height: Number(customHeight.value),
    count: selectedCount,
    steps: selectedSteps,
    seed,
    created: new Date().toLocaleString("ja-JP"),
    base: currentCheckpointBase(),
    guidance: currentCheckpointBase() === "flux" ? fluxGuidanceValue() : undefined,
  };
}

const MAX_QUEUE = 10;
const queue = [];
let polling = false;
const detailVary = document.querySelector("#detail-vary");
const detailExpand = document.querySelector("#detail-expand");
const detailPad = document.querySelector("#detail-pad");

function unfinishedJobs() {
  return queue.filter((job) => job.state === "queued" || job.state === "running");
}

function dropJob(entry) {
  const index = queue.indexOf(entry);
  if (index >= 0) queue.splice(index, 1);
}

async function postCancel(promptId) {
  const response = await fetch("/api/jobs/cancel", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ prompt_id: promptId }),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "取り消しできませんでした。");
  return data;
}

async function cancelQueuedJob(entry, drawing) {
  const question = drawing
    ? "いま描いている絵を止めますか？"
    : "この待ちを取り消しますか？";
  if (!window.confirm(question)) return;
  const previous = entry.state;
  entry.state = "cancelled";
  renderQueue();
  if (!entry.promptId) {
    dropJob(entry);
    statusLine.classList.remove("error");
    statusLine.textContent = "待ちを取り消しました。";
    renderQueue();
    return;
  }
  try {
    const data = await postCancel(entry.promptId);
    dropJob(entry);
    statusLine.classList.remove("error");
    statusLine.textContent = data.running ? "描いている絵を止めました。" : "待ちを取り消しました。";
  } catch (error) {
    entry.state = previous;
    if (!queue.includes(entry)) queue.push(entry);
    statusLine.classList.add("error");
    statusLine.textContent = error.message;
    if (entry.promptId) ensurePoller();
  }
  renderQueue();
}

function shortPrompt(text) {
  const flat = String(text || "").replace(/\s+/g, " ").trim();
  if (!flat) return "（文章なし）";
  return flat.length > 42 ? `${flat.slice(0, 42)}…` : flat;
}

/* 生成中・待ちのジョブは、フィード先頭のタスクカードとして出す（本家式）。
   旧 #progress-wrap は DOM に残すが、もう表示しない。 */
function syncFeedActive() {
  const wrap = document.querySelector("#feed-active");
  if (!wrap) return;
  const a = document.querySelector("#feed-queue");
  const b = document.querySelector("#feed-queue-ext");
  wrap.hidden = !((a && a.children.length) || (b && b.children.length));
}

function renderQueue() {
  const visible = queue.filter((job) => job.state === "queued" || job.state === "running" || job.state === "error");
  const box = document.querySelector("#feed-queue");
  if (box) {
    box.replaceChildren();
    for (const job of visible) {
      box.append(queueCard(job));
    }
  }
  syncFeedActive();
  const full = unfinishedJobs().length >= MAX_QUEUE;
  generateButton.disabled = full;
  detailVary.disabled = full;
  detailExpand.disabled = full;
  if (typeof window.feedScrollIfFollowing === "function") window.feedScrollIfFollowing(false);
}

/* タスクカードの共通部品（本家式: ピル＋プロンプト全文＋チップ列） */
function taskChips(items) {
  const row = document.createElement("div");
  row.className = "task-chips";
  for (const text of items.filter(Boolean)) {
    const chip = document.createElement("span");
    chip.className = "task-chip";
    chip.textContent = text;
    row.append(chip);
  }
  return row;
}
function remainText(job) {
  if (!job.max || !job.value) return "";
  const elapsed = (Date.now() - (job.startedAt || Date.now())) / 1000;
  if (elapsed <= 0 || job.value < 2) return "";
  const remain = (elapsed / job.value) * (job.max - job.value);
  if (!isFinite(remain) || remain <= 0) return "";
  const mins = Math.max(1, Math.ceil(remain / 60));
  return `準備完了まであと約${mins}分`;
}

function queueCard(job) {
  const settings = job.settings || {};
  const card = document.createElement("article");
  card.className = "task-card queue-card";
  const head = document.createElement("div");
  head.className = "task-head";
  const badge = document.createElement("span");
  badge.className = "kind-badge static";
  badge.textContent = settings.kindLabel && settings.kindLabel.includes("動画") ? "動画" : "画像";
  const copy = document.createElement("div");
  copy.className = "task-copy";
  const promptLine = document.createElement("p");
  promptLine.className = "task-prompt";
  promptLine.textContent = settings.prompt || "";
  copy.append(promptLine);
  head.append(badge, copy);
  head.append(taskChips([
    settings.checkpointName || "",
    ...((settings.loras || []).map((item) => item.name || item.id)),
    settings.width && settings.height ? `${settings.width} x ${settings.height}px` : "",
  ]));
  card.append(head);
  const waiting = unfinishedJobs();
  const place = waiting.indexOf(job);
  if (job.state === "error") {
    card.classList.add("is-failed");
    const reason = document.createElement("p");
    reason.className = "queue-error";
    reason.textContent = job.error || "生成に失敗しました。";
    card.append(reason);
    const acts = document.createElement("div");
    acts.className = "task-actions";
    const reedit = document.createElement("button");
    reedit.type = "button";
    reedit.className = "task-act";
    reedit.textContent = "再編集";
    reedit.addEventListener("click", () => {
      applySettings(job.settings);
      statusLine.classList.remove("error");
      statusLine.textContent = "失敗したタスクの設定を戻しました。直して、もう一度「生成する」を押してください。";
    });
    const regen = document.createElement("button");
    regen.type = "button";
    regen.className = "task-act";
    regen.textContent = "再生成";
    regen.addEventListener("click", () => {
      if (!job.payload) return;
      dropJob(job);
      startJob(job.payload, job.settings);
    });
    const close = document.createElement("button");
    close.type = "button";
    close.className = "task-act";
    close.textContent = "閉じる";
    close.addEventListener("click", () => {
      dropJob(job);
      renderQueue();
    });
    acts.append(reedit, regen, close);
    card.append(acts);
    return card;
  }
  const drawing = place === 0;
  const statusRow = document.createElement("div");
  statusRow.className = "queue-statusrow";
  const label = document.createElement("p");
  label.className = "queue-status";
  if (!drawing) {
    label.append(document.createTextNode("開始待ち"));
    const dots = document.createElement("span");
    dots.className = "dots";
    label.append(dots);
  } else if (job.max > 0) {
    const pct = Math.round((job.value / job.max) * 100);
    label.textContent = `タスク進行中 ${pct}%`;
    const remain = remainText(job);
    if (remain) {
      const remainSpan = document.createElement("span");
      remainSpan.className = "queue-remain";
      remainSpan.textContent = remain;
      label.append(remainSpan);
    }
  } else {
    label.append(document.createTextNode(job.stage || "タスク進行中"));
    const dots = document.createElement("span");
    dots.className = "dots";
    label.append(dots);
  }
  const cancel = document.createElement("button");
  cancel.type = "button";
  cancel.className = "queue-cancel-btn";
  cancel.textContent = "キャンセル";
  cancel.addEventListener("click", () => cancelQueuedJob(job, drawing));
  statusRow.append(label, cancel);
  card.append(statusRow);
  if (drawing) {
    const track = document.createElement("div");
    track.className = "progress-track";
    const bar = document.createElement("div");
    bar.className = "queue-bar";
    if (job.max > 0) {
      bar.style.width = `${Math.round((job.value / job.max) * 100)}%`;
    } else {
      bar.classList.add("indeterminate");
    }
    track.appendChild(bar);
    card.append(track);
  }
  return card;
}

/* ---- 外部ジョブ（エージェント API 等）の進行をフィード先頭へ ----
   生成画面が見えている間だけ /api/jobs を読み、自分のキューと重ならない
   ジョブをタスクカードで出す。消えたら終わった合図として履歴を取り直す。 */
const extSeen = new Map();
const extFailedJobs = new Map();

function extJobCard(job, failed) {
  const summary = job.summary || {};
  const card = document.createElement("article");
  card.className = "task-card queue-card" + (failed ? " is-failed" : "");
  const head = document.createElement("div");
  head.className = "task-head";
  const badge = document.createElement("span");
  badge.className = "kind-badge static";
  badge.textContent = summary.mode === "video" ? "動画" : "画像";
  const copy = document.createElement("div");
  copy.className = "task-copy";
  const promptLine = document.createElement("p");
  promptLine.className = "task-prompt";
  promptLine.textContent = summary.prompt || "（プロンプト不明）";
  copy.append(promptLine);
  head.append(badge, copy);
  const ckptInfo = checkpointItems.find((item) => item.id === summary.checkpoint);
  head.append(taskChips([
    ckptInfo ? ckptInfo.name : String(summary.checkpoint || "").replace(/\.safetensors$/i, ""),
    summary.width && summary.height ? `${summary.width} x ${summary.height}px` : "",
    job.source === "muse" ? "エージェント" : "スタジオ",
  ]));
  card.append(head);
  if (failed) {
    const reason = document.createElement("p");
    reason.className = "queue-error";
    reason.textContent = job.error || "生成に失敗しました。";
    card.append(reason);
    const acts = document.createElement("div");
    acts.className = "task-actions";
    const close = document.createElement("button");
    close.type = "button";
    close.className = "task-act";
    close.textContent = "閉じる";
    close.addEventListener("click", () => {
      extFailedJobs.delete(job.prompt_id);
      card.remove();
      syncFeedActive();
    });
    acts.append(close);
    card.append(acts);
    return card;
  }
  const statusRow = document.createElement("div");
  statusRow.className = "queue-statusrow";
  const label = document.createElement("p");
  label.className = "queue-status";
  if (job.state === "queued") {
    label.append(document.createTextNode("開始待ち"));
    const dots = document.createElement("span");
    dots.className = "dots";
    label.append(dots);
  } else if (job.max > 0) {
    label.textContent = `タスク進行中 ${Math.round((job.value / job.max) * 100)}%`;
  } else {
    label.append(document.createTextNode(job.stage || "タスク進行中"));
    const dots = document.createElement("span");
    dots.className = "dots";
    label.append(dots);
  }
  statusRow.append(label);
  card.append(statusRow);
  if (job.state === "running") {
    const track = document.createElement("div");
    track.className = "progress-track";
    const bar = document.createElement("div");
    bar.className = "queue-bar";
    if (job.max > 0) {
      bar.style.width = `${Math.round((job.value / job.max) * 100)}%`;
    } else {
      bar.classList.add("indeterminate");
    }
    track.appendChild(bar);
    card.append(track);
  }
  return card;
}

async function pollExtJobs() {
  const view = document.body.dataset.view;
  if (view && view !== "create") return;
  let data;
  try {
    const response = await fetch("/api/jobs");
    if (!response.ok) return;
    data = await response.json();
  } catch (error) {
    return;
  }
  const box = document.querySelector("#feed-queue-ext");
  if (!box) return;
  const ownIds = new Set(queue.map((job) => job.promptId).filter(Boolean));
  const jobs = (data.jobs || []).filter((job) => !ownIds.has(job.prompt_id));
  const currentIds = new Set();
  box.replaceChildren();
  for (const job of jobs) {
    currentIds.add(job.prompt_id);
    if (job.state === "error") {
      if (!extFailedJobs.has(job.prompt_id)) extFailedJobs.set(job.prompt_id, job);
      continue;
    }
    box.append(extJobCard(job, false));
  }
  for (const job of extFailedJobs.values()) {
    box.append(extJobCard(job, true));
  }
  let finishedAny = false;
  for (const id of extSeen.keys()) {
    if (!currentIds.has(id) && !extFailedJobs.has(id)) finishedAny = true;
  }
  extSeen.clear();
  for (const job of jobs) extSeen.set(job.prompt_id, job.state);
  syncFeedActive();
  if (typeof window.feedScrollIfFollowing === "function") window.feedScrollIfFollowing(false);
  if (finishedAny && typeof window.refreshHistoryFeed === "function") {
    window.refreshHistoryFeed(true);
  }
}
setInterval(() => { pollExtJobs().catch(() => {}); }, 3000);

randomButton.addEventListener("click", async () => {
  randomButton.disabled = true;
  try {
    const response = await fetch("/api/random-prompt", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt: promptBox.value,
        hints: characterHints(),
        loras: selectedLoras.filter((item) => {
          const info = loraById(item.id);
          return !info || loraFits(info);
        }).map((item) => item.id),
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "プロンプトを組めませんでした。");
    promptBox.value = data.prompt || "";
    paintTriggers();
    statusLine.classList.remove("error");
    statusLine.textContent = data.source_count
      ? `最近の ${data.source_count} 枚から、言葉を組み替えました。直してから生成しても大丈夫です。`
      : "まだ絵が少ないので、追加ワードから言葉を選びました。";
  } catch (error) {
    statusLine.classList.add("error");
    statusLine.textContent = error.message;
  } finally {
    randomButton.disabled = false;
  }
});

function startJob(payload, settings) {
  if (unfinishedJobs().length >= MAX_QUEUE) {
    statusLine.classList.add("error");
    statusLine.textContent = "待ちは 10 件までです。描き終わるまで、追加は待ってください。";
    renderQueue();
    return false;
  }
  const entry = {
    settings,
    payload,
    promptId: "",
    state: "queued",
    stage: "準備しています",
    value: 0,
    max: 0,
    error: "",
    lastMark: "",
    lastChange: Date.now(),
    startedAt: Date.now(),
  };
  queue.push(entry);
  statusLine.classList.remove("error");
  const waitingNote = {
    vary: "似た絵を待ちに入れました。",
    expand: "背景を広げる絵を待ちに入れました。",
  };
  const ahead = unfinishedJobs().length;
  statusLine.textContent = ahead === 1
    ? `${waitingNote[payload.mode] || "待ちに入れました。"} モデルの読み込み中はバーが動き、描き始めるとステップが進みます。`
    : `${waitingNote[payload.mode] || "待ちに入れました。"} いま ${ahead} 件並んでいます。絵は 1 件ずつ描きます。`;
  renderQueue();
  if (typeof window.feedScrollIfFollowing === "function") window.feedScrollIfFollowing(true);
  if (payload.mode !== "create") setSheet(false);
  sendJob(entry, payload);
  return true;
}

async function sendJob(entry, payload) {
  try {
    const response = await fetch(payload.mode === "video" ? "/api/video/generate" : "/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "生成を開始できませんでした。");
    entry.promptId = data.prompt_id;
    if (entry.state === "cancelled") {
      try {
        await postCancel(entry.promptId);
      } catch (error) {
        entry.state = "queued";
        queue.push(entry);
        statusLine.classList.add("error");
        statusLine.textContent = error.message;
        ensurePoller();
        renderQueue();
      }
      return;
    }
    entry.settings.seed = data.seed;
    if (data.width && data.height) {
      entry.settings.width = data.width;
      entry.settings.height = data.height;
    }
    if (payload.mode === "expand") {
      entry.settings.ratio = "custom";
      entry.settings.ratioLabel = `${entry.settings.width}×${entry.settings.height}`;
    }
    ensurePoller();
  } catch (error) {
    if (entry.state === "cancelled") return;
    entry.state = "error";
    entry.error = error.message;
    statusLine.classList.add("error");
    statusLine.textContent = error.message;
    renderQueue();
  }
}

let genMode = "image";
const modeImageButton = document.querySelector("#mode-image");
const modeVideoButton = document.querySelector("#mode-video");
const videoSettingsPanel = document.querySelector("#video-settings");
const genEyebrow = document.querySelector(".brand .eyebrow");
const vsizeGroup = document.querySelector("#vsize");
const vlengthGroup = document.querySelector("#vlength");
function pickChoice(group, button) {
  group.querySelectorAll(".choice").forEach((item) => item.setAttribute("aria-pressed", item === button ? "true" : "false"));
}
function chosenChoice(group) {
  return group.querySelector('.choice[aria-pressed="true"]') || group.querySelector(".choice");
}
const vmodeGroup = document.querySelector("#vmode");
const vstartBlock = document.querySelector("#vstart");
const vstartFile = document.querySelector("#vstart-file");
const vstartName = document.querySelector("#vstart-name");
let videoStartName = "";
pickChoiceInGroup(vmodeGroup);
function pickChoiceInGroup(group) {
  group.querySelectorAll(".choice").forEach((button) => {
    button.addEventListener("click", () => {
      pickChoice(group, button);
      if (group === vmodeGroup) vstartBlock.hidden = button.dataset.value !== "i2v";
    });
  });
}
vstartFile.addEventListener("change", async () => {
  const file = vstartFile.files && vstartFile.files[0];
  if (!file) return;
  vstartName.textContent = "画像を送っています…";
  try {
    const formData = new FormData();
    formData.append("image", file);
    const response = await fetch("/api/video/upload", { method: "POST", body: formData });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "画像を送れませんでした。");
    videoStartName = data.name;
    vstartName.textContent = `元の画像：${file.name}（この絵から動き出します）`;
  } catch (error) {
    videoStartName = "";
    vstartName.textContent = "画像を選ぶと、その絵から動き出します。";
    statusLine.classList.add("error");
    statusLine.textContent = error.message;
  }
});
[vsizeGroup, vlengthGroup].forEach((group) => {
  group.querySelectorAll(".choice").forEach((button) => {
    button.addEventListener("click", () => pickChoice(group, button));
  });
});
function setMode(next) {
  genMode = next;
  const video = next === "video";
  modeImageButton.setAttribute("aria-pressed", video ? "false" : "true");
  modeVideoButton.setAttribute("aria-pressed", video ? "true" : "false");
  document.querySelectorAll("[data-img-section]").forEach((el) => { el.hidden = video; });
  videoSettingsPanel.hidden = !video;
  if (genEyebrow) genEyebrow.textContent = video ? "WAN 2.2" : "SDXL";
  promptBox.placeholder = video
    ? "例: a small robot walking through a field of flowers, gentle camera movement, sunlight"
    : "例: 1girl, solo, upper body, looking at viewer, soft smile, red dress, simple background";
}
modeImageButton.addEventListener("click", () => setMode("image"));
modeVideoButton.addEventListener("click", () => setMode("video"));

/* ---- 2人モード（Saya Couple）: 画面トグルと入力 ---- */
const coupleOnToggle = document.querySelector("#couple-on");
const coupleBody = document.querySelector("#couple-body");
const coupleSplitInput = document.querySelector("#couple-split");
const coupleSplitValue = document.querySelector("#couple-split-value");
let coupleOn = false;
coupleOnToggle.addEventListener("change", () => {
  coupleOn = coupleOnToggle.checked;
  coupleBody.hidden = !coupleOn;
});
coupleSplitInput.addEventListener("input", () => { coupleSplitValue.textContent = coupleSplitInput.value; });
function coupleProblem() {
  if (!coupleOn) return "";
  if (currentCheckpointBase() !== "sdxl") return "2人モードはSDXLの基礎モデル専用です。";
  if (!promptBox.value.trim()) return "2人モードでは「描きたい内容」（共通の場面）も書いてください。";
  if (!document.querySelector("#prompt-p1").value.trim() || !document.querySelector("#prompt-p2").value.trim()) {
    return "2人モードでは、キャラ1とキャラ2の欄を両方書いてください。";
  }
  return "";
}

function buildImageJob(seed) {
  const settings = currentSettings(seed);
  if (coupleOn) {
    settings.kindLabel = "2人モード";
    return {
      settings,
      payload: {
        mode: "couple",
        checkpoint: settings.checkpoint,
        loras: settings.loras.map((item) => ({ id: item.id, strength: item.strength })),
        prompt: settings.prompt,
        negative: settings.negative,
        ratio: settings.ratio === "note" ? "custom" : settings.ratio,
        width: settings.width,
        height: settings.height,
        count: settings.count,
        seed,
        steps: settings.steps,
        prompt_p1: document.querySelector("#prompt-p1").value.trim(),
        prompt_p2: document.querySelector("#prompt-p2").value.trim(),
        prompt_action: document.querySelector("#prompt-action").value.trim(),
        split: Number(coupleSplitInput.value),
        swap: document.querySelector("#couple-swap").checked,
      },
    };
  }
  settings.kindLabel = "テキストから画像";
  const payload = {
    mode: "create",
    checkpoint: settings.checkpoint,
    loras: settings.loras.map((item) => ({ id: item.id, strength: item.strength })),
    prompt: settings.prompt,
    negative: settings.negative,
    ratio: settings.ratio === "note" ? "custom" : settings.ratio,
    width: settings.width,
    height: settings.height,
    count: settings.count,
    seed,
    ...(settings.base === "flux" ? { guidance: settings.guidance } : {}),
    // SDXL だけ steps を送る（FLUX 側の steps 解釈とぶつからないようにする）。
    ...(settings.base === "sdxl" ? { steps: settings.steps } : {}),
    // 高級設定の後処理（サーバー側で create のときだけ効く）。
    ...(faceRefineOn ? { face_refine: true } : {}),
    ...(colorGradeOn ? { color_grade: "v5" } : {}),
  };
  return { payload, settings };
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const seed = reuseSeed;
  reuseSeed = null;
  if (genMode === "video") {
    const sizeButton = chosenChoice(vsizeGroup);
    const lengthButton = chosenChoice(vlengthGroup);
    const fromImage = chosenChoice(vmodeGroup).dataset.value === "i2v";
    if (fromImage && !videoStartName) {
      statusLine.classList.add("error");
      statusLine.textContent = "元の画像を選んでください。";
      return;
    }
    const videoSettings = {
      prompt: promptBox.value.trim(),
      negative: negativeBox.value,
      width: Number(sizeButton.dataset.w),
      height: Number(sizeButton.dataset.h),
      checkpointName: "Wan 2.2 TI2V 5B",
      kindLabel: fromImage ? "画像から動画" : "テキストから動画",
      seed: -1,
    };
    const started = startJob({
      mode: "video",
      prompt: videoSettings.prompt,
      negative: videoSettings.negative,
      width: videoSettings.width,
      height: videoSettings.height,
      length: Number(lengthButton.dataset.value),
      seed,
      ...(fromImage ? { start_image: videoStartName } : {}),
    }, videoSettings);
    if (!started) return;
    promptBox.value = "";
    paintTriggers();
    return;
  }
  const problem = coupleProblem();
  if (problem) {
    statusLine.classList.add("error");
    statusLine.textContent = problem;
    return;
  }
  const job = buildImageJob(seed);
  const started = startJob(job.payload, job.settings);
  if (!started) return;
  saveLastUsedSet(job.settings);
  promptBox.value = "";
  paintTriggers();
});

/* ---- 一括生成（x1ポップアップ）: 同じ設定でシードを変えて複数ジョブを入れる ---- */
const bulkDialog = document.querySelector("#bulk-dialog");
const bulkCountInput = document.querySelector("#bulk-count");
const bulkRange = document.querySelector("#bulk-range");
const bulkNote = document.querySelector("#bulk-note");
function bulkValue() {
  const n = Math.floor(Number(bulkCountInput.value) || 1);
  return Math.min(10, Math.max(1, n));
}
function bulkSync() {
  const n = bulkValue();
  bulkCountInput.value = String(n);
  bulkRange.value = String(n);
  bulkNote.textContent = `${n} 件のジョブ（各1枚）を待ちに入れます。待ちの上限は10件です。`;
}
bulkCountInput.addEventListener("input", bulkSync);
bulkRange.addEventListener("input", () => { bulkCountInput.value = bulkRange.value; bulkSync(); });
document.querySelector("#bulk-minus").addEventListener("click", () => { bulkCountInput.value = String(bulkValue() - 1); bulkSync(); });
document.querySelector("#bulk-plus").addEventListener("click", () => { bulkCountInput.value = String(bulkValue() + 1); bulkSync(); });
document.querySelector("#bulk-open").addEventListener("click", () => { bulkSync(); bulkDialog.showModal(); });
document.querySelector("#bulk-close").addEventListener("click", () => bulkDialog.close());
document.querySelector("#bulk-cancel").addEventListener("click", () => bulkDialog.close());
document.querySelector("#bulk-run").addEventListener("click", () => {
  const n = bulkValue();
  bulkDialog.close();
  const problem = coupleProblem();
  if (problem) {
    statusLine.classList.add("error");
    statusLine.textContent = problem;
    return;
  }
  let started = 0;
  let lastSettings = null;
  for (let i = 0; i < n; i += 1) {
    const job = buildImageJob(null);
    job.payload.count = 1;
    job.settings.count = 1;
    if (!startJob(job.payload, job.settings)) break;
    started += 1;
    lastSettings = job.settings;
  }
  if (started > 0) {
    saveLastUsedSet(lastSettings);
    promptBox.value = "";
    paintTriggers();
    statusLine.classList.remove("error");
    statusLine.textContent = `一括で ${started} 件を待ちに入れました。絵は 1 件ずつ描きます。`;
  }
});

/* ---- メモ: 設定一式の保存と呼び出し（localStorage） ---- */
const MEMO_KEY = "atelier.memos";
const memoDialog = document.querySelector("#memo-dialog");
const memoListBox = document.querySelector("#memo-list");
const memoEmpty = document.querySelector("#memo-empty");
const memoNameInput = document.querySelector("#memo-name");
function loadMemos() {
  try {
    const value = JSON.parse(localStorage.getItem(MEMO_KEY) || "[]");
    return Array.isArray(value) ? value : [];
  } catch (error) {
    return [];
  }
}
function storeMemos(list) {
  try { localStorage.setItem(MEMO_KEY, JSON.stringify(list)); } catch (error) { /* 保存できなくても操作は続ける */ }
}
function memoSnapshot() {
  const s = currentSettings(null);
  return {
    checkpoint: s.checkpoint,
    checkpointName: s.checkpointName,
    loras: s.loras,
    prompt: s.prompt,
    negative: s.negative,
    ratio: s.ratio,
    width: s.width,
    height: s.height,
    count: s.count,
    steps: s.steps,
    seed: null,
    guidance: s.guidance,
    faceRefine: faceRefineOn,
    colorGrade: colorGradeOn,
  };
}
function renderMemos() {
  const memos = loadMemos();
  memoListBox.textContent = "";
  memoEmpty.hidden = memos.length > 0;
  memos.forEach((memo, index) => {
    const row = document.createElement("div");
    row.className = "memo-row";
    const main = document.createElement("div");
    main.className = "memo-main";
    const title = document.createElement("strong");
    title.textContent = memo.name;
    const sub = document.createElement("span");
    sub.textContent = `${memo.settings.checkpointName || memo.settings.checkpoint || ""} / ${memo.settings.width}×${memo.settings.height} / ${memo.settings.steps}ステップ`;
    main.append(title, sub);
    const apply = document.createElement("button");
    apply.type = "button";
    apply.textContent = "読み込む";
    apply.addEventListener("click", () => {
      applySettings(memo.settings);
      if (typeof memo.settings.faceRefine === "boolean") {
        faceRefineOn = memo.settings.faceRefine;
        faceRefineToggle.checked = faceRefineOn;
        try { localStorage.setItem("atelier.faceRefine", faceRefineOn ? "1" : "0"); } catch (error) { /* 保存できなくても切り替えは効く */ }
      }
      if (typeof memo.settings.colorGrade === "boolean") {
        colorGradeOn = memo.settings.colorGrade;
        colorGradeToggle.checked = colorGradeOn;
        try { localStorage.setItem("atelier.colorGradeV5", colorGradeOn ? "1" : "0"); } catch (error) { /* 保存できなくても切り替えは効く */ }
      }
      memoDialog.close();
      statusLine.classList.remove("error");
      statusLine.textContent = `メモ「${memo.name}」を読み込みました。`;
    });
    const del = document.createElement("button");
    del.type = "button";
    del.textContent = "削除";
    del.addEventListener("click", () => {
      const list = loadMemos();
      list.splice(index, 1);
      storeMemos(list);
      renderMemos();
    });
    row.append(main, apply, del);
    memoListBox.append(row);
  });
}
document.querySelector("#memo-open").addEventListener("click", () => { renderMemos(); memoDialog.showModal(); });
document.querySelector("#memo-close").addEventListener("click", () => memoDialog.close());
document.querySelector("#memo-save").addEventListener("click", () => {
  const memos = loadMemos();
  const name = memoNameInput.value.trim() || new Date().toLocaleString("ja-JP");
  memos.unshift({ name, settings: memoSnapshot() });
  storeMemos(memos.slice(0, 50));
  memoNameInput.value = "";
  renderMemos();
  statusLine.classList.remove("error");
  statusLine.textContent = `メモ「${name}」を保存しました。`;
});

function ensurePoller() {
  if (polling) return;
  polling = true;
  pollQueue();
}

async function pollQueue() {
  const stallLimit = 10 * 60 * 1000;
  try {
    while (unfinishedJobs().some((job) => job.promptId)) {
      await new Promise((resolve) => setTimeout(resolve, 700));
      for (const entry of unfinishedJobs()) {
        if (!entry.promptId || entry.state === "error" || entry.state === "cancelled") continue;
        let job;
        try {
          const response = await fetch(`/api/jobs/${entry.promptId}`);
          job = await response.json();
        } catch (error) {
          if (Date.now() - entry.lastChange > stallLimit) {
            entry.state = "error";
            entry.error = "進み具合が止まったままです。黒い画面にエラーが出ていないか見てください。";
          }
          continue;
        }
        if (entry.state === "cancelled") continue;
        const mark = `${job.state}:${job.stage || ""}:${job.value || 0}:${job.max || 0}`;
        if (mark !== entry.lastMark) {
          entry.lastMark = mark;
          entry.lastChange = Date.now();
        } else if (Date.now() - entry.lastChange > stallLimit) {
          entry.state = "error";
          entry.error = "進み具合が止まったままです。黒い画面にエラーが出ていないか見てください。";
          continue;
        }
        if (job.state === "running") {
          entry.state = "running";
          entry.stage = job.stage || "準備しています";
          entry.value = job.value || 0;
          entry.max = job.max || 0;
          continue;
        }
        if (job.state === "error" || job.state === "missing") {
          entry.state = "error";
          entry.error = job.message || "生成に失敗しました。";
          continue;
        }
        if (entry.state === "cancelled") continue;
        entry.state = "done";
        entry.settings.seed = job.seed;
        addSession(job.images || [], entry.settings, job.videos || []);
        const left = unfinishedJobs().length;
        statusLine.classList.remove("error");
        statusLine.textContent = left
          ? `できました。シードは ${job.seed} です。残り ${left} 件が待っています。`
          : `できました。シードは ${job.seed} です。`;
      }
      renderQueue();
    }
  } finally {
    polling = false;
    renderQueue();
    if (unfinishedJobs().some((job) => job.promptId)) ensurePoller();
  }
}

function appendPrompt(text) {
  const extra = String(text || "").trim();
  if (!extra) return;
  const current = promptBox.value.replace(/\s+$/, "");
  promptBox.value = current ? `${current}, ${extra}` : extra;
  paintTriggers();
  promptBox.focus();
}

function createFigure(image, settings) {
  const figure = document.createElement("figure");
  figure.entry = { image, settings };
  const picture = document.createElement("img");
  picture.src = image.url;
  picture.alt = "生成した画像";
  const caption = document.createElement("figcaption");
  caption.textContent = `シード ${settings.seed}（クリックで条件）`;
  picture.addEventListener("click", () => {
    if (document.body.classList.contains("select-mode")) {
      toggleSelected(figure);
      return;
    }
    if (image.filename && typeof window.openImageViewer === "function") {
      window.openImageViewer(image.filename, figure);
      return;
    }
    openDetail(figure);
  });
  const mark = document.createElement("button");
  mark.type = "button";
  mark.className = "pick-mark";
  mark.textContent = "✓";
  mark.setAttribute("aria-label", "この絵を選ぶ");
  mark.addEventListener("click", () => toggleSelected(figure));
  figure.append(picture, caption, mark);
  return figure;
}

function createVideoFigure(video, settings) {
  const figure = document.createElement("figure");
  const player = document.createElement("video");
  player.src = video.url;
  player.controls = true;
  player.loop = true;
  player.muted = true;
  player.playsInline = true;
  player.preload = "metadata";
  const caption = document.createElement("figcaption");
  caption.textContent = `シード ${settings.seed}（動画・クリックで再生）`;
  figure.append(player, caption);
  return figure;
}

function addSession(images, settings, videos = []) {
  if (typeof window.feedAddSession === "function") {
    window.feedAddSession(images, settings, videos);
    refreshSelectButton();
    return;
  }
  addSessionLegacy(images, settings, videos);
}

function addSessionLegacy(images, settings, videos = []) {
  const section = document.createElement("section");
  section.className = "session";
  const head = document.createElement("div");
  head.className = "session-head";
  const copy = document.createElement("div");
  copy.className = "session-copy";
  const label = document.createElement("p");
  label.className = "session-prompt";
  label.textContent = settings.prompt;
  const meta = document.createElement("p");
  meta.className = "session-meta";
  const kind = settings.kindLabel && settings.kindLabel !== "テキストから画像" ? ` · ${settings.kindLabel}` : "";
  meta.textContent = `${settings.checkpointName} · ${settings.width}×${settings.height}${kind}`;
  copy.append(label, meta);
  const reuse = document.createElement("button");
  reuse.type = "button";
  reuse.className = "reuse-prompt";
  reuse.textContent = "プロンプトを再利用";
  reuse.addEventListener("click", () => appendPrompt(settings.prompt));
  head.append(copy, reuse);
  const row = document.createElement("div");
  row.className = "session-row";
  row.style.setProperty("--count", String(Math.max(images.length + videos.length, 1)));
  images.forEach((image) => row.append(createFigure(image, settings)));
  videos.forEach((video) => row.append(createVideoFigure(video, settings)));
  section.append(head, row);
  gallery.append(section);
  refreshSelectButton();
  revealLatest();
}

function revealLatest() {
  const scroller = document.querySelector("main");
  const go = () => {
    if (isPhone() || !scroller) {
      window.scrollTo({ top: document.documentElement.scrollHeight, behavior: "smooth" });
      return;
    }
    scroller.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" });
  };
  requestAnimationFrame(go);
}

function fact(label, value) {
  const row = document.createElement("div");
  const term = document.createElement("dt");
  const description = document.createElement("dd");
  term.textContent = label;
  description.textContent = value;
  row.append(term, description);
  return row;
}

const detailPrev = document.querySelector("#detail-prev");
const detailNext = document.querySelector("#detail-next");
const detailIndexLabel = document.querySelector("#detail-index");
let detailFigures = [];
let detailIndex = 0;

const phoneQuery = window.matchMedia(phoneMedia);
const isPhone = () => phoneQuery.matches;
let savedScroll = 0;

function syncScrollLock() {
  const shouldLock = document.body.classList.contains("sheet-open") || detail.open;
  const locked = document.body.classList.contains("scroll-lock");
  if (shouldLock && !locked) {
    savedScroll = window.scrollY;
    document.body.style.top = `-${savedScroll}px`;
    document.body.classList.add("scroll-lock");
  } else if (!shouldLock && locked) {
    document.body.classList.remove("scroll-lock");
    document.body.style.top = "";
    window.scrollTo(0, savedScroll);
  }
}

function setSheet(open) {
  const next = Boolean(open) && isPhone();
  document.body.classList.toggle("sheet-open", next);
  if (!next) promptBox.blur();
  syncScrollLock();
}

function openSheetFromPrompt() {
  if (isPhone()) setSheet(true);
}
promptBox.addEventListener("focus", openSheetFromPrompt);
promptBox.addEventListener("pointerdown", openSheetFromPrompt);
document.querySelector("#sheet-close").addEventListener("click", () => {
  setSheet(false);
  promptBox.blur();
});
document.querySelector("#sheet-scrim").addEventListener("click", () => {
  setSheet(false);
});
document.querySelector("#composer").addEventListener("click", (event) => {
  if (!document.body.classList.contains("sheet-open")) return;
  const empty = event.target.id === "composer" || event.target.id === "sheet-scroll" || event.target.classList.contains("side");
  if (empty) setSheet(false);
});
phoneQuery.addEventListener("change", () => setSheet(false));
document.addEventListener("touchmove", (event) => {
  if (!document.body.classList.contains("scroll-lock")) return;
  if (event.target.closest(".side, #composer, #sheet-scroll, .detail-side, .detail-layout, #picker-grid, .train-body, .train-layout, .tag-layout, #train-watch, .lora-board, dialog")) return;
  event.preventDefault();
}, { passive: false });

function openDetail(figure) {
  const session = figure.closest(".session");
  detailFigures = [...session.querySelectorAll("figure")];
  detailIndex = detailFigures.indexOf(figure);
  showDetail();
  detail.classList.remove("info-open");
  if (!detail.open) detail.showModal();
  syncScrollLock();
}

function showDetail() {
  const figures = detailFigures;
  if (!figures.length) return;
  detailIndex = (detailIndex + figures.length) % figures.length;
  const { image, settings } = figures[detailIndex].entry;
  const multiple = figures.length > 1;
  detailPrev.hidden = !multiple;
  detailNext.hidden = !multiple;
  detailIndexLabel.textContent = `${detailIndex + 1}/${figures.length}`;
  detailIndexLabel.setAttribute("aria-label", `${figures.length}枚中の${detailIndex + 1}枚目`);
  detail.classList.toggle("landscape", Number(settings.width) > Number(settings.height));
  detailImage.src = image.url;
  const facts = [
    fact("創作タイプ", settings.kindLabel || "テキストから画像"),
    fact("作成日時", settings.created),
    fact("比率", settings.ratioLabel),
    fact("画像サイズ", `${settings.width}×${settings.height}`),
  ];
  if (settings.padLabel) facts.push(fact("足した幅", settings.padLabel));
  const steps = STEPS_CHOICES.includes(Number(settings.steps)) ? Number(settings.steps) : 28;
  const stepLook = {
    8: { sampler: "Euler", cfg: "1.8" },
    20: { sampler: "DPM++ 2M", cfg: "5.5" },
    28: { sampler: "Euler a", cfg: "5.5" },
  }[steps];
  const rows = [
    ...facts,
    fact("シード", String(settings.seed)),
    fact("サンプラー", stepLook.sampler),
    fact("ステップ", String(steps)),
    fact("CFG", stepLook.cfg),
    fact("Clip Skip", "2"),
    fact("モデル", settings.checkpointName),
    fact("LoRA", settings.loras && settings.loras.length
      ? settings.loras.map((item) => `${item.name}（強さ ${Number(item.strength).toFixed(1)}）`).join("、")
      : "なし"),
  ];
  if (onThisPc) rows.push(fact("保存先", image.path));
  detailFacts.replaceChildren(...rows);
  detailPrompt.textContent = settings.negative
    ? `${settings.prompt}\n\n避けたい内容: ${settings.negative}`
    : settings.prompt;
  detail.dataset.settings = JSON.stringify(settings);
  detail.dataset.source = JSON.stringify({
    filename: image.filename || "",
    subfolder: image.subfolder || "",
  });
}

function moveDetail(step) {
  detailIndex += step;
  showDetail();
}

detailPrev.addEventListener("click", () => moveDetail(-1));
detailNext.addEventListener("click", () => moveDetail(1));
document.querySelector("#detail-scrim").addEventListener("click", () => detail.close());
document.querySelector("#detail-back").addEventListener("click", () => detail.close());
document.querySelector("#detail-info").addEventListener("click", () => {
  detail.classList.toggle("info-open");
});
document.querySelector("#detail-info-scrim").addEventListener("click", () => {
  if (isPhone()) {
    detail.classList.remove("info-open");
    return;
  }
  detail.close();
});
document.querySelector(".detail-stage").addEventListener("click", (event) => {
  if (!isPhone() || event.target.closest("button, img")) return;
  detail.close();
});
detail.addEventListener("close", () => {
  detail.classList.remove("info-open");
  syncScrollLock();
});
detail.addEventListener("click", (event) => {
  if (event.target === detail) detail.close();
});
detail.addEventListener("keydown", (event) => {
  if (event.target.closest("select, textarea, input")) return;
  if (event.key === "ArrowRight") {
    event.preventDefault();
    moveDetail(1);
  }
  if (event.key === "ArrowLeft") {
    event.preventDefault();
    moveDetail(-1);
  }
});
document.querySelector("#detail-close").addEventListener("click", () => {
  if (isPhone()) {
    detail.classList.remove("info-open");
    return;
  }
  detail.close();
});
document.querySelector("#detail-folder").addEventListener("click", openOutputFolder);

const selectButton = document.querySelector("#select-images");
const selectCount = document.querySelector("#select-count");
const deleteImagesButton = document.querySelector("#delete-images");
const selectedFigures = new Set();

function refreshSelectButton() {
  const selecting = document.body.classList.contains("select-mode");
  selectButton.setAttribute("aria-pressed", String(selecting));
  selectButton.textContent = selecting ? "やめる" : "選択";
  selectCount.hidden = !selecting;
  deleteImagesButton.hidden = !selecting;
}

function updateSelectBar() {
  selectCount.textContent = `${selectedFigures.size}枚`;
  deleteImagesButton.disabled = selectedFigures.size === 0;
}

function setSelectMode(on) {
  document.body.classList.toggle("select-mode", Boolean(on));
  if (on && detail.open) detail.close();
  if (!on) {
    selectedFigures.clear();
    gallery.querySelectorAll("figure.is-selected").forEach((figure) => {
      figure.classList.remove("is-selected");
      const mark = figure.querySelector(".pick-mark");
      if (mark) mark.setAttribute("aria-pressed", "false");
    });
  }
  refreshSelectButton();
  updateSelectBar();
}

function toggleSelected(figure) {
  const mark = figure.querySelector(".pick-mark");
  if (selectedFigures.has(figure)) {
    selectedFigures.delete(figure);
    figure.classList.remove("is-selected");
    if (mark) mark.setAttribute("aria-pressed", "false");
  } else {
    selectedFigures.add(figure);
    figure.classList.add("is-selected");
    if (mark) mark.setAttribute("aria-pressed", "true");
  }
  updateSelectBar();
}

function imageKey(image) {
  return `${image.subfolder || ""}/${image.filename || ""}`;
}

async function deleteFigures(figures) {
  const list = [...figures].filter((figure) => figure.isConnected && figure.entry);
  if (!list.length) return;
  const count = list.length;
  if (!window.confirm(`選んだ${count}枚を、保存フォルダからも消しますか？消した絵は元に戻せません。`)) return;
  deleteImagesButton.disabled = true;
  try {
    const response = await fetch("/api/images/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        images: list.map((figure) => ({
          filename: figure.entry.image.filename,
          subfolder: figure.entry.image.subfolder || "",
        })),
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = data.error || (response.status === 404
        ? "削除の準備が古い画面のままです。黒い画面で Ctrl + C を押してから、もう一度起動してください。"
        : "絵を消せませんでした。");
      throw new Error(message);
    }
    const gone = new Set([...(data.deleted || []), ...(data.missing || [])].map((item) => imageKey(item)));
    for (const figure of list) {
      if (!gone.has(imageKey(figure.entry.image))) continue;
      const section = figure.closest(".session, .task-card");
      selectedFigures.delete(figure);
      if (detailFigures.includes(figure)) {
        detailFigures = detailFigures.filter((item) => item !== figure);
      }
      figure.remove();
      if (section && !section.querySelector("figure")) {
        section.remove();
        if (typeof window.feedSyncAfterDelete === "function") window.feedSyncAfterDelete();
      }
    }
    if (detail.open) {
      detailFigures = detailFigures.filter((figure) => figure.isConnected);
      if (!detailFigures.length) detail.close();
      else {
        detailIndex = Math.min(detailIndex, detailFigures.length - 1);
        showDetail();
      }
    }
    const failed = Array.isArray(data.failed) ? data.failed.length : 0;
    const removed = (data.deleted || []).length + (data.missing || []).length;
    statusLine.classList.toggle("error", failed > 0);
    statusLine.textContent = failed
      ? `${removed}枚消しました。${failed}枚は消せませんでした。`
      : `${removed}枚消しました。`;
    if (!gallery.querySelector("figure")) setSelectMode(false);
  } catch (error) {
    statusLine.classList.add("error");
    statusLine.textContent = error.message;
  } finally {
    updateSelectBar();
    refreshSelectButton();
  }
}

selectButton.addEventListener("click", () => {
  const next = !document.body.classList.contains("select-mode");
  if (next && !gallery.querySelector("figure")) {
    statusLine.classList.add("error");
    statusLine.textContent = "まだ消せません。この画面に出ている絵だけ選べます。";
    return;
  }
  setSelectMode(next);
  if (!next) return;
  statusLine.classList.remove("error");
  statusLine.textContent = "消したい絵を押してください。やめる で元の見方に戻ります。";
});
deleteImagesButton.addEventListener("click", () => deleteFigures(selectedFigures));
const onThisPc = location.hostname === "127.0.0.1" || location.hostname === "localhost";
if (!onThisPc) {
  document.querySelector(".save-note").hidden = true;
  openFolder.hidden = true;
  document.querySelector("#detail-folder").hidden = true;
}
openFolder.addEventListener("click", openOutputFolder);
document.querySelector("#detail-rerun").addEventListener("click", () => {
  const settings = JSON.parse(detail.dataset.settings || "{}");
  detail.close();
  applySettings(settings);
  form.requestSubmit();
});

function runFromDetail(mode) {
  if (unfinishedJobs().length >= MAX_QUEUE) {
    statusLine.classList.add("error");
    statusLine.textContent = "待ちは 10 件までです。描き終わるまで、追加は待ってください。";
    return;
  }
  const settings = JSON.parse(detail.dataset.settings || "{}");
  const source = JSON.parse(detail.dataset.source || "{}");
  if (!source.filename) {
    statusLine.classList.add("error");
    statusLine.textContent = "この絵からは作れません。もう一度生成した絵を開いてください。";
    return;
  }
  const padOption = detailPad.selectedOptions[0];
  detail.close();
  const next = {
    ...settings,
    created: new Date().toLocaleString("ja-JP"),
    kindLabel: mode === "vary" ? "似た絵" : "背景を拡張",
    padLabel: mode === "expand" && padOption ? padOption.textContent : "",
  };
  const payload = {
    mode,
    checkpoint: settings.checkpoint,
    loras: (settings.loras || []).map((item) => ({ id: item.id, strength: item.strength })),
    prompt: settings.prompt,
    negative: settings.negative,
    ratio: settings.ratio === "note" ? "custom" : (settings.ratio || "custom"),
    width: settings.width,
    height: settings.height,
    source,
  };
  if (settings.guidance !== undefined && settings.guidance !== null) payload.guidance = settings.guidance;
  if (settings.base === "sdxl" && STEPS_CHOICES.includes(Number(settings.steps))) {
    payload.steps = Number(settings.steps);
  }
  if (mode === "expand") payload.pad = Number(detailPad.value);
  startJob(payload, next);
}

detailVary.addEventListener("click", () => runFromDetail("vary"));
detailExpand.addEventListener("click", () => runFromDetail("expand"));

const detailScale = document.querySelector("#detail-scale");
const detailUpscaleModel = document.querySelector("#detail-upscale-model");
const detailClear = document.querySelector("#detail-clear");
const detailClearBox = document.querySelector("#detail-clear-box");
const detailClearColor = document.querySelector("#detail-clear-color");
const detailClearThreshold = document.querySelector("#detail-clear-threshold");
const detailClearValue = document.querySelector("#detail-clear-value");
const detailFinish = document.querySelector("#detail-finish");
const detailFinishNote = document.querySelector("#detail-finish-note");

function syncFinishForm() {
  const scaling = detailScale.value !== "0";
  detailUpscaleModel.hidden = !scaling;
  detailUpscaleModel.previousElementSibling.hidden = !scaling;
  detailClearBox.hidden = !detailClear.checked;
}

detailScale.addEventListener("change", syncFinishForm);
detailClear.addEventListener("change", syncFinishForm);
detailClearThreshold.addEventListener("input", () => {
  detailClearValue.textContent = detailClearThreshold.value;
});
syncFinishForm();

detailFinish.addEventListener("click", async () => {
  const source = JSON.parse(detail.dataset.source || "{}");
  if (!source.filename) {
    detailFinishNote.textContent = "この絵からは仕上げられません。もう一度、一覧の絵を開いてください。";
    return;
  }
  const scale = Number(detailScale.value);
  const clear = detailClear.checked;
  if (!scale && !clear) {
    detailFinishNote.textContent = "拡大か、色を透明にするか、どちらかを選んでください。";
    return;
  }
  detailFinish.disabled = true;
  detailFinish.textContent = "仕上げています…";
  detailFinishNote.textContent = scale
    ? "拡大エンジンを動かしています。大きい絵は少し時間がかかります。"
    : "選んだ色を透明にしています。";
  try {
    const response = await fetch("/api/images/finish", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        filename: source.filename,
        subfolder: source.subfolder || "",
        scale,
        model: detailUpscaleModel.value,
        clear,
        color: detailClearColor.value,
        threshold: Number(detailClearThreshold.value),
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const message = data.error || (response.status === 404
        ? "仕上げの準備が古い画面のままです。黒い画面で Ctrl + C を押してから、もう一度起動してください。"
        : "仕上げられませんでした。");
      throw new Error(message);
    }
    const current = detailFigures[detailIndex];
    const base = current && current.entry ? current.entry.settings : JSON.parse(detail.dataset.settings || "{}");
    const settings = {
      ...base,
      width: data.image.width,
      height: data.image.height,
      kindLabel: "仕上げ",
      created: new Date().toLocaleString("ja-JP"),
    };
    const figure = createFigure(data.image, settings);
    const row = current && current.parentElement;
    if (row) {
      row.append(figure);
      row.style.setProperty("--count", String(row.querySelectorAll("figure").length));
      const session = current.closest(".session");
      detailFigures = [...session.querySelectorAll("figure")];
      detailIndex = detailFigures.indexOf(figure);
      showDetail();
    }
    detailFinishNote.textContent = "できました。元の絵はそのままで、新しい PNG を同じ場所に保存しました。";
    statusLine.classList.remove("error");
    statusLine.textContent = "仕上げた絵を保存しました。";
  } catch (error) {
    detailFinishNote.textContent = error.message;
    statusLine.classList.add("error");
    statusLine.textContent = error.message;
  } finally {
    detailFinish.disabled = false;
    detailFinish.textContent = "仕上げる";
  }
});

function applySettings(settings) {
  checkpointSelect.value = settings.checkpoint;
  if (fluxGuidance && settings.guidance !== undefined && settings.guidance !== null) {
    fluxGuidance.value = String(settings.guidance);
  }
  renderCheckpointCurrent();
  if (Array.isArray(settings.loras)) {
    selectedLoras = settings.loras.map((item) => ({ id: item.id, strength: Number(item.strength) }));
  } else if (settings.lora) {
    selectedLoras = [{ id: settings.lora, strength: Number(settings.strength) }];
  } else {
    selectedLoras = [];
  }
  renderLoraStack();
  promptBox.value = settings.prompt || "";
  negativeBox.value = settings.negative || "";
  paintTriggers();
  selectedRatio = settings.ratio;
  renderRatios(ratioItems, { keepSize: true });
  customWidth.value = settings.width;
  customHeight.value = settings.height;
  rememberNamedSize();
  countInput.value = String(settings.count || 1);
  clampCount();
  selectSteps(STEPS_CHOICES.includes(Number(settings.steps)) ? Number(settings.steps) : 28);
  reuseSeed = settings.seed;
}

async function openOutputFolder() {
  await fetch("/api/open-folder", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  });
}

loadOptions();
setupTraining();

if (fluxGuidance) {
  fluxGuidance.addEventListener("input", () => { fluxGuidance.dataset.touched = "1"; });
}

/* 2026-11-16f: iPhoneでキーボードが出ても入力欄が見えるよう、見えている高さに合わせる */
(() => {
  const vv = window.visualViewport;
  if (!vv) return;
  const root = document.documentElement;
  const update = () => {
    root.style.setProperty("--vvh", vv.height + "px");
    root.style.setProperty("--vvtop", vv.offsetTop + "px");
    const kb = isPhone() && vv.height < window.innerHeight * 0.85;
    document.body.classList.toggle("kb-open", kb);
  };
  vv.addEventListener("resize", update);
  vv.addEventListener("scroll", update);
  update();
  document.addEventListener("focusin", (event) => {
    if (!isPhone() || !event.target.matches("textarea, input, select")) return;
    setTimeout(() => {
      update();
      event.target.scrollIntoView({ block: "center", behavior: "smooth" });
    }, 300);
  });
  document.addEventListener("focusout", () => setTimeout(update, 100));
})();

function setupTraining() {
  const dialog = document.querySelector("#train");
  const nameInput = document.querySelector("#train-name");
  const triggerInput = document.querySelector("#train-trigger");
  const checkpointInput = document.querySelector("#train-checkpoint");
  const rankInput = document.querySelector("#train-rank");
  const repeatsInput = document.querySelector("#train-repeats");
  const epochInput = document.querySelector("#train-epochs");
  const previewInput = document.querySelector("#train-preview-prompt");
  const resolutionInput = document.querySelector("#train-resolution");
  const plan = document.querySelector("#train-plan");
  const fileInput = document.querySelector("#train-files");
  const grid = document.querySelector("#train-grid");
  const note = document.querySelector("#train-goal-note");
  const fluxNote = document.querySelector("#train-flux-note");
  const settings = document.querySelector("#train-settings");
  const dropFace = document.querySelector("#train-drop-face");
  const overwrite = document.querySelector("#train-overwrite");
  const autoButton = document.querySelector("#train-autotag");
  const startButton = document.querySelector("#train-start");
  const stopButton = document.querySelector("#train-stop");
  const trainStatus = document.querySelector("#train-status");
  const progress = document.querySelector("#train-progress");
  const results = document.querySelector("#train-results");
  const keepButton = document.querySelector("#train-keep");
  const keepNote = document.querySelector("#train-keep-note");
  const picked = new Set();
  const home = document.querySelector("#lora-home");
  window.openLoraHome = () => { if (!home.open) home.setAttribute("open", ""); showLoraTab("history"); loadLoraHome().catch(() => {}); };
  const historyBoard = document.querySelector("#lora-history");
  const taskBoard = document.querySelector("#lora-tasks");
  const madeBoard = document.querySelector("#lora-made");
  const tagDialog = document.querySelector("#tag-detail");
  const tagImage = document.querySelector("#tag-detail-image");
  const tagOwn = document.querySelector("#tag-own");
  const tagAll = document.querySelector("#tag-all");
  let imageRows = [];
  let tagName = "";
  const notes = {
    style: "画風を覚えます。タグには、写っている人や物を残します。画風そのものは書かないので、呼び方の方に残ります。",
    character: "キャラクターを覚えます。髪や目のタグを外すと、その特徴は呼び方に結び付きます。",
    face: "顔の特徴を、FLUX.2 向けの短い英語で下準備します。学習そのものは次の対応です。髪や目の説明を外すと、顔は呼び方の方に残りやすくなります。",
  };
  let goal = "style";
  let datasetId = "";
  let polling = false;
  let seenDone = false;

  function setTrainStatus(text, isError) {
    trainStatus.textContent = text || "";
    trainStatus.classList.toggle("is-error", Boolean(isError));
  }

  async function trainPost(url, body) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "失敗しました。");
    return data;
  }

  function paintGoal() {
    document.querySelectorAll(".train-goal .choice").forEach((button) => {
      button.setAttribute("aria-pressed", button.dataset.goal === goal ? "true" : "false");
    });
    note.textContent = notes[goal];
    const face = goal === "face";
    fluxNote.hidden = !face;
    settings.hidden = face;
    startButton.hidden = face;
    autoButton.textContent = face ? "文章を自動で付ける" : "タグを自動で付ける";
    if (goal === "style") {
      rankInput.value = "8";
      repeatsInput.value = "20";
      dropFace.checked = false;
    } else if (goal === "character") {
      rankInput.value = "16";
      repeatsInput.value = "30";
      dropFace.checked = true;
    } else {
      dropFace.checked = true;
    }
    if (!triggerInput.dataset.touched) {
      triggerInput.value = goal === "style" ? "rstyle" : goal === "character" ? "rchar" : "rface";
    }
  }

  function fillCheckpoints() {
    const current = checkpointSelect.value;
    checkpointInput.replaceChildren();
    checkpointItems.filter((item) => item.base === "sdxl").forEach((item) => {
      const option = document.createElement("option");
      option.value = item.id;
      option.textContent = item.name;
      if (item.id === current) option.selected = true;
      checkpointInput.appendChild(option);
    });
  }

  function splitTags(text) {
    return String(text || "").split(",").map((part) => part.trim()).filter(Boolean);
  }

  function cropText() {
    const size = resolutionInput.value || "768";
    return `${size}×${size}`;
  }

  function renderImages(images) {
    imageRows = images || [];
    grid.replaceChildren();
    imageRows.forEach((item) => {
      const card = document.createElement("article");
      card.className = "train-card";
      const frame = document.createElement("div");
      frame.className = "train-photo";
      const photo = document.createElement("img");
      photo.alt = "";
      photo.src = `/api/train/image?dataset=${encodeURIComponent(datasetId)}&name=${encodeURIComponent(item.name)}`;
      const crop = document.createElement("span");
      crop.className = "train-crop";
      crop.textContent = cropText();
      const info = document.createElement("button");
      info.type = "button";
      info.className = "train-info";
      info.textContent = "i";
      info.setAttribute("aria-label", "タグを見る");
      info.addEventListener("click", () => openTagDetail(item.name));
      frame.append(photo, crop, info);
      const tools = document.createElement("div");
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "外す";
      remove.addEventListener("click", async () => {
        try {
          await trainPost("/api/train/delete-image", { dataset: datasetId, name: item.name });
          imageRows = imageRows.filter((row) => row.name !== item.name);
          card.remove();
          paintPlan();
        } catch (error) {
          setTrainStatus(error.message, true);
        }
      });
      tools.className = "train-card-tools";
      tools.append(remove);
      card.append(frame, tools);
      grid.appendChild(card);
    });
    paintPlan();
  }

  function imageUrl(name) {
    return `/api/train/image?dataset=${encodeURIComponent(datasetId)}&name=${encodeURIComponent(name)}`;
  }

  function tagChip(label, count, handlers) {
    const chip = document.createElement("span");
    chip.className = "tag-chip";
    const text = document.createElement("span");
    text.textContent = count ? `${label}(${count})` : label;
    const edit = document.createElement("button");
    edit.type = "button";
    edit.className = "tag-edit";
    edit.setAttribute("aria-label", "タグを直す");
    edit.textContent = "✎";
    edit.addEventListener("click", () => {
      const input = document.createElement("input");
      input.value = label;
      input.maxLength = 80;
      chip.replaceChildren(input);
      input.focus();
      let done = false;
      const commit = () => {
        if (done) return;
        done = true;
        const value = input.value.trim();
        if (value && value.toLowerCase() !== label.toLowerCase()) handlers.onRename(value);
        else paintTagDetail();
      };
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter") commit();
        if (event.key === "Escape") {
          done = true;
          paintTagDetail();
        }
      });
      input.addEventListener("blur", commit);
    });
    const remove = document.createElement("button");
    remove.type = "button";
    remove.setAttribute("aria-label", "タグを外す");
    remove.textContent = "×";
    remove.addEventListener("click", handlers.onRemove);
    chip.append(text, edit, remove);
    return chip;
  }

  function paintTagDetail() {
    const row = imageRows.find((item) => item.name === tagName);
    if (!row) return;
    tagImage.src = imageUrl(row.name);
    tagOwn.replaceChildren();
    splitTags(row.caption).forEach((tag) => {
      tagOwn.append(tagChip(tag, 0, {
        onRemove: () => changeTag({ name: tagName, action: "remove", tag }),
        onRename: (next) => changeTag({ name: tagName, action: "replace", tag, next }),
      }));
    });
    const counts = new Map();
    imageRows.forEach((item) => {
      const seen = new Set();
      splitTags(item.caption).forEach((tag) => {
        const key = tag.toLowerCase();
        if (seen.has(key)) return;
        seen.add(key);
        const current = counts.get(key) || { label: tag, count: 0 };
        current.count += 1;
        counts.set(key, current);
      });
    });
    tagAll.replaceChildren();
    [...counts.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label)).forEach((item) => {
      tagAll.append(tagChip(item.label, item.count, {
        onRemove: () => changeTag({ action: "remove", tag: item.label }),
        onRename: (next) => changeTag({ action: "replace", tag: item.label, next }),
      }));
    });
    const film = document.querySelector("#tag-film");
    film.replaceChildren();
    imageRows.forEach((item) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "tag-thumb";
      button.setAttribute("aria-pressed", item.name === tagName ? "true" : "false");
      button.setAttribute("aria-label", "この画像のタグを見る");
      const photo = document.createElement("img");
      photo.alt = "";
      photo.src = imageUrl(item.name);
      button.append(photo);
      button.addEventListener("click", () => openTagDetail(item.name));
      film.append(button);
    });
  }

  function rewriteTags(tags, change) {
    const key = change.tag.toLowerCase();
    if (change.action === "remove") return tags.filter((tag) => tag.toLowerCase() !== key);
    if (change.action === "replace") {
      const next = String(change.next || "").trim();
      if (!next || next.length > 80) throw new Error("タグは 1〜80 文字にしてください。");
      return tags.map((tag) => (tag.toLowerCase() === key ? next : tag));
    }
    const next = tags.filter((tag) => tag.toLowerCase() !== key);
    if (change.place === "start") next.unshift(change.tag);
    else next.push(change.tag);
    return next;
  }

  async function changeTag(change) {
    const targets = change.name ? imageRows.filter((item) => item.name === change.name) : imageRows.slice();
    if (!targets.length) return;
    try {
      for (const row of targets) {
        const text = rewriteTags(splitTags(row.caption), change).join(", ");
        if (text === String(row.caption || "").trim()) continue;
        await trainPost("/api/train/caption", { dataset: datasetId, name: row.name, text });
        row.caption = text;
      }
      renderImages(imageRows);
      if (tagDialog.open) paintTagDetail();
    } catch (error) {
      setTrainStatus(error.message, true);
    }
  }

  function openTagDetail(name) {
    tagName = name;
    paintTagDetail();
    if (!tagDialog.open) tagDialog.showModal();
  }

  function stepTag(delta) {
    const index = imageRows.findIndex((item) => item.name === tagName);
    if (index < 0 || !imageRows.length) return;
    const next = imageRows[(index + delta + imageRows.length) % imageRows.length];
    openTagDetail(next.name);
  }

  function paintPlan() {
    const images = grid.querySelectorAll(".train-card").length;
    const repeats = Number(repeatsInput.value) || 0;
    const epochs = Number(epochInput.value) || 0;
    const steps = images * repeats * epochs;
    const files = `LoRAは${epochs}個できます。`;
    const count = document.querySelector("#train-count");
    if (count) count.textContent = images ? `${images}枚` : "";
    plan.textContent = images
      ? `${images}枚 × 繰り返し${repeats} × エポック${epochs} = ${steps}回。${files}同時に学習できるのは1つです。`
      : `繰り返し${repeats} × エポック${epochs}。画像を入れると、枚数を掛けた回数が学習回数です。${files}同時に学習できるのは1つです。`;
  }

  async function ensureDataset() {
    const saved = await trainPost("/api/train/dataset", {
      id: datasetId,
      name: nameInput.value.trim(),
      goal,
      trigger: triggerInput.value.trim(),
    });
    datasetId = saved.id;
    return saved;
  }

  function paintResults(list, dataset, state) {
    const items = Array.isArray(list) ? list : [];
    const alive = new Set(items.map((item) => item.file));
    results.querySelectorAll(".train-result").forEach((card) => {
      if (!alive.has(card.dataset.file)) card.remove();
    });
    items.forEach((item, index) => {
      let card = [...results.children].find((node) => node.dataset.file === item.file);
      if (!card) {
        card = document.createElement("button");
        card.type = "button";
        card.className = "train-result";
        card.dataset.file = item.file;
        card.addEventListener("click", () => {
          const on = card.getAttribute("aria-pressed") !== "true";
          card.setAttribute("aria-pressed", on ? "true" : "false");
          if (on) picked.add(item.file);
          else picked.delete(item.file);
          keepButton.disabled = picked.size === 0;
        });
        results.appendChild(card);
      }
      card.setAttribute("aria-pressed", picked.has(item.file) ? "true" : "false");
      const caption = `${index + 1}. ${item.label || item.file}`;
      let visual = card.querySelector("img, .train-result-wait");
      if (item.preview && dataset) {
        const url = `/api/train/preview?dataset=${encodeURIComponent(dataset)}&name=${encodeURIComponent(item.preview)}`;
        if (!visual || visual.tagName !== "IMG") {
          visual = document.createElement("img");
          visual.alt = caption;
          card.prepend(visual);
          card.querySelector(".train-result-wait")?.remove();
        }
        if (visual.dataset.url !== url) {
          visual.dataset.url = url;
          visual.src = url;
        }
      } else if (!visual || !visual.classList.contains("train-result-wait")) {
        visual = document.createElement("div");
        visual.className = "train-result-wait";
        card.prepend(visual);
        card.querySelector("img")?.remove();
      }
      if (visual.classList.contains("train-result-wait")) {
        visual.textContent = state === "running" ? "見本を描いています" : "見本は描けませんでした";
      }
      let title = card.querySelector("strong");
      if (!title) {
        title = document.createElement("strong");
        card.appendChild(title);
      }
      title.textContent = caption;
    });
    const show = items.length > 0;
    results.hidden = !show;
    const canSave = show && state !== "running";
    keepNote.hidden = !canSave;
    keepButton.hidden = !canSave;
    keepButton.disabled = picked.size === 0;
  }

  async function pollTrain() {
    if (polling) return;
    polling = true;
    try {
      const response = await fetch("/api/train/status");
      if (!response.ok) return;
      const data = await response.json();
      const running = data.state === "running";
      if (data.dataset) datasetId = data.dataset;
      stopButton.hidden = !running;
      startButton.disabled = running;
      progress.hidden = true;
      results.hidden = true;
      keepNote.hidden = true;
      keepButton.hidden = true;
      if (running) {
        const total = Number(data.total) || 0;
        const step = Number(data.step) || 0;
        const loss = data.loss == null ? "" : ` 誤差 ${data.loss}`;
        const text = `${data.message || "学習中です。"} ${step}/${total}${loss} 進みと見本は、開いたタブに出ます。`;
        setTrainStatus(text, false);
        statusLine.textContent = text;
        setTimeout(pollTrain, 2000);
      } else if (data.state === "error" || data.state === "stopped") {
        setTrainStatus(data.message || "", data.state === "error");
      } else if (data.state === "done" && !seenDone) {
        seenDone = true;
        const text = "見本ができました。開いたタブで残すカードを選んで保存してください。";
        setTrainStatus(text, false);
        statusLine.textContent = text;
      } else if (data.state === "done") {
        setTrainStatus(data.message || "", false);
      }
    } catch (error) {
      setTrainStatus("進み具合を確認できませんでした。", true);
    } finally {
      polling = false;
    }
  }

  function showLoraTab(name) {
    historyBoard.hidden = name !== "history";
    taskBoard.hidden = name !== "tasks";
    madeBoard.hidden = name !== "loras";
    document.querySelectorAll("[data-lora-tab]").forEach((button) => {
      button.setAttribute("aria-pressed", button.dataset.loraTab === name ? "true" : "false");
    });
  }

  function whenText(stamp) {
    const time = Number(stamp);
    if (!time) return "";
    return new Date(time * 1000).toLocaleString("ja-JP");
  }

  const stateLabel = { running: "学習中", done: "完了", error: "失敗", stopped: "中止" };

  async function loadLoraHome() {
    const response = await fetch("/api/train/history");
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "履歴を読めませんでした。");
    historyBoard.replaceChildren();
    const board = document.createElement("div");
    board.className = "history-grid";
    const fresh = document.createElement("button");
    fresh.type = "button";
    fresh.className = "history-new";
    fresh.textContent = "新しく学習する";
    fresh.addEventListener("click", () => openFreshTraining());
    board.append(fresh);
    (data.datasets || []).forEach((item) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "history-card";
      if (item.cover) {
        const photo = document.createElement("img");
        photo.alt = "";
        photo.src = `/api/train/image?dataset=${encodeURIComponent(item.id)}&name=${encodeURIComponent(item.cover)}`;
        card.append(photo);
      }
      const title = document.createElement("strong");
      title.textContent = item.name || "無題";
      const meta = document.createElement("span");
      meta.className = "hint";
      meta.textContent = `${item.images || 0}枚 · ${whenText(item.updated)}`;
      card.append(title, meta);
      card.addEventListener("click", () => openSavedTraining(item.id).catch((error) => setTrainStatus(error.message, true)));
      board.append(card);
    });
    historyBoard.append(board);
    const taskList = document.createElement("div");
    taskList.className = "task-list";
    (data.tasks || []).forEach((item) => {
      const card = document.createElement("button");
      card.type = "button";
      card.className = "task-card";
      const title = document.createElement("strong");
      title.textContent = item.name || "無題";
      const state = document.createElement("span");
      state.className = "task-state";
      state.textContent = stateLabel[item.state] || "未学習";
      const meta = document.createElement("span");
      meta.className = "task-meta";
      meta.textContent = `${item.images || 0}枚 · 繰り返し ${item.repeats || "-"} · エポック ${item.epochs || "-"}`;
      const model = document.createElement("span");
      model.className = "task-meta";
      model.textContent = item.checkpoint || "基礎モデルなし";
      const when = document.createElement("span");
      when.className = "task-meta";
      when.textContent = whenText(item.finished || item.started) || "日時なし";
      card.append(title, state, meta, model, when);
      card.addEventListener("click", () => openSavedTraining(item.dataset).catch((error) => setTrainStatus(error.message, true)));
      taskList.append(card);
    });
    if (!(data.tasks || []).length) {
      const empty = document.createElement("p");
      empty.className = "hint";
      empty.textContent = "まだ学習の記録はありません。";
      taskBoard.replaceChildren(empty);
    } else {
      taskBoard.replaceChildren(taskList);
    }
    const made = document.createElement("div");
    made.className = "made-grid";
    (data.loras || []).forEach((item) => {
      const card = document.createElement("article");
      card.className = "made-card";
      const frame = document.createElement("div");
      frame.className = "made-photo";
      if (item.preview) {
        const photo = document.createElement("img");
        photo.alt = "";
        photo.src = item.preview;
        frame.append(photo);
      } else {
        const blank = document.createElement("div");
        blank.className = "train-result-wait";
        blank.textContent = "見本なし";
        frame.append(blank);
      }
      const band = document.createElement("span");
      band.className = "made-band";
      band.textContent = `${item.uses || 0}枚`;
      const create = document.createElement("button");
      create.type = "button";
      create.className = "made-create";
      create.textContent = "創作";
      create.addEventListener("click", () => useMadeLora(item));
      frame.append(band, create);
      const title = document.createElement("form");
      title.className = "made-add";
      const nameInput = document.createElement("input");
      nameInput.type = "text";
      nameInput.maxLength = 40;
      nameInput.value = item.name || "";
      nameInput.placeholder = "表示名";
      nameInput.setAttribute("aria-label", "表示名");
      const nameSave = document.createElement("button");
      nameSave.type = "submit";
      nameSave.textContent = "保存";
      title.append(nameInput, nameSave);
      const words = document.createElement("div");
      words.className = "made-words";
      const fold = document.createElement("details");
      fold.className = "made-triggers";
      const summary = document.createElement("summary");
      const summaryText = document.createElement("span");
      summary.append(summaryText);
      const editor = document.createElement("form");
      editor.className = "made-add";
      const input = document.createElement("input");
      input.type = "text";
      input.maxLength = 80;
      input.placeholder = "足したい呼び方";
      input.setAttribute("aria-label", `${item.name || "LoRA"} に足す呼び方`);
      const save = document.createElement("button");
      save.type = "submit";
      save.textContent = "登録";
      const note = document.createElement("p");
      note.className = "hint made-note";
      note.textContent = item.mine
        ? "入力した内容が、登録で1つの呼び方になります。学習で覚えた最初の言葉は残ります。"
        : "外から入れた LoRA です。表示名と呼び方を、ここで登録できます。ファイル自体は消えません。";
      const paintWords = (list) => {
        words.replaceChildren();
        summaryText.textContent = list.length ? `呼び方（${list.length}）` : "呼び方";
        const removable = new Set((item.extra_triggers || []).map((text) => String(text).toLowerCase()));
        list.forEach((text) => {
          const chip = document.createElement("span");
          chip.className = "made-word";
          const label = document.createElement("span");
          label.textContent = text;
          chip.append(label);
          if (removable.has(String(text).toLowerCase())) {
            const remove = document.createElement("button");
            remove.type = "button";
            remove.textContent = "×";
            remove.setAttribute("aria-label", "この呼び方を外す");
            remove.addEventListener("click", () => sendTrigger(text, true));
            chip.append(remove);
          }
          words.append(chip);
        });
      };
      const sendTrigger = async (word, remove) => {
        const text = String(word || "").trim();
        if (!text) {
          note.classList.add("is-error");
          note.textContent = "足したい呼び方を入力してください。";
          return;
        }
        save.disabled = true;
        note.classList.remove("is-error");
        note.textContent = remove ? "外しています..." : "登録しています...";
        try {
          const saved = await trainPost("/api/train/trigger", { id: item.id, word: text, remove: Boolean(remove) });
          item.trigger = saved.trigger || item.trigger;
          item.triggers = saved.triggers || [];
          item.extra_triggers = saved.extra_triggers || [];
          if (!remove) input.value = "";
          paintWords(item.triggers);
          note.classList.remove("is-error");
          note.textContent = remove
            ? "その呼び方を外しました。学習で覚えた言葉は残っています。"
            : "1つの呼び方として足しました。生成画面でこの LoRA を選ぶと、ボタンが増えます。";
          const target = window.opener;
          if (target && !target.closed && typeof target.reloadLoraWords === "function") {
            target.reloadLoraWords();
          }
        } catch (error) {
          note.classList.add("is-error");
          note.textContent = error.message;
        } finally {
          save.disabled = false;
        }
      };
      paintWords(item.triggers && item.triggers.length ? item.triggers : (item.trigger ? [item.trigger] : []));
      editor.append(input, save);
      editor.addEventListener("submit", (event) => {
        event.preventDefault();
        sendTrigger(input.value, false);
      });
      const removeLora = document.createElement("button");
      removeLora.type = "button";
      removeLora.className = "made-delete";
      removeLora.textContent = "削除";
      let armed = false;
      let armTimer = 0;
      const disarm = () => {
        armed = false;
        window.clearTimeout(armTimer);
        removeLora.textContent = "削除";
      };
      removeLora.addEventListener("click", async () => {
        const label = item.name || item.id;
        if (!armed) {
          armed = true;
          removeLora.textContent = "本当に削除";
          note.classList.remove("is-error");
          note.textContent = `「${label}」を削除します。ファイルも消えて、元には戻せません。もう一度押すと消します。`;
          window.clearTimeout(armTimer);
          armTimer = window.setTimeout(() => {
            if (!armed) return;
            disarm();
            note.textContent = "入力した内容が、登録で1つの呼び方になります。学習で覚えた最初の言葉は残ります。";
          }, 6000);
          return;
        }
        disarm();
        removeLora.disabled = true;
        note.classList.remove("is-error");
        note.textContent = "削除しています...";
        try {
          const response = await fetch("/api/train/delete-lora", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ id: item.id }),
          });
          const saved = await response.json().catch(() => ({}));
          if (response.status === 404) {
            throw new Error("削除の準備がまだです。Atelier R を終了して、もう一度起動してください。");
          }
          if (!response.ok) throw new Error(saved.error || "削除できませんでした。");
          card.remove();
          if (!made.querySelector(".made-card")) {
            const empty = document.createElement("p");
            empty.className = "hint";
            empty.textContent = "まだ、この画面で保存した LoRA はありません。";
            madeBoard.replaceChildren(empty);
          }
          const target = window.opener;
          if (target && !target.closed && typeof target.reloadLoraWords === "function") {
            target.reloadLoraWords();
          }
        } catch (error) {
          note.classList.add("is-error");
          note.textContent = error.message;
          removeLora.disabled = false;
        }
      });
      fold.append(summary, words, editor);
      title.addEventListener("submit", async (event) => {
        event.preventDefault();
        const next = nameInput.value.trim();
        if (!next) {
          note.classList.add("is-error");
          note.textContent = "表示名を入力してください。";
          return;
        }
        nameSave.disabled = true;
        note.classList.remove("is-error");
        note.textContent = "表示名を保存しています...";
        try {
          const saved = await trainPost("/api/train/name", { id: item.id, name: next });
          item.name = saved.name || next;
          nameInput.value = item.name;
          note.classList.remove("is-error");
          note.textContent = `表示名を「${item.name}」にしました。生成画面の一覧も、この名前になります。`;
          const target = window.opener;
          if (target && !target.closed && typeof target.reloadLoraWords === "function") {
            target.reloadLoraWords();
          }
        } catch (error) {
          note.classList.add("is-error");
          note.textContent = error.message;
        } finally {
          nameSave.disabled = false;
        }
      });
      card.append(frame, title, ...(item.mine ? [removeLora] : []), fold, note);
      made.append(card);
    });
    if (!(data.loras || []).length) {
      const empty = document.createElement("p");
      empty.className = "hint";
      empty.textContent = "まだ、この画面で保存した LoRA はありません。";
      madeBoard.replaceChildren(empty);
    } else {
      madeBoard.replaceChildren(made);
    }
  }

  function useMadeLora(item) {
    const target = window.opener;
    if (target && !target.closed && typeof target.chooseLoraForCreate === "function") {
      const ok = target.chooseLoraForCreate(item.id, item.name || item.id);
      if (ok) target.focus();
      else setTrainStatus("生成画面の基礎モデルでは、この LoRA は使えません。", true);
      return;
    }
    setTrainStatus("創作は、生成画面の LoRA ボタンから開いたタブで使えます。", true);
  }

  function openFreshTraining() {
    datasetId = "";
    delete triggerInput.dataset.touched;
    nameInput.value = "";
    previewInput.value = "";
    imageRows = [];
    fillCheckpoints();
    paintGoal();
    renderImages([]);
    setTrainStatus("", false);
    dialog.showModal();
    pollTrain();
  }

  async function openSavedTraining(id) {
    fillCheckpoints();
    const response = await fetch(`/api/train/dataset?id=${encodeURIComponent(id)}`);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "学習を開けませんでした。");
    datasetId = data.id;
    nameInput.value = data.name || "";
    triggerInput.value = data.trigger || "";
    triggerInput.dataset.touched = "1";
    goal = data.goal || "style";
    paintGoal();
    triggerInput.value = data.trigger || triggerInput.value;
    if (data.rank) rankInput.value = String(data.rank);
    if (data.repeats) repeatsInput.value = String(data.repeats);
    if (data.epochs) epochInput.value = String(data.epochs);
    if (data.resolution) resolutionInput.value = String(data.resolution);
    if (data.preview_prompt) previewInput.value = data.preview_prompt;
    if (data.checkpoint && [...checkpointInput.options].some((option) => option.value === data.checkpoint)) {
      checkpointInput.value = data.checkpoint;
    }
    renderImages(data.images || []);
    paintPlan();
    setTrainStatus("前の設定を開きました。画像やタグを直して、もう一度学習できます。", false);
    dialog.showModal();
    pollTrain();
  }

  const trainOpen = document.querySelector("#train-open");
  const setTrainOpen = (open) => trainOpen.setAttribute("aria-pressed", open ? "true" : "false");
  trainOpen.addEventListener("click", () => {
    const opened = window.open("/lora", "atelier-lora");
    if (!opened) {
      statusLine.classList.add("error");
      statusLine.textContent = "新しいタブを開けませんでした。ブラウザでポップアップを許可してください。";
      return;
    }
    opened.focus();
  });
  dialog.addEventListener("close", () => {
    if (!home.open) setTrainOpen(false);
    if (home.open) loadLoraHome().catch(() => {});
  });
  home.addEventListener("close", () => {
    if (!dialog.open) setTrainOpen(false);
  });
  document.querySelector("#lora-home-close").addEventListener("click", () => home.close());
  document.querySelector("#lora-home-scrim").addEventListener("click", () => home.close());
  document.querySelectorAll("[data-lora-tab]").forEach((button) => {
    button.addEventListener("click", () => showLoraTab(button.dataset.loraTab));
  });
  document.querySelector("#tag-detail-close").addEventListener("click", () => tagDialog.close());
  document.querySelector("#tag-detail-scrim").addEventListener("click", () => tagDialog.close());
  document.querySelector("#tag-prev").addEventListener("click", () => stepTag(-1));
  document.querySelector("#tag-next").addEventListener("click", () => stepTag(1));
  const tagInput = document.querySelector("#tag-input");
  const addSharedTag = (place) => {
    const tag = tagInput.value.trim();
    if (!tag) return;
    tagInput.value = "";
    changeTag({ action: "add", tag, place });
  };
  document.querySelector("#tag-add-front").addEventListener("click", () => addSharedTag("start"));
  document.querySelector("#tag-add-end").addEventListener("click", () => addSharedTag("end"));
  tagInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter") addSharedTag("end");
  });
  resolutionInput.addEventListener("change", () => {
    const text = cropText();
    grid.querySelectorAll(".train-crop").forEach((badge) => { badge.textContent = text; });
  });
  function setupWatch() {
    document.body.classList.add("lora-page", "lora-watch");
    document.title = "学習の進み · Atelier R";
    const root = document.querySelector("#train-watch");
    root.hidden = false;
    const title = document.querySelector("#watch-title");
    const eta = document.querySelector("#watch-eta");
    const bar = document.querySelector("#watch-progress-bar");
    const meta = document.querySelector("#watch-meta");
    const stop = document.querySelector("#watch-stop");
    const count = document.querySelector("#watch-count");
    const cards = document.querySelector("#watch-cards");
    const all = document.querySelector("#watch-all");
    const pickedLabel = document.querySelector("#watch-picked");
    const keep = document.querySelector("#watch-keep");
    const sample = document.querySelector("#watch-sample");
    const chosen = new Set();
    let clock = 0;
    let clockStep = 0;
    let known = null;
    let latest = null;
    let ticking = false;

    function clockText(seconds) {
      const whole = Math.max(0, Math.round(seconds));
      return [Math.floor(whole / 3600), Math.floor((whole % 3600) / 60), whole % 60]
        .map((part) => String(part).padStart(2, "0"))
        .join(":");
    }

    function paintChosen() {
      const boxes = [...cards.querySelectorAll("input[type=checkbox]")];
      pickedLabel.textContent = `選択済み ${chosen.size}`;
      all.checked = boxes.length > 0 && boxes.every((box) => box.checked);
      keep.disabled = chosen.size === 0;
    }

    function paintSample(data, candidates) {
      const shown = [...candidates].reverse().find((item) => item.preview);
      const key = shown ? `${data.dataset}:${shown.preview}` : "";
      if (sample.dataset.key === key) return;
      sample.dataset.key = key;
      sample.replaceChildren();
      if (!shown || !data.dataset) {
        const empty = document.createElement("p");
        empty.className = "watch-empty";
        empty.textContent = "現在サンプル画像はありません";
        sample.append(empty);
        return;
      }
      const photo = document.createElement("img");
      photo.alt = "見本";
      photo.src = `/api/train/preview?dataset=${encodeURIComponent(data.dataset)}&name=${encodeURIComponent(shown.preview)}`;
      const caption = document.createElement("p");
      caption.className = "watch-caption";
      const index = candidates.findIndex((item) => item.file === shown.file) + 1;
      const loss = data.loss == null ? "" : ` loss: ${data.loss}`;
      const prompt = known?.preview_prompt || "";
      caption.textContent = `LoRA ${index} step: ${data.step || 0}${loss}${prompt ? ` ${prompt}` : ""}`;
      sample.append(photo, caption);
    }

    function paintCards(data) {
      const candidates = Array.isArray(data.candidates) ? data.candidates : [];
      const epochs = Math.max(1, Number(known?.epochs) || candidates.length || 1);
      const running = data.state === "running";
      const done = candidates.length;
      count.textContent = `LoRA ${Math.min(done, epochs)}/${epochs}`;
      [...chosen].forEach((file) => {
        if (!candidates.some((item) => item.file === file)) chosen.delete(file);
      });
      const slots = candidates.slice();
      if (running && done < epochs) slots.push(null);
      const shape = `${data.state}|${slots.map((item) => (item ? item.file : "progress")).join(",")}`;
      const total = Number(data.total) || 0;
      const step = Number(data.step) || 0;
      const per = epochs ? total / epochs : 0;
      const ratio = per > 0 ? Math.max(0, Math.min(1, (step - done * per) / per)) : 0;
      if (cards.dataset.shape !== shape) {
        cards.dataset.shape = shape;
        cards.replaceChildren();
        slots.forEach((item, index) => {
          const card = document.createElement("article");
          card.className = "watch-card";
          if (item && item.preview && data.dataset) {
            const box = document.createElement("input");
            box.type = "checkbox";
            box.className = "watch-check";
            box.dataset.file = item.file;
            box.checked = chosen.has(item.file);
            box.disabled = running;
            box.addEventListener("change", () => {
              if (box.checked) chosen.add(item.file);
              else chosen.delete(item.file);
              paintChosen();
            });
            const photo = document.createElement("img");
            photo.alt = "";
            photo.src = `/api/train/preview?dataset=${encodeURIComponent(data.dataset)}&name=${encodeURIComponent(item.preview)}`;
            const band = document.createElement("span");
            band.className = "watch-band";
            band.textContent = `LoRA ${index + 1}`;
            card.append(box, photo, band);
          } else if (item) {
            const wait = document.createElement("div");
            wait.className = "train-result-wait";
            wait.textContent = "見本は描けませんでした";
            card.append(wait);
          } else {
            const ring = document.createElement("div");
            ring.className = "watch-ring";
            const label = document.createElement("span");
            label.textContent = "0%";
            ring.append(label);
            card.append(ring);
          }
          cards.append(card);
        });
      }
      const ring = cards.querySelector(".watch-ring");
      if (ring) {
        ring.style.setProperty("--p", `${Math.round(ratio * 100)}%`);
        ring.querySelector("span").textContent = `${Math.round(ratio * 100)}%`;
      }
      keep.hidden = running || data.state !== "done" || !candidates.length;
      paintChosen();
      paintSample(data, candidates);
    }

    async function refresh() {
      if (ticking) return;
      ticking = true;
      try {
        const response = await fetch("/api/train/status");
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "進みを確認できませんでした。");
        latest = data;
        if (data.dataset && known?.id !== data.dataset) {
          const view = await fetch(`/api/train/dataset?id=${encodeURIComponent(data.dataset)}`);
          const body = await view.json().catch(() => ({}));
          if (view.ok) known = body;
        }
        const running = data.state === "running";
        const total = Number(data.total) || 0;
        const step = Number(data.step) || 0;
        const percent = total > 0 ? Math.min(100, Math.round((step / total) * 100)) : 0;
        bar.style.width = running || data.state === "done" ? `${percent}%` : "0%";
        stop.hidden = !running;
        if (running) {
          if (!clock || step < clockStep) {
            clock = Date.now();
            clockStep = step;
          }
          const gained = step - clockStep;
          const elapsed = (Date.now() - clock) / 1000;
          title.textContent = step > 0 ? "トレーニング中" : "お待ちください...";
          eta.textContent = gained > 0 && total > step
            ? `完了までの推定時間 ${clockText((total - step) / (gained / elapsed))}`
            : "";
          const epochs = Math.max(1, Number(known?.epochs) || 1);
          const epoch = Math.min(epochs, (data.candidates || []).length + 1);
          const loss = data.loss == null ? "" : ` Loss: ${data.loss}`;
          meta.textContent = total ? `Steps: ${step}/${total} (${percent}%)${loss} Epoch: ${epoch}/${epochs}` : (data.message || "");
        } else if (data.state === "done") {
          title.textContent = "トレーニング完了";
          eta.textContent = "";
          meta.textContent = data.message || "残したいカードを選んで保存してください。";
        } else if (data.state === "stopped") {
          title.textContent = "トレーニングを停止しました";
          eta.textContent = "";
          meta.textContent = data.message || "";
        } else if (data.state === "error") {
          title.textContent = "トレーニングが止まりました";
          eta.textContent = "";
          meta.textContent = data.message || "";
        } else {
          title.textContent = "学習は始まっていません";
          eta.textContent = "";
          meta.textContent = "学習を始めると、ここに進みと見本が出ます。";
        }
        paintCards(data);
      } catch (error) {
        title.textContent = "進みを確認できませんでした";
        meta.textContent = error.message || "";
      } finally {
        ticking = false;
      }
    }

    all.addEventListener("change", () => {
      cards.querySelectorAll("input[type=checkbox]").forEach((box) => {
        box.checked = all.checked;
        if (all.checked) chosen.add(box.dataset.file);
        else chosen.delete(box.dataset.file);
      });
      paintChosen();
    });
    stop.addEventListener("click", async () => {
      try {
        await trainPost("/api/train/stop", {});
        title.textContent = "学習を止めています";
      } catch (error) {
        meta.textContent = error.message;
      }
    });
    keep.addEventListener("click", async () => {
      if (!chosen.size || !latest?.dataset) return;
      if (!window.confirm(`選んだ ${chosen.size} 個を保存します。選んでいないものは消えます。`)) return;
      keep.disabled = true;
      try {
        const saved = await trainPost("/api/train/keep", { dataset: latest.dataset, files: [...chosen] });
        chosen.clear();
        cards.dataset.shape = "";
        sample.dataset.key = "";
        title.textContent = `${(saved.saved || []).length} 個保存しました。`;
        await refresh();
      } catch (error) {
        meta.textContent = error.message;
        keep.disabled = false;
      }
    });
    const loop = () => refresh().finally(() => setTimeout(loop, 2000));
    loop();
  }

  const watchPage = location.pathname === "/lora" && new URLSearchParams(location.search).get("watch") === "1";
  if (location.pathname === "/lora" && !watchPage) {
    document.body.classList.add("lora-page");
    document.title = "LoRA · Atelier R";
    home.setAttribute("open", "");
    showLoraTab("history");
    loadLoraHome().catch((error) => {
      historyBoard.textContent = error.message;
    });
  }
  if (watchPage) setupWatch();
  document.querySelector("#train-close").addEventListener("click", () => dialog.close());
  document.querySelector("#train-scrim").addEventListener("click", () => dialog.close());
  document.querySelectorAll(".train-goal .choice").forEach((button) => {
    button.addEventListener("click", () => {
      goal = button.dataset.goal;
      paintGoal();
    });
  });
  triggerInput.addEventListener("input", () => { triggerInput.dataset.touched = "1"; });
  fileInput.addEventListener("change", async () => {
    const files = [...fileInput.files];
    fileInput.value = "";
    if (!files.length) return;
    setTrainStatus("画像を加えています。", false);
    try {
      await ensureDataset();
      for (const file of files) {
        const form = new FormData();
        form.set("dataset", datasetId);
        form.set("image", file);
        const response = await fetch("/api/train/image", { method: "POST", body: form });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "画像を加えられませんでした。");
      }
      renderImages((await ensureDataset()).images);
      setTrainStatus(`${files.length} 枚加えました。`, false);
    } catch (error) {
      setTrainStatus(error.message, true);
    }
  });
  autoButton.addEventListener("click", async () => {
    autoButton.disabled = true;
    setTrainStatus(goal === "face" ? "文章を付けています。最初の1回は、説明用のモデルを取り込むので少し待ちます。" : "タグを付けています。", false);
    try {
      const saved = await ensureDataset();
      const tagged = await trainPost("/api/train/autotag", {
        dataset: saved.id,
        trigger: triggerInput.value.trim(),
        goal,
        drop_face: dropFace.checked,
        overwrite: overwrite.checked,
      });
      renderImages(tagged.images);
      setTrainStatus(tagged.note || `${tagged.changed} 枚に説明を付けました。気になるところは書き直せます。`, false);
    } catch (error) {
      setTrainStatus(error.message, true);
    } finally {
      autoButton.disabled = false;
    }
  });
  startButton.addEventListener("click", async () => {
    const watchTab = window.open("about:blank", "atelier-watch");
    startButton.disabled = true;
    setTrainStatus("学習を始めています。", false);
    try {
      const saved = await ensureDataset();
      if ((saved.images || []).length < 5) throw new Error("画像は 5 枚以上にしてください。");
      seenDone = false;
      picked.clear();
      await trainPost("/api/train/start", {
        dataset: saved.id,
        checkpoint: checkpointInput.value,
        goal,
        trigger: triggerInput.value.trim(),
        name: nameInput.value.trim() || triggerInput.value.trim(),
        rank: Number(rankInput.value),
        repeats: Number(repeatsInput.value),
        epochs: Number(epochInput.value),
        resolution: Number(resolutionInput.value),
        preview_prompt: previewInput.value.trim(),
        output: `${triggerInput.value.trim() || "lora"}_${goal}`,
      });
      if (watchTab) {
        watchTab.location = `/lora?watch=1&t=${Date.now()}`;
        watchTab.focus();
        setTrainStatus("学習を始めました。進みは新しいタブに出ます。", false);
      } else {
        setTrainStatus("進みのタブを開けませんでした。ブラウザでポップアップを許可してください。", true);
      }
      pollTrain();
    } catch (error) {
      if (watchTab && !watchTab.closed) watchTab.close();
      setTrainStatus(error.message, true);
      startButton.disabled = false;
    }
  });
  stopButton.addEventListener("click", async () => {
    try {
      await trainPost("/api/train/stop", {});
      setTrainStatus("学習を止めています。", false);
    } catch (error) {
      setTrainStatus(error.message, true);
    }
  });
  keepButton.addEventListener("click", async () => {
    if (!picked.size) {
      setTrainStatus("残すカードを1つ以上選んでください。", true);
      return;
    }
    const count = picked.size;
    if (!window.confirm(`選んだ ${count} 個を保存します。選んでいないものは消えます。`)) return;
    keepButton.disabled = true;
    try {
      const saved = await trainPost("/api/train/keep", { dataset: datasetId, files: [...picked] });
      picked.clear();
      paintResults([], "", "done");
      await loadOptions();
      const text = `${(saved.saved || []).length} 個保存しました。LoRA の一覧から追加できます。`;
      setTrainStatus(text, false);
      statusLine.textContent = text;
    } catch (error) {
      setTrainStatus(error.message, true);
      keepButton.disabled = false;
    }
  });
  repeatsInput.addEventListener("input", paintPlan);
  epochInput.addEventListener("input", paintPlan);
  paintGoal();
  pollTrain();
}

/* ==== トップ／モデル／クリエイター（疑似SeaArt）2026-12-03 追加 ==== */
(function setupHub() {
  if (location.pathname === "/lora") return;
  const q = (s) => document.querySelector(s);
  const CREATORS = [
    { key: "olivia", name: "オリヴィア・フォン・エクレシア", handle: "@olivia", lv: "Lv.12", badge: "AI秘書",
      avatar: "/olivia-preview.png", avatarLora: "",
      bio: "エクレシア領の令嬢で、亮太様専属のAI秘書。このアトリエで日々の絵を描いています。" },
    { key: "eleanor", name: "エレノア", handle: "@eleanor", lv: "Lv.10", badge: "情報担当",
      avatar: "", avatarLora: "eleanor_character_e07.safetensors",
      bio: "オリヴィアの幼い頃からの付き人で、情報収集と裏取りの担当。眼鏡と青いドレスが目印です。" },
    { key: "sophia", name: "ソフィア", handle: "@sophia", lv: "Lv.8", badge: "見習い",
      avatar: "", avatarLora: "sophia_character_e07.safetensors",
      bio: "エクレシア家の見習い。台本づくりと下準備を担当しています。" },
  ];
  const STYLE_LORAS = [
    "Milkystyle.safetensors", "[Artist] noxtwice Geekpower.safetensors",
    "illustrious_flat_color_v2.safetensors", "fgd428FoggydayStyle_v1.safetensors",
    "re4lity.safetensors", "SimpleLine-v1.safetensors", "Mika.safetensors", "terad4_style.safetensors",
  ];
  const APPS = [
    { mark: "画", name: "生成する", desc: "文章から絵を作る", view: "create" },
    { mark: "学", name: "LoRA学習", desc: "データセットで学習する", view: "lora" },
    { mark: "人", name: "クリエイター", desc: "3人の作品とプロフィール", view: "creator" },
    { mark: "型", name: "モデル一覧", desc: "CheckpointとLoRAのカード", view: "models" },
    { mark: "C", name: "ComfyUI", desc: "ノード画面をこのPCで開く", href: "http://localhost:8188" },
    { mark: "B", name: "BEN3 切り抜き", desc: "ComfyUIのワークフローで開く", href: "http://localhost:8188" },
    { mark: "S", name: "See-through", desc: "ComfyUIのワークフローで開く", href: "http://localhost:8188" },
    { mark: "Q", name: "Qwen-Image-Edit", desc: "ComfyUIのワークフローで開く", href: "http://localhost:8188" },
    { mark: "Sea", name: "SeaArt", desc: "オリヴィアのSeaArtページ", href: "https://www.seaart.ai/user/13350257add7eef8a74d837661071ccf" },
    { mark: "n", name: "note", desc: "くろまるの記事一覧", href: "https://note.com/alphascript" },
    { mark: "X", name: "X", desc: "@kuromaru_web", href: "https://x.com/kuromaru_web" },
    { mark: "A", name: "Alpha Script", desc: "ブログ", href: "https://alphascript.jp/" },
  ];
  let modelsData = null;
  let modelsPromise = null;
  let currentCreator = "olivia";
  let creatorTab = "works";
  let creatorOffset = 0;
  let creatorTotal = 0;
  let currentWork = null;
  let framesDefs = [];
  let framesApplied = {};
  let framesOwned = [];
  let framesPromise = null;
  let blurNsfw = (() => { try { return localStorage.getItem("atelier.blurNsfw") !== "0"; } catch (e) { return true; } })();
  const revealedWorks = new Set();
  const revealedSamples = new Set();
  /* 第三者の画像URLは、http/https とサイト内パスだけを src に通す。 */
  function safeSrc(url) {
    const text = String(url || "").trim();
    if (!text) return "";
    if (text.startsWith("/") && !text.startsWith("//")) return text;
    return /^https?:\/\//i.test(text) ? text : "";
  }
  let topWorksCache = [];
  let creatorWorksCache = [];
  let topFeedMode = "recommend";
  const PAGE = 30;

  function pseudo(seedText, base, spread) {
    let h = 0;
    const text = String(seedText || "");
    for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) >>> 0;
    return base + (spread > 0 ? h % spread : 0);
  }
  function fmt(n) {
    if (n === null || n === undefined) return "—";
    const num = Number(n);
    if (!Number.isFinite(num)) return "—";
    if (num >= 10000) return (num / 1000).toFixed(1).replace(/\.0$/, "") + "K";
    return num.toLocaleString("ja-JP");
  }
  async function api(path) {
    const response = await fetch(path);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "読み込みに失敗しました。");
    return data;
  }
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  /* ---- ビュー切替 ---- */
  const VIEWS = ["top", "create", "lora", "models", "creator", "deco"];
  function setView(name) {
    if (!VIEWS.includes(name)) name = "top";
    document.body.dataset.view = name;
    q("#view-top").hidden = name !== "top";
    q("#view-models").hidden = name !== "models";
    q("#view-creator").hidden = name !== "creator";
    q("#view-deco").hidden = name !== "deco";
    document.querySelectorAll("[data-nav]").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.nav === name));
    });
    const trainBtn = q("#train-open");
    if (trainBtn) trainBtn.setAttribute("aria-pressed", String(name === "lora"));
    if (name === "lora") {
      if (typeof window.openLoraHome === "function") window.openLoraHome();
      else q("#lora-home").setAttribute("open", "");
    } else {
      q("#lora-home").removeAttribute("open");
    }
    if (name === "top") { topLoaded = false; loadTop().catch((error) => { q("#top-works-note").textContent = error.message; }); }
    if (name === "create") loadHistoryFeed();
    if (name === "models") loadModels().catch((error) => { q("#models-note").textContent = error.message; });
    if (name === "creator") loadCreator().catch((error) => { q("#creator-works-note").textContent = error.message; });
    if (name === "deco") loadDeco().catch((error) => { q("#deco-note").textContent = error.message; });
    const sel = name === "top" ? "#view-top" : name === "models" ? "#view-models" : name === "creator" ? "#view-creator" : name === "deco" ? "#view-deco" : "";
    if (sel) q(sel).scrollTop = 0;
  }
  document.querySelectorAll("[data-nav]").forEach((button) => {
    button.addEventListener("click", () => setView(button.dataset.nav));
  });
  const trainOpen = q("#train-open");
  if (trainOpen) {
    const clone = trainOpen.cloneNode(true);
    trainOpen.replaceWith(clone);
    clone.addEventListener("click", () => setView("lora"));
  }


  /* ---- 第3弾: API POST／フレーム／NSFW／Civitai ---- */
  async function apiPost(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || "保存に失敗しました。");
    return data;
  }
  function loadFrames() {
    if (!framesPromise) {
      framesPromise = api("/api/creator/frames").then((data) => {
        framesDefs = data.frames || [];
        framesApplied = data.applied || {};
        framesOwned = data.owned || [];
        return data;
      }).catch((error) => {
        framesPromise = null;
        const note = q("#work-frame-note");
        if (note) note.textContent = `フレーム情報を読み込めませんでした（${error.message}）`;
        return null;
      });
    }
    return framesPromise;
  }
  function frameClassOf(filename) {
    const id = framesApplied[filename];
    return id ? `wf wf-${id}` : "";
  }
  function isBlurred(work) {
    return Boolean(work && work.nsfw && blurNsfw && !revealedWorks.has(work.filename));
  }
  /* モデルカード（Civitai 由来）も、作品と同じ作法でぼかす。クリックで一時表示。 */
  const revealedModels = new Set();
  function modelBlurred(item) {
    return Boolean(item && item.nsfw && blurNsfw && !revealedModels.has(item.id));
  }
  function applyModelThumbBlur(thumb, item) {
    if (!thumb || !item || !item.nsfw) return;
    const blurred = modelBlurred(item);
    thumb.classList.toggle("nsfw-hide", blurred);
    const label = thumb.querySelector(".nsfw-label");
    if (label) label.hidden = !blurred;
    thumb.querySelectorAll("video.model-video").forEach((video) => syncModelVideo(video));
  }
  function applyAllModelThumbBlur() {
    document.querySelectorAll(".model-card2").forEach((card) => {
      if (card._item) applyModelThumbBlur(card.querySelector(".model-thumb"), card._item);
    });
  }
  function syncNsfwToggles() {
    ["#nsfw-blur-top", "#nsfw-blur-creator", "#nsfw-blur-live-top", "#nsfw-blur-live-models"].forEach((sel) => {
      const box = q(sel);
      if (box) box.checked = blurNsfw;
    });
    paintNsfwEye();
  }
  /* 生成フィードの NSFW 切替は本家式にツールバー右端の目のアイコン。
     状態は他の画面の「NSFWをぼかす」と連動する（斜線＝ぼかし中）。 */
  function paintNsfwEye() {
    const btn = q("#nsfw-eye-create");
    if (!btn) return;
    btn.classList.toggle("is-blur", blurNsfw);
    btn.setAttribute("aria-pressed", String(blurNsfw));
    btn.title = blurNsfw ? "NSFWをぼかす：オン（押すと表示します）" : "NSFWを表示中（押すとぼかします）";
  }
  let toastTimer = null;
  function showToast(text) {
    const toast = q("#app-toast");
    if (!toast) return;
    toast.textContent = text;
    toast.hidden = false;
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.hidden = true; }, 2200);
  }
  let inspCat = "all";
  let inspQuery = "";
  function workIsRealistic(work) {
    const text = `${work.prompt || ""} ${work.checkpoint || ""}`.toLowerCase();
    return /realistic|photoreal|realvis|epicrealism|\bphoto\b/.test(text);
  }
  function paintTopWorks() {
    const box = q("#top-works");
    if (!box) return;
    const items = [...topWorksCache];
    if (topFeedMode === "new") items.sort((a, b) => (b.created || 0) - (a.created || 0));
    if (topFeedMode === "popular") items.sort((a, b) => pseudo(b.filename + "like", 40, 900) - pseudo(a.filename + "like", 40, 900));
    let filtered = items;
    if (inspQuery) {
      const needle = inspQuery.toLowerCase();
      filtered = filtered.filter((w) => String(w.prompt || "").toLowerCase().includes(needle));
    }
    if (inspCat === "character") filtered = filtered.filter((w) => workCreatorOf(w));
    else if (inspCat === "anime") filtered = filtered.filter((w) => !workIsRealistic(w));
    else if (inspCat === "real") filtered = filtered.filter((w) => workIsRealistic(w));
    else if (inspCat === "animal") filtered = filtered.filter((w) => /\b(cat|dog|bird|rabbit|animal|pet|fox|horse)\b/i.test(String(w.prompt || "")));
    fillWorks(box, filtered);
    const note = q("#top-works-search-note");
    if (note) {
      const active = Boolean(inspQuery) || inspCat !== "all";
      note.hidden = !active;
      if (active) note.textContent = `絞り込み中: ${filtered.length} 件${inspQuery ? `（作品検索「${inspQuery}」）` : ""}`;
    }
  }
  function refreshWorkGrids() {
    const topBox = q("#top-works");
    if (topBox && topWorksCache.length) paintTopWorks();
    const creatorBox = q("#creator-works");
    if (creatorBox && creatorWorksCache.length) fillWorks(creatorBox, creatorWorksCache);
  }
  function setBlurNsfw(on) {
    blurNsfw = on;
    try { localStorage.setItem("atelier.blurNsfw", on ? "1" : "0"); } catch (e) { /* 保存できなくても表示は切り替える */ }
    syncNsfwToggles();
    refreshWorkGrids();
    applyAllModelThumbBlur();
    rerenderFeedBlur();
  }
  async function renderFramePicker(work) {
    const box = q("#work-frames");
    if (!box) return;
    await loadFrames();
    box.replaceChildren();
    const mk = (id, label) => {
      const btn = el("button", "frame-choice");
      btn.type = "button";
      btn.setAttribute("aria-pressed", String((work.frame || "") === id));
      if (id) {
        const sw = el("span", `frame-swatch wf wf-${id}`);
        sw.append(el("span", "frame-swatch-inner"));
        btn.append(sw);
      }
      btn.append(el("span", "frame-choice-name", label));
      btn.addEventListener("click", async () => {
        try {
          const data = await apiPost("/api/creator/work-frame", { filename: work.filename, frame: id });
          framesApplied = data.applied || {};
          work.frame = id;
          // 枠のクラスだけを差し替える。className の全置換だと nsfw-hide（ぼかし）まで落ちてしまう。
          const wrap = q("#work-frame-wrap");
          [...wrap.classList].forEach((cls) => { if (cls === "wf" || cls.startsWith("wf-")) wrap.classList.remove(cls); });
          if (id) wrap.classList.add("wf", `wf-${id}`);
          q("#work-frame-note").textContent = id ? "フレームを付けました。" : "フレームを外しました。";
          refreshWorkGrids();
          renderFramePicker(work);
        } catch (error) {
          q("#work-frame-note").textContent = error.message;
        }
      });
      return btn;
    };
    box.append(mk("", "なし"));
    framesDefs.filter((def) => framesOwned.includes(def.id)).forEach((def) => box.append(mk(def.id, `${def.name}（${def.rank}）`)));
  }

  /* ---- デコショップ: フレームの経済圏（クレジット／ガチャ／かけら） ---- */
  let decoData = null;
  async function loadDeco() {
    decoData = await api("/api/creator/deco");
    renderDeco();
  }
  function syncOwnedFromDeco() {
    if (!decoData) return;
    framesOwned = decoData.frames.filter((frame) => frame.owned).map((frame) => frame.id);
  }
  function showDecoResult(result) {
    const box = q("#deco-result");
    if (!box || !result) return;
    if (result.kind === "frame") {
      box.textContent = `「${result.frame.name}」（${result.frame.rank}）を手に入れました！`;
    } else if (result.kind === "duplicate") {
      box.textContent = `「${result.frame.name}」は所持済みだったので、かけら${result.shards}個に変わりました。`;
    } else {
      box.textContent = `かけら${result.shards}個を手に入れました。`;
    }
    box.hidden = false;
  }
  function renderDeco() {
    if (!decoData) return;
    syncOwnedFromDeco();
    q("#deco-credits").textContent = fmt(decoData.credits);
    q("#deco-shards").textContent = fmt(decoData.shards);
    const boxWrap = q("#deco-boxes");
    boxWrap.replaceChildren();
    decoData.boxes.forEach((box) => {
      const card = el("div", "deco-card");
      card.append(el("strong", "deco-card-name", box.name));
      card.append(el("span", "deco-card-desc", box.desc));
      const probs = Object.entries(box.probs).filter(([, w]) => w > 0)
        .map(([k, w]) => `${k === "shards" ? "かけら" : k} ${w}%`).join(" / ");
      card.append(el("span", "deco-card-probs", probs));
      const btn = el("button", "deco-btn");
      btn.type = "button";
      btn.textContent = box.price === 0 ? "無料で引く" : `${fmt(box.price)} クレジットで引く`;
      btn.disabled = !box.available || decoData.credits < box.price;
      if (!box.available) btn.textContent = "本日は引き終わりました";
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const data = await apiPost("/api/creator/deco-gacha", { box: box.id });
          decoData = data;
          renderDeco();
          showDecoResult(data.result);
        } catch (error) {
          q("#deco-note").textContent = error.message;
          btn.disabled = false;
        }
      });
      card.append(btn);
      boxWrap.append(card);
    });
    const grid = q("#deco-frames");
    grid.replaceChildren();
    decoData.frames.forEach((frame) => {
      const card = el("div", "deco-card");
      const sw = el("span", `frame-swatch wf wf-${frame.id}`);
      sw.append(el("span", "frame-swatch-inner"));
      card.append(sw);
      card.append(el("strong", "deco-card-name", `${frame.name}（${frame.rank}）`));
      card.append(el("span", "deco-card-desc", frame.desc));
      if (frame.owned) {
        card.append(el("span", "deco-owned", "所持済み"));
      } else {
        const row = el("div", "deco-card-row");
        const buy = el("button", "deco-btn");
        buy.type = "button";
        buy.textContent = `${fmt(frame.price)} クレジット`;
        buy.disabled = decoData.credits < frame.price;
        buy.addEventListener("click", async () => {
          buy.disabled = true;
          try {
            decoData = await apiPost("/api/creator/deco-buy", { frame: frame.id });
            renderDeco();
            q("#deco-note").textContent = `「${frame.name}」を購入しました。`;
          } catch (error) {
            q("#deco-note").textContent = error.message;
            buy.disabled = false;
          }
        });
        const ex = el("button", "deco-btn sub");
        ex.type = "button";
        ex.textContent = `かけら${decoData.exchange_shards}個と交換`;
        ex.disabled = decoData.shards < decoData.exchange_shards;
        ex.addEventListener("click", async () => {
          ex.disabled = true;
          try {
            decoData = await apiPost("/api/creator/deco-exchange", { frame: frame.id });
            renderDeco();
            q("#deco-note").textContent = `「${frame.name}」をかけらと交換しました。`;
          } catch (error) {
            q("#deco-note").textContent = error.message;
            ex.disabled = false;
          }
        });
        row.append(buy, ex);
        card.append(row);
      }
      grid.append(card);
    });
  }

  /* ---- Civitai モデル詳細 ---- */
  let civitaiDetail = null;
  let civitaiOpenSeq = 0;
  async function openCivitaiModel(item, kind) {
    const seq = ++civitaiOpenSeq;
    currentModel = { item, kind };
    civitaiDetail = null;
    const dialog = q("#model-detail");
    q("#model-title").textContent = item.name || item.id;
    const badge = q("#model-kind-badge");
    const baseShort = BASE_SHORT[baseOf(item)] || "";
    badge.textContent = (kind === "loras" ? "LoRA" : "Checkpoint") + (baseShort ? ` | ${baseShort}` : "") + " | Civitai";
    badge.className = "kind-badge static " + (kind === "loras" ? "is-lora" : "is-ckpt");
    const sample = q("#model-sample-img");
    const preview = safeSrc(item.preview);
    if (preview) { sample.src = preview; sample.hidden = false; } else { sample.removeAttribute("src"); sample.hidden = true; }
    // 前に開いたモデルの情報を残さないよう、詳細領域をまず空に戻す。
    q("#model-stats").replaceChildren();
    q("#model-rate").textContent = "";
    q("#model-author").replaceChildren();
    q("#model-desc").textContent = "";
    q("#model-triggers").replaceChildren();
    q("#model-facts").replaceChildren();
    q("#model-versions").replaceChildren(el("span", "hint", "読み込んでいます…"));
    q("#model-works").replaceChildren();
    q("#model-works-note").textContent = "";
    const mainBtn = q("#model-main-btn");
    mainBtn.disabled = true;
    mainBtn.textContent = "読み込んでいます…";
    mainBtn.onclick = null;
    q("#model-note").textContent = "";
    if (!dialog.open) dialog.showModal();
    try {
      const detail = await api(`/api/creator/civitai-model?model_id=${encodeURIComponent(item.civitai_model_id)}`);
      if (seq !== civitaiOpenSeq) return;
      civitaiDetail = detail;
      renderCivitaiDetail(detail, item);
    } catch (error) {
      if (seq !== civitaiOpenSeq) return;
      // 失敗時も「読み込んでいます…」を残さず、エラー状態を明示する。
      q("#model-versions").replaceChildren(el("span", "hint", "読み込めませんでした。"));
      q("#model-note").textContent = error.message;
      mainBtn.disabled = true;
      mainBtn.textContent = "読み込めませんでした";
    }
  }
  function renderCivitaiDetail(detail, item) {
    const stats = q("#model-stats");
    stats.replaceChildren();
    [["DL数", fmt(detail.downloads)], ["お気に入り", fmt(detail.favorites)], ["評価", detail.rating ? Number(detail.rating).toFixed(1) : "—"]].forEach(([label, value]) => {
      const stat = el("div", "stat");
      stat.append(el("b", "", value), el("span", "", label));
      stats.append(stat);
    });
    q("#model-rate").textContent = detail.rating ? `★ ${Number(detail.rating).toFixed(1)}` : "";
    const authorBox = q("#model-author");
    authorBox.replaceChildren();
    const avatarSrc = safeSrc(detail.creator_avatar);
    if (avatarSrc) {
      const av = el("img", "creator-card-avatar");
      av.alt = "";
      av.src = avatarSrc;
      authorBox.append(av);
    }
    authorBox.append(el("strong", "", detail.creator_name || "Civitai"), el("span", "hint", "Civitai 作者"));
    q("#model-desc").textContent = detail.description || "（説明はありません）";
    const versions = q("#model-versions");
    versions.replaceChildren();
    let selected = detail.versions.find((v) => v.id === item.civitai_version_id) || detail.versions[0];
    detail.versions.forEach((version) => {
      const pill = el("button", "chip", (version.name || version.id) + (version.local_id ? " ✓" : ""));
      pill.type = "button";
      pill.setAttribute("aria-pressed", String(version === selected));
      pill.addEventListener("click", () => {
        selected = version;
        versions.querySelectorAll(".chip").forEach((b) => b.setAttribute("aria-pressed", String(b === pill)));
        paintCivitaiVersion(detail, version);
      });
      versions.append(pill);
    });
    if (selected) paintCivitaiVersion(detail, selected);
  }
  function paintCivitaiVersion(detail, version) {
    const sample = q("#model-sample-img");
    const first = (version.images || []).find((image) => image.type !== "video") || (version.images || [])[0];
    const firstSrc = first ? safeSrc(first.url) : "";
    if (firstSrc) { sample.src = firstSrc; sample.hidden = false; } else { sample.removeAttribute("src"); sample.hidden = true; }
    const triggers = q("#model-triggers");
    triggers.replaceChildren();
    (version.trained_words || []).forEach((word) => triggers.append(el("span", "mini-chip", word)));
    if (!(version.trained_words || []).length) triggers.append(el("span", "hint", "トリガーワードはありません。"));
    const facts = q("#model-facts");
    facts.replaceChildren(
      factRow("種類", detail.kind === "loras" ? "LoRA" : "Checkpoint"),
      factRow("ベース", version.base_model),
      factRow("公開日", version.published_at ? new Date(version.published_at).toLocaleDateString("ja-JP") : ""),
      factRow("ファイル", (version.files || []).map((f) => `${f.name}（${f.size_kb ? fmt(Math.round(f.size_kb / 1024)) + " MB" : "?"}）`).join("、")),
      factRow("入手元", "Civitai"),
      factRow("Civitai model id", detail.civitai_model_id),
      factRow("Civitai version id", version.id)
    );
    if (detail.url) {
      const row = el("div", "fact-row");
      const dd = el("dd");
      const link = el("a", "model-link", detail.url);
      link.href = detail.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      dd.append(link);
      row.append(el("dt", "", "出典"), dd);
      facts.append(row);
    }
    const worksBox = q("#model-works");
    worksBox.replaceChildren();
    (version.images || []).forEach((image) => {
      const cell = el("button", "civitai-sample");
      cell.type = "button";
      if (image.type === "video") {
        const vid = el("video", "civitai-sample-video");
        vid.muted = true;
        vid.loop = true;
        vid.playsInline = true;
        vid.preload = "metadata";
        vid.src = safeSrc(image.url);
        cell.append(vid, el("span", "kind-badge is-video-static", "動画"));
        if (!(image.nsfw && blurNsfw && !revealedSamples.has(image.url))) vid.play().catch(() => {});
      } else {
        const img = el("img");
        img.loading = "lazy";
        img.alt = "";
        img.src = safeSrc(image.url);
        cell.append(img);
      }
      // Civitai 側で NSFW とされたサンプルは、作品と同じくぼかす（1回目のクリックで表示）。
      if (image.nsfw && blurNsfw && !revealedSamples.has(image.url)) {
        cell.classList.add("nsfw-hide");
        cell.append(el("span", "nsfw-label", "NSFW"));
      }
      cell.addEventListener("click", () => {
        if (cell.classList.contains("nsfw-hide")) {
          cell.classList.remove("nsfw-hide");
          const label = cell.querySelector(".nsfw-label");
          if (label) label.remove();
          revealedSamples.add(image.url);
          return;
        }
        const meta = image.meta || {};
        const parts = [];
        if (meta.prompt) parts.push(`プロンプト: ${meta.prompt}`);
        if (meta.negativePrompt) parts.push(`ネガティブ: ${meta.negativePrompt}`);
        if (meta.seed !== undefined && meta.seed !== null) parts.push(`シード: ${meta.seed}`);
        if (meta.sampler) parts.push(`サンプラー: ${meta.sampler}`);
        if (meta.steps) parts.push(`ステップ: ${meta.steps}`);
        if (meta.cfgScale) parts.push(`CFG: ${meta.cfgScale}`);
        if (meta.Size) parts.push(`サイズ: ${meta.Size}`);
        q("#model-works-note").textContent = parts.length ? parts.join(" ／ ") : "この画像には生成条件が付いていません。";
      });
      worksBox.append(cell);
    });
    q("#model-works-note").textContent = (version.images || []).length ? "サンプル画像を押すと、その画像の生成条件を表示します。" : "サンプル画像はありません。";
    const btn = q("#model-main-btn");
    if (version.local_id) {
      btn.textContent = "創作";
      btn.disabled = false;
      btn.onclick = () => createFromModel({ id: version.local_id, local_id: version.local_id, name: detail.name }, detail.kind);
    } else {
      btn.textContent = "DLする";
      btn.disabled = false;
      btn.onclick = () => startCivitaiDownload(detail, version);
    }
  }
  async function startCivitaiDownload(detail, version) {
    const btn = q("#model-main-btn");
    const note = q("#model-note");
    const dialog = q("#model-detail");
    btn.disabled = true;
    btn.textContent = "DL中…";
    note.textContent = "Civitai からダウンロードしています。大きなファイルでは少し時間がかかります。";
    try {
      const started = await apiPost("/api/creator/civitai-download", { model_id: detail.civitai_model_id, version_id: version.id });
      // 確認は最大で約6分まで。ダイアログを閉じたら追跡をやめる（DL自体は裏で続く）。
      const maxTries = 240;
      for (let tries = 0; ; tries++) {
        if (!dialog.open) return;
        if (tries >= maxTries) throw new Error("ダウンロードの確認がタイムアウトしました。モデル一覧を開き直して、入っているか確認してください。");
        await new Promise((resolve) => setTimeout(resolve, 1500));
        const job = await api(`/api/creator/civitai-download?id=${encodeURIComponent(started.job)}`);
        if (job.state === "starting" || job.state === "downloading") {
          btn.textContent = job.total ? `DL中… ${Math.floor(job.received * 100 / job.total)}%` : "DL中…";
          continue;
        }
        if (job.state === "done") {
          version.local_id = job.local_id;
          note.textContent = "ダウンロードが終わりました。モデル一覧にも追加されています。";
          modelsPromise = null;
          modelsData = null;
          paintCivitaiVersion(detail, version);
          return;
        }
        throw new Error(job.error || "ダウンロードに失敗しました。");
      }
    } catch (error) {
      note.textContent = error.message;
      btn.disabled = false;
      btn.textContent = "DLする";
    }
  }

  /* ---- 作品グリッドと詳細 ---- */
  const CREATOR_SHORT = { olivia: "オリヴィア", eleanor: "エレノア", sophia: "ソフィア" };
  const CREATOR_DOT = { olivia: "#e7c66a", eleanor: "#5aa2ff", sophia: "#5fd68a" };
  function workCreatorOf(work) {
    const loras = work.loras || [];
    for (const creator of CREATORS) {
      if (creator.avatarLora && loras.includes(creator.avatarLora)) return creator;
    }
    for (const creator of CREATORS) {
      if (loras.some((id) => String(id).toLowerCase().startsWith(creator.key))) return creator;
    }
    return null;
  }
  function workCheckpointName(work) {
    const info = checkpointItems.find((item) => item.id === work.checkpoint);
    if (info && info.name) return info.name;
    return String(work.checkpoint || "").replace(/\.safetensors$/i, "");
  }
  /* 作品カードの題名: 生プロンプトではなく、本家のように「誰の・どのモデルで・いつ」の見栄えする題名を導出する。
     プロンプト全文は従来どおり詳細側で見られる。 */
  function workTitleOf(work, who) {
    if (who) return `${CREATOR_SHORT[who.key] || who.name}の作品`;
    const ckptName = workCheckpointName(work);
    return ckptName ? `${ckptName} の作品` : "Atelier R の作品";
  }
  function workSubOf(work, who) {
    const parts = [];
    const ckptName = workCheckpointName(work);
    if (who && ckptName) parts.push(ckptName);
    if (work.created) {
      const d = new Date(work.created * 1000);
      parts.push(`${d.getMonth() + 1}月${d.getDate()}日`);
    }
    return parts.join(" · ");
  }
  function workCard(work) {
    const card = el("button", "work-card");
    card.type = "button";
    const wrap = el("span", "work-thumb-wrap " + frameClassOf(work.filename));
    const clip = el("span", "thumb-clip");
    const img = el("img", "work-thumb");
    img.loading = "lazy";
    img.alt = "";
    img.src = `/api/creator/thumb?filename=${encodeURIComponent(work.filename)}&w=480`;
    clip.append(img);
    if (isBlurred(work)) {
      clip.classList.add("nsfw-hide");
      clip.append(el("span", "nsfw-label", "NSFW"));
    }
    wrap.append(clip);
    const who = workCreatorOf(work);
    const info = el("span", "work-info");
    const title = el("span", "work-title");
    title.append(el("span", "work-title-main", workTitleOf(work, who)));
    const subText = workSubOf(work, who);
    if (subText) title.append(el("span", "work-title-sub", subText));
    const byline = el("span", "work-byline");
    const author = el("span", "work-author-line");
    const dot = el("span", "work-author-dot");
    dot.style.background = who ? (CREATOR_DOT[who.key] || "#38bdf8") : "#64748b";
    author.append(dot, el("span", "", who ? (CREATOR_SHORT[who.key] || who.name) : "Atelier R"));
    const meta = el("span", "work-meta", `♥ ${fmt(pseudo(work.filename + "like", 40, 900))} ★ ${fmt(pseudo(work.filename + "fav", 5, 300))}`);
    byline.append(author, meta);
    info.append(title, byline);
    card.append(wrap, info);
    card.addEventListener("click", () => {
      if (isBlurred(work)) {
        revealedWorks.add(work.filename);
        clip.classList.remove("nsfw-hide");
        const label = clip.querySelector(".nsfw-label");
        if (label) label.remove();
        return;
      }
      openWork(work.filename);
    });
    return card;
  }
  function fillWorks(container, works, append) {
    if (!append) container.replaceChildren();
    works.forEach((work) => container.append(workCard(work)));
  }
  function factRow(label, value) {
    const wrap = el("div", "fact-row");
    wrap.append(el("dt", "", label), el("dd", "", value === null || value === undefined || value === "" ? "—" : String(value)));
    return wrap;
  }
  async function openWork(filename) {
    const dialog = q("#work-detail");
    q("#work-note").textContent = "読み込んでいます…";
    if (!dialog.open) dialog.showModal();
    try {
      const d = await api(`/api/creator/work?filename=${encodeURIComponent(filename)}`);
      currentWork = d;
      q("#work-image").src = `/api/image?filename=${encodeURIComponent(d.filename)}`;
      const names = (d.creators || []).map((key) => {
        const c = CREATORS.find((entry) => entry.key === key);
        return c ? `${c.name} ${c.handle}` : key;
      });
      q("#work-creator").textContent = names.length ? names.join(" / ") : "Atelier R";
      const authorInfo = CREATORS.find((entry) => entry.key === (d.creators || [])[0]);
      const avatar = q("#work-avatar");
      if (authorInfo && authorInfo.avatar) {
        avatar.style.backgroundImage = `url("${authorInfo.avatar}")`;
        avatar.textContent = "";
      } else {
        avatar.style.backgroundImage = "";
        avatar.textContent = authorInfo ? authorInfo.name.slice(0, 1) : "A";
      }
      q("#work-date").textContent = d.created
        ? new Date(d.created * 1000).toLocaleDateString("ja-JP", { year: "numeric", month: "long", day: "numeric" })
        : "";
      const statItem = (icon, label, value) => {
        const item = el("span", "work-stat");
        item.append(el("b", "", `${icon} ${value}`), el("span", "", label));
        return item;
      };
      q("#work-stats").replaceChildren(
        statItem("♥", "いいね", fmt(pseudo(d.filename + "like", 40, 900))),
        statItem("★", "お気に入り", fmt(pseudo(d.filename + "fav", 5, 300))),
        statItem("◉", "閲覧", fmt(pseudo(d.filename + "view", 800, 9000)))
      );
      const ckpt = checkpointItems.find((item) => item.id === d.checkpoint);
      const facts = q("#work-facts");
      facts.replaceChildren(
        factRow("作成日時", d.created ? new Date(d.created * 1000).toLocaleString("ja-JP") : ""),
        factRow("画像サイズ", d.width && d.height ? `${d.width}×${d.height}` : ""),
        factRow("モデル", ckpt ? ckpt.name : d.checkpoint),
        factRow("LoRA", (d.loras || []).length
          ? d.loras.map((item) => {
              const info = loraById(item.id);
              return `${info ? info.name : item.id}（強さ ${Number(item.strength).toFixed(1)}）`;
            }).join("、")
          : "なし"),
        factRow("シード", d.seed),
        factRow("ステップ", d.steps),
        factRow("CFG", d.cfg),
        factRow("サンプラー", d.sampler)
      );
      q("#work-prompt").textContent = d.prompt || "（プロンプトを読み取れませんでした）";
      q("#work-negative").textContent = d.negative || "（なし）";
      const missing = (d.loras || []).filter((item) => !loraById(item.id)).map((item) => item.id);
      q("#work-note").textContent = missing.length
        ? `今は無い LoRA（${missing.join("、")}）は、読み込みから外れます。`
        : "";
      const frameWrap = q("#work-frame-wrap");
      frameWrap.className = "detail-frame " + (d.frame ? `wf wf-${d.frame}` : "");
      const blurredHere = Boolean(d.nsfw && blurNsfw && !revealedWorks.has(d.filename));
      frameWrap.classList.toggle("nsfw-hide", blurredHere);
      if (blurredHere) {
        const note = q("#work-note");
        note.textContent = (note.textContent ? note.textContent + " " : "") + "NSFWのためぼかしています。画像をクリックすると表示します。";
      }
      renderFramePicker(d);
    } catch (error) {
      q("#work-note").textContent = error.message;
    }
  }
  q("#work-close").addEventListener("click", () => q("#work-detail").close());
  q("#work-image").addEventListener("click", () => {
    const wrap = q("#work-frame-wrap");
    if (wrap.classList.contains("nsfw-hide")) {
      wrap.classList.remove("nsfw-hide");
      if (currentWork) revealedWorks.add(currentWork.filename);
      // 表示したあとは、ぼかし中である旨の文言も一緒に消す。
      const note = q("#work-note");
      note.textContent = note.textContent.replaceAll("NSFWのためぼかしています。画像をクリックすると表示します。", "").trim();
    }
  });
  q("#work-scrim").addEventListener("click", () => q("#work-detail").close());
  function workSettingsOf(d) {
    return {
      checkpoint: checkpointItems.some((item) => item.id === d.checkpoint) ? d.checkpoint : checkpointSelect.value,
      loras: (d.loras || []).filter((item) => loraById(item.id)).map((item) => ({ id: item.id, strength: Number(item.strength) })),
      prompt: d.prompt || "",
      negative: d.negative || DEFAULT_NEGATIVE,
      ratio: "custom",
      width: d.width || 768,
      height: d.height || 1344,
      count: 1,
      steps: d.steps || 28,
      seed: d.seed,
    };
  }
  function applyWorkSettings(d, submit) {
    q("#work-detail").close();
    applySettings(workSettingsOf(d));
    setView("create");
    statusLine.classList.remove("error");
    if (submit) {
      form.requestSubmit();
    } else {
      statusLine.textContent = "作品の設定を読み込みました。「生成する」で同じ条件から作れます。";
    }
  }
  q("#work-create").addEventListener("click", () => {
    const d = currentWork;
    if (!d) return;
    applyWorkSettings(d, false);
  });
  async function regenerateWork(filename) {
    try {
      const d = await api(`/api/creator/work?filename=${encodeURIComponent(filename)}`);
      applyWorkSettings(d, true);
    } catch (error) {
      statusLine.classList.add("error");
      statusLine.textContent = error.message;
    }
  }

  /* ---- 詳細データから派生生成を始める（ビューアの「編集」用） ---- */
  function startVariationFromDetail(mode, d, pad) {
    if (!d) return;
    const base = workSettingsOf(d);
    const ckptItem = checkpointItems.find((item) => item.id === base.checkpoint);
    const settings = {
      ...base,
      checkpointName: ckptItem ? ckptItem.name : base.checkpoint,
      loras: base.loras.map((item) => {
        const info = loraById(item.id);
        return { ...item, name: info ? info.name : item.id };
      }),
      ratioLabel: `${base.width}×${base.height}`,
      created: new Date().toLocaleString("ja-JP"),
      kindLabel: mode === "vary" ? "似た絵" : "背景を拡張",
      base: ckptItem ? baseOf(ckptItem) : "sdxl",
    };
    const payload = {
      mode,
      checkpoint: base.checkpoint,
      loras: base.loras.map((item) => ({ id: item.id, strength: item.strength })),
      prompt: base.prompt,
      negative: base.negative,
      ratio: "custom",
      width: base.width,
      height: base.height,
      source: { filename: d.filename, subfolder: "" },
    };
    if (settings.base === "sdxl" && STEPS_CHOICES.includes(Number(base.steps))) {
      payload.steps = Number(base.steps);
    }
    if (mode === "expand") payload.pad = pad;
    setView("create");
    startJob(payload, settings);
  }

  /* ---- 生成画面の履歴フィード（本家式: 縦フィード＋タスクカード＋日付見出し） ----
     作品索引を 30 件ずつ読み、チャット式に古い順（下が新しい）で並べる。
     同じ条件の連続生成は 1 カードにまとめる。この画面で生成した結果は
     feedAddSession が末尾へ追加し、最下部へスクロールする。 */
  const FEED_PAGE = 30;
  const feedState = {
    started: false,
    done: false,
    loading: false,
    offset: 0,
    total: 0,
    shown: new Set(),
    scrolledOnce: false,
    scrollAfterLoad: false,
    following: true,
    pinning: false,
  };

  function feedDateKey(sec) {
    const d = new Date((sec || 0) * 1000);
    return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
  }
  function feedDateLabel(sec) {
    const d = new Date((sec || 0) * 1000);
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const day = new Date(d.getFullYear(), d.getMonth(), d.getDate());
    const diff = Math.round((today - day) / 86400000);
    const week = ["日", "月", "火", "水", "木", "金", "土"][d.getDay()];
    if (diff === 0) return `今日 ${d.getMonth() + 1}月${d.getDate()}日（${week}）`;
    if (diff === 1) return `昨日 ${d.getMonth() + 1}月${d.getDate()}日（${week}）`;
    const year = d.getFullYear() !== now.getFullYear() ? `${d.getFullYear()}年` : "";
    return `${year}${d.getMonth() + 1}月${d.getDate()}日（${week}）`;
  }
  function feedTimeText(sec) {
    const d = new Date((sec || 0) * 1000);
    return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
  }
  function feedGroupKey(entry) {
    return [entry.prompt || "", entry.checkpoint || "", entry.width || "", entry.height || ""].join("\n");
  }
  async function copyPromptText(text) {
    const value = String(text || "");
    try {
      await navigator.clipboard.writeText(value);
      statusLine.classList.remove("error");
      statusLine.textContent = "プロンプトをコピーしました。";
      return;
    } catch (error) { /* クリップボードが使えない環境では下の方法で */ }
    const area = document.createElement("textarea");
    area.value = value;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.append(area);
    area.select();
    try {
      document.execCommand("copy");
      statusLine.classList.remove("error");
      statusLine.textContent = "プロンプトをコピーしました。";
    } catch (error) {
      statusLine.classList.add("error");
      statusLine.textContent = "コピーできませんでした。詳細から全文を確認できます。";
    }
    area.remove();
  }
  /* カードの「コピー」は、作品の設定を入力欄へ上書きで移す（本家式）。
     詳細が取れれば設定一式、取れなければプロンプトだけを移す。 */
  async function pasteWorkToForm(entry) {
    try {
      const d = await api(`/api/creator/work?filename=${encodeURIComponent(entry.filename)}`);
      applySettings(workSettingsOf(d));
      statusLine.classList.remove("error");
      statusLine.textContent = "作品の設定を入力欄に移しました。";
    } catch (error) {
      promptBox.value = entry.prompt || "";
      paintTriggers();
      statusLine.classList.remove("error");
      statusLine.textContent = "プロンプトを入力欄に移しました。";
    }
    promptBox.focus();
  }
  function feedFigure(image, settings, nsfw, workEntry) {
    const figure = document.createElement("figure");
    figure.className = "feed-fig";
    figure.entry = { image, settings };
    if (workEntry) figure._workEntry = workEntry;
    const clip = el("span", "thumb-clip");
    const img = el("img");
    img.loading = "lazy";
    img.alt = "生成した画像";
    img.src = image.thumbUrl || image.url;
    clip.append(img);
    if (nsfw) {
      clip.classList.add("nsfw-hide");
      clip.append(el("span", "nsfw-label", "NSFW"));
    } else if (workEntry && workEntry.nsfw) {
      /* 表示中の NSFW サムネイルには本家式の赤い警告三角（左上）を付ける */
      clip.append(el("span", "nsfw-tri"));
    }
    figure.append(clip);
    const mark = document.createElement("button");
    mark.type = "button";
    mark.className = "pick-mark";
    mark.textContent = "✓";
    mark.setAttribute("aria-label", "この絵を選ぶ");
    mark.addEventListener("click", (event) => {
      event.stopPropagation();
      toggleSelected(figure);
    });
    figure.append(mark);
    clip.addEventListener("click", () => {
      if (document.body.classList.contains("select-mode")) {
        toggleSelected(figure);
        return;
      }
      if (clip.classList.contains("nsfw-hide")) {
        clip.classList.remove("nsfw-hide");
        const label = clip.querySelector(".nsfw-label");
        if (label) label.remove();
        if (workEntry && workEntry.nsfw && !clip.querySelector(".nsfw-tri")) {
          clip.append(el("span", "nsfw-tri"));
        }
        if (image.filename) revealedWorks.add(image.filename);
        return;
      }
      if (image.filename) openImageViewer(image.filename, figure);
    });
    return figure;
  }
  /* 本家式カード: サムネイル列 → ピル＋プロンプト全文＋チップ（右） → メタ＋操作 */
  function feedCardShell(kindLabel, prompt, chips, metaText, onPromptClick) {
    const card = el("article", "task-card");
    const thumbs = el("div", "task-thumbs");
    card.append(thumbs);
    const main = el("div", "task-main");
    main.append(el("span", "kind-badge static", kindLabel));
    const promptEl = el("p", "task-prompt", prompt || "（プロンプトなし）");
    if (onPromptClick) {
      promptEl.classList.add("clickable");
      promptEl.addEventListener("click", onPromptClick);
    }
    main.append(promptEl);
    main.append(taskChips(chips || []));
    card.append(main);
    const sub = el("div", "task-sub");
    if (metaText) sub.append(el("span", "task-meta", metaText));
    const acts = el("div", "task-actions");
    sub.append(acts);
    card.append(sub);
    return { card, acts, thumbs };
  }
  function feedAct(label, title, onClick) {
    const button = el("button", "task-act", label);
    button.type = "button";
    if (title) button.title = title;
    button.addEventListener("click", onClick);
    return button;
  }
  function historyFigure(entry) {
    const image = {
      url: `/api/image?filename=${encodeURIComponent(entry.filename)}`,
      thumbUrl: `/api/creator/thumb?filename=${encodeURIComponent(entry.filename)}&w=480`,
      filename: entry.filename,
      subfolder: "",
    };
    return feedFigure(image, { seed: entry.seed }, isBlurred(entry), entry);
  }
  function historyCard(group) {
    const first = group[0];
    const loraNames = (first.loras || []).map((id) => {
      const info = loraById(id);
      return info ? info.name : id;
    });
    const chips = [
      workCheckpointName(first),
      ...loraNames,
      first.width && first.height ? `${first.width} x ${first.height}px` : "",
    ];
    const meta = [
      first.seed != null ? `シード ${first.seed}` : "",
      feedTimeText(first.created),
    ].filter(Boolean).join(" · ");
    let firstFigure = null;
    const { card, acts, thumbs } = feedCardShell("画像", first.prompt, chips, meta, () => {
      if (firstFigure) openImageViewer(first.filename, firstFigure);
    });
    card.dataset.history = "1";
    group.forEach((entry) => {
      const fig = historyFigure(entry);
      if (!firstFigure) firstFigure = fig;
      thumbs.append(fig);
      feedState.shown.add(entry.filename);
    });
    acts.append(
      feedAct("コピー", "設定を入力欄に移す（上書き）", () => pasteWorkToForm(first)),
      feedAct("詳細", "ビューアで開く", () => {
        if (firstFigure) openImageViewer(first.filename, firstFigure);
      }),
      feedAct("再生成", "この設定でもう一度作る", () => regenerateWork(first.filename)),
      feedAct("削除", "このタスクの画像を消す", () => {
        deleteFigures([...thumbs.querySelectorAll("figure")]);
      })
    );
    return card;
  }
  /* 古い順（チャット式）に並んだノード列を作る。見出し＋カード。 */
  function buildHistoryNodes(entriesAsc) {
    const nodes = [];
    let headingKey = null;
    let current = null;
    for (const entry of entriesAsc) {
      if (!entry.filename || feedState.shown.has(entry.filename)) continue;
      const dateKey = feedDateKey(entry.created);
      const gkey = feedGroupKey(entry);
      const canJoin = current && current.dateKey === dateKey && current.key === gkey
        && ((entry.created || 0) - current.lastTime) <= 180;
      if (canJoin) {
        current.group.push(entry);
        current.card.querySelector(".task-thumbs").append(historyFigure(entry));
        feedState.shown.add(entry.filename);
        current.lastTime = entry.created || 0;
        current.card._feed.lastTime = current.lastTime;
        continue;
      }
      if (headingKey !== dateKey) {
        const heading = el("h4", "feed-date", feedDateLabel(entry.created));
        heading.dataset.history = "1";
        heading.dataset.datekey = dateKey;
        nodes.push(heading);
        headingKey = dateKey;
      }
      const group = [entry];
      const card = historyCard(group);
      card._feed = {
        key: gkey, dateKey,
        firstTime: entry.created || 0, lastTime: entry.created || 0, group,
      };
      nodes.push(card);
      current = { card, group, key: gkey, dateKey, lastTime: entry.created || 0 };
    }
    return nodes;
  }
  function prependHistoryNodes(nodes) {
    const galleryBox = q("#gallery");
    if (!galleryBox || !nodes.length) return;
    const scroller = document.querySelector("main");
    const before = scroller ? scroller.scrollHeight : 0;
    const firstHeading = galleryBox.querySelector(".feed-date");
    const lastHeading = [...nodes].reverse().find((n) => n.classList && n.classList.contains("feed-date"));
    if (firstHeading && lastHeading && lastHeading.dataset.datekey === firstHeading.dataset.datekey) {
      nodes.splice(nodes.indexOf(lastHeading), 1);
    }
    const firstCard = galleryBox.querySelector(".task-card[data-history]");
    const lastCard = [...nodes].reverse().find((n) => n._feed);
    if (firstCard && firstCard._feed && lastCard) {
      const a = lastCard._feed;
      const b = firstCard._feed;
      if (a.dateKey === b.dateKey && a.key === b.key && (b.firstTime - a.lastTime) <= 180) {
        const target = firstCard.querySelector(".task-thumbs");
        const srcThumbs = [...lastCard.querySelectorAll(".task-thumbs figure")];
        srcThumbs.reverse().forEach((fig) => target.prepend(fig));
        b.group = [...a.group, ...b.group];
        b.firstTime = a.firstTime;
        nodes.splice(nodes.indexOf(lastCard), 1);
      }
    }
    const ref = galleryBox.firstChild;
    nodes.forEach((node) => galleryBox.insertBefore(node, ref));
    if (scroller) scroller.scrollTop += scroller.scrollHeight - before;
  }
  function scrollFeedBottom(smooth) {
    const scroller = document.querySelector("main");
    if (!scroller) return;
    if (!smooth) {
      scroller.scrollTo({ top: scroller.scrollHeight, behavior: "auto" });
      return;
    }
    /* スムーズスクロール中は、途中のスクロールイベントで following が
       外れないよう pinning で保護し、着地後に最終位置へ合わせ直す。 */
    feedState.pinning = true;
    scroller.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" });
    setTimeout(() => {
      feedState.pinning = false;
      if (feedState.following) {
        scroller.scrollTo({ top: scroller.scrollHeight, behavior: "auto" });
        feedState.following = feedNearBottom();
        paintFeedBottomBtn();
      }
    }, 650);
  }
  /* 自動スクロールは「フィード下部にいるとき」だけ追随する（本家式）。
     履歴を上に探している間は、キュー追加・生成完了でも画面を動かさない。
     following はスクロール位置から常に更新し、下部へ戻れば追随が復活する。 */
  function feedNearBottom() {
    const scroller = document.querySelector("main");
    if (!scroller) return true;
    return scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <= 160;
  }
  function scrollFeedBottomIfFollowing(smooth) {
    if (feedState.following) scrollFeedBottom(smooth);
  }
  window.feedScrollIfFollowing = function (smooth) {
    const view = document.body.dataset.view;
    if (view && view !== "create") return;
    scrollFeedBottomIfFollowing(smooth);
  };
  const feedScrollerEl = document.querySelector("main");
  if (feedScrollerEl) {
    feedScrollerEl.addEventListener("scroll", () => {
      if (!feedState.pinning) {
        feedState.following = feedNearBottom();
      } else if (feedNearBottom()) {
        feedState.following = true;
      }
      paintFeedBottomBtn();
    }, { passive: true });
  }
  /* 上にスクロールして履歴を見ている間だけ、右下に「▼（最下部へ戻る）」を
     浮かせる（本家式）。下部に戻れば消える。 */
  function paintFeedBottomBtn() {
    const btn = q("#feed-bottom-btn");
    if (!btn) return;
    const galleryBox = q("#gallery");
    const hasCards = Boolean(galleryBox && galleryBox.querySelector(".task-card"));
    btn.hidden = feedState.following || !hasCards;
  }
  const feedBottomBtn = q("#feed-bottom-btn");
  if (feedBottomBtn) {
    feedBottomBtn.addEventListener("click", () => {
      feedState.following = true;
      scrollFeedBottom(true);
      paintFeedBottomBtn();
    });
  }
  async function loadHistoryFeed(reset = false, more = false) {
    const galleryBox = q("#gallery");
    if (!galleryBox) return;
    if (reset) {
      galleryBox.querySelectorAll("[data-history]").forEach((node) => node.remove());
      feedState.offset = 0;
      feedState.total = 0;
      feedState.done = false;
      feedState.started = false;
      const kept = new Set();
      galleryBox.querySelectorAll("figure").forEach((fig) => {
        if (fig.entry && fig.entry.image && fig.entry.image.filename) kept.add(fig.entry.image.filename);
      });
      feedState.shown = kept;
    }
    if (feedState.loading) return;
    if (feedState.started && !more) return;
    if (feedState.done) return;
    if (!checkpointItems.length && !feedState.started) {
      /* モデル名・LoRA名の解決には options の読み込みが要る。先に組むと
         チップがファイル名のまま固定されるため、少し待ってから組み直す。 */
      feedState.optionsWaits = (feedState.optionsWaits || 0) + 1;
      if (feedState.optionsWaits <= 20) {
        setTimeout(() => loadHistoryFeed(false, true), 700);
        return;
      }
    }
    feedState.loading = true;
    try {
      const data = await api(`/api/creator/works?offset=${feedState.offset}&limit=${FEED_PAGE}`);
      const works = data.works || [];
      feedState.total = data.total || 0;
      const isFirst = feedState.offset === 0;
      feedState.offset += works.length;
      const nodes = buildHistoryNodes([...works].reverse());
      if (isFirst) nodes.forEach((node) => galleryBox.append(node));
      else prependHistoryNodes(nodes);
      feedState.started = true;
      const note = q("#feed-note");
      if (data.building && !works.length) {
        note.textContent = "作品を読み込んでいます。少し待つと続きが出ます。";
        setTimeout(() => loadHistoryFeed(false, true), 2500);
        return;
      }
      note.textContent = "";
      if (typeof window.applyFeedSearch === "function") window.applyFeedSearch();
      feedState.done = feedState.offset >= feedState.total;
      const moreBtn = q("#feed-more");
      if (moreBtn) moreBtn.hidden = feedState.done;
      if (isFirst && !feedState.scrolledOnce) {
        feedState.scrolledOnce = true;
        scrollFeedBottom(false);
      }
      if (feedState.scrollAfterLoad) {
        feedState.scrollAfterLoad = false;
        scrollFeedBottomIfFollowing(true);
      }
      paintFeedBottomBtn();
    } catch (error) {
      q("#feed-note").textContent = error.message;
    } finally {
      feedState.loading = false;
    }
  }
  window.refreshHistoryFeed = function (scrollBottom = false) {
    if (scrollBottom) feedState.scrollAfterLoad = true;
    loadHistoryFeed(true);
  };
  window.feedSyncAfterDelete = function () {
    const galleryBox = q("#gallery");
    if (!galleryBox) return;
    const nodes = [...galleryBox.children];
    nodes.forEach((node, index) => {
      if (!node.classList.contains("feed-date")) return;
      let hasCard = false;
      for (let j = index + 1; j < nodes.length; j += 1) {
        if (nodes[j].classList.contains("feed-date")) break;
        if (nodes[j].classList.contains("task-card")) { hasCard = true; break; }
      }
      if (!hasCard) node.remove();
    });
  };
  window.feedAddSession = function (images, settings, videos = []) {
    const galleryBox = q("#gallery");
    if (!galleryBox) return;
    const nowSec = Math.floor(Date.now() / 1000);
    const dateKey = feedDateKey(nowSec);
    const headings = galleryBox.querySelectorAll(".feed-date");
    const lastHeading = headings[headings.length - 1];
    if (!lastHeading || lastHeading.dataset.datekey !== dateKey) {
      const heading = el("h4", "feed-date", feedDateLabel(nowSec));
      heading.dataset.datekey = dateKey;
      galleryBox.append(heading);
    }
    const kind = settings.kindLabel && settings.kindLabel.includes("動画") ? "動画"
      : settings.kindLabel && settings.kindLabel !== "テキストから画像" ? settings.kindLabel : "画像";
    const chips = [
      settings.checkpointName || "",
      ...((settings.loras || []).map((item) => item.name || item.id)),
      settings.width && settings.height ? `${settings.width} x ${settings.height}px` : "",
    ];
    const meta = [
      settings.seed != null && settings.seed !== -1 ? `シード ${settings.seed}` : "",
      feedTimeText(nowSec),
    ].filter(Boolean).join(" · ");
    let firstFigure = null;
    const { card, acts, thumbs } = feedCardShell(kind, settings.prompt, chips, meta, () => {
      if (firstFigure && firstFigure.entry.image.filename) {
        openImageViewer(firstFigure.entry.image.filename, firstFigure);
      }
    });
    images.forEach((image) => {
      const fig = feedFigure({ ...image, thumbUrl: image.url }, settings, false, null);
      if (!firstFigure) firstFigure = fig;
      thumbs.append(fig);
      if (image.filename) feedState.shown.add(image.filename);
    });
    (videos || []).forEach((video) => thumbs.append(createVideoFigure(video, settings)));
    acts.append(
      feedAct("コピー", "設定を入力欄に移す（上書き）", () => {
        applySettings(settings);
        statusLine.classList.remove("error");
        statusLine.textContent = "作品の設定を入力欄に移しました。";
        promptBox.focus();
      }),
      feedAct("再生成", "同じ条件でもう一度作る", () => {
        applySettings(settings);
        form.requestSubmit();
      }),
      feedAct("削除", "このタスクの画像を消す", () => {
        deleteFigures([...thumbs.querySelectorAll("figure")]);
      })
    );
    galleryBox.append(card);
    scrollFeedBottomIfFollowing(true);
    paintFeedBottomBtn();
  };
  /* ---- 全画面ビューア（本家式: 黒背景オーバーレイ＋右パネル＋下部固定の復元ボタン） ---- */
  const viewerState = { items: [], index: 0, detail: null };
  function openImageViewer(filename, figure) {
    const card = figure ? figure.closest(".task-card") : null;
    const figs = card ? [...card.querySelectorAll("figure")] : (figure ? [figure] : []);
    const items = [];
    figs.forEach((f) => {
      if (f.entry && f.entry.image && f.entry.image.filename) {
        items.push({ filename: f.entry.image.filename, created: f._workEntry ? f._workEntry.created : null });
      }
    });
    if (!items.length && filename) items.push({ filename, created: null });
    if (!items.length) return;
    viewerState.items = items;
    viewerState.index = Math.max(0, items.findIndex((it) => it.filename === filename));
    q("#viewer").hidden = false;
    document.body.classList.add("viewer-open");
    showViewerItem();
  }
  window.openImageViewer = openImageViewer;
  function closeViewer() {
    q("#viewer").hidden = true;
    document.body.classList.remove("viewer-open");
    viewerState.detail = null;
  }
  function viewerStep(delta) {
    const n = viewerState.items.length;
    if (!n) return;
    viewerState.index = (viewerState.index + delta + n) % n;
    showViewerItem();
  }
  async function showViewerItem() {
    const item = viewerState.items[viewerState.index];
    if (!item) return;
    q("#viewer-image").src = `/api/image?filename=${encodeURIComponent(item.filename)}`;
    const dl = q("#viewer-download");
    dl.href = `/api/image?filename=${encodeURIComponent(item.filename)}`;
    dl.setAttribute("download", item.filename);
    const dots = q("#viewer-dots");
    dots.replaceChildren();
    viewerState.items.forEach((_, i) => {
      const dot = el("button", "viewer-dot" + (i === viewerState.index ? " on" : ""));
      dot.type = "button";
      dot.setAttribute("aria-label", `${i + 1}枚目を表示`);
      dot.addEventListener("click", () => {
        viewerState.index = i;
        showViewerItem();
      });
      dots.append(dot);
    });
    const multi = viewerState.items.length > 1;
    q("#viewer-prev").style.display = multi ? "" : "none";
    q("#viewer-next").style.display = multi ? "" : "none";
    q("#viewer-note").textContent = "読み込んでいます…";
    viewerState.detail = null;
    try {
      const d = await api(`/api/creator/work?filename=${encodeURIComponent(item.filename)}`);
      const current = viewerState.items[viewerState.index];
      if (!current || current.filename !== item.filename) return;
      viewerState.detail = d;
      renderViewerDetail(d, item);
      q("#viewer-note").textContent = "";
    } catch (error) {
      q("#viewer-note").textContent = error.message;
    }
  }
  function factCell(label, value) {
    const cell = el("div", "fact-cell");
    cell.append(el("span", "fact-label", label));
    const val = el("div", "fact-value");
    if (typeof value === "string") val.textContent = value;
    else if (value) val.append(value);
    cell.append(val);
    return cell;
  }
  function renderViewerDetail(d, item) {
    q("#viewer-prompt").textContent = d.prompt || "（プロンプトを読み取れませんでした）";
    const negWrap = q("#viewer-negative-wrap");
    if (d.negative) {
      negWrap.hidden = false;
      q("#viewer-negative").textContent = d.negative;
    } else {
      negWrap.hidden = true;
    }
    const facts = q("#viewer-facts");
    facts.replaceChildren();
    const ckpt = checkpointItems.find((it) => it.id === d.checkpoint);
    const ckptVal = document.createElement("span");
    ckptVal.className = "fact-model";
    if (ckpt && ckpt.preview) {
      const im = document.createElement("img");
      im.src = ckpt.preview;
      im.alt = "";
      ckptVal.append(im);
    }
    ckptVal.append(document.createTextNode(ckpt ? ckpt.name : (d.checkpoint || "不明")));
    const createdSec = d.created || item.created;
    facts.append(
      factCell("創作タイプ", "画像生成"),
      factCell("作成日時", createdSec ? new Date(createdSec * 1000).toLocaleString("ja-JP") : "不明"),
      factCell("画像サイズ", d.width && d.height ? `${d.width} x ${d.height}px` : "不明"),
      factCell("シード", d.seed != null ? String(d.seed) : "不明"),
      factCell("サンプラー", d.sampler || "不明"),
      factCell("ステップ", d.steps != null ? String(d.steps) : "不明"),
      factCell("CFGスケール", d.cfg != null ? String(d.cfg) : "不明"),
      factCell("Checkpoint", ckptVal)
    );
    const loraCell = el("div", "fact-cell wide");
    loraCell.append(el("span", "fact-label", "LoRA"));
    const loraVal = el("div", "fact-value");
    if ((d.loras || []).length) {
      d.loras.forEach((entry) => {
        const info = loraById(entry.id);
        const cardEl = el("span", "fact-lora");
        if (info && info.preview) {
          const im = document.createElement("img");
          im.src = info.preview;
          im.alt = "";
          cardEl.append(im);
        }
        cardEl.append(el("span", "", `${info ? info.name : entry.id} · Strength ${Number(entry.strength).toFixed(2)}`));
        loraVal.append(cardEl);
      });
    } else {
      loraVal.textContent = "なし";
    }
    loraCell.append(loraVal);
    facts.append(loraCell);
  }
  q("#viewer-close").addEventListener("click", closeViewer);
  q("#viewer-prev").addEventListener("click", () => viewerStep(-1));
  q("#viewer-next").addEventListener("click", () => viewerStep(1));
  q("#viewer-copy").addEventListener("click", () => {
    if (viewerState.detail) copyPromptText(viewerState.detail.prompt);
  });
  q("#viewer-prompt-copy").addEventListener("click", () => {
    if (viewerState.detail) copyPromptText(viewerState.detail.prompt);
  });
  q("#viewer-create").addEventListener("click", () => {
    const d = viewerState.detail;
    if (!d) return;
    closeViewer();
    applyWorkSettings(d, false);
  });
  document.addEventListener("keydown", (event) => {
    const viewer = q("#viewer");
    if (!viewer || viewer.hidden) return;
    if (event.key === "Escape") closeViewer();
    else if (event.key === "ArrowLeft") viewerStep(-1);
    else if (event.key === "ArrowRight") viewerStep(1);
  });
  q("#viewer-vary").addEventListener("click", () => {
    const d = viewerState.detail;
    if (!d) return;
    closeViewer();
    startVariationFromDetail("vary", d, 0);
  });
  q("#viewer-expand").addEventListener("click", () => {
    const d = viewerState.detail;
    if (!d) return;
    const pad = Number(q("#viewer-pad").value);
    closeViewer();
    startVariationFromDetail("expand", d, pad);
  });
  const viewerFinishToggle = q("#viewer-finish-toggle");
  viewerFinishToggle.addEventListener("click", () => {
    const formBox = q("#viewer-finish-form");
    formBox.hidden = !formBox.hidden;
    viewerFinishToggle.setAttribute("aria-expanded", String(!formBox.hidden));
  });
  const viewerClear = q("#viewer-clear");
  viewerClear.addEventListener("change", () => {
    q("#viewer-clear-box").hidden = !viewerClear.checked;
  });
  q("#viewer-clear-threshold").addEventListener("input", () => {
    q("#viewer-clear-value").textContent = q("#viewer-clear-threshold").value;
  });
  q("#viewer-finish").addEventListener("click", async () => {
    const d = viewerState.detail;
    if (!d) return;
    const scale = Number(q("#viewer-scale").value);
    const clear = viewerClear.checked;
    const note = q("#viewer-finish-note");
    if (!scale && !clear) {
      note.textContent = "拡大か、色を透明にするか、どちらかを選んでください。";
      return;
    }
    const btn = q("#viewer-finish");
    btn.disabled = true;
    btn.textContent = "仕上げています…";
    try {
      await apiPost("/api/images/finish", {
        filename: d.filename,
        subfolder: "",
        scale,
        model: q("#viewer-upscale-model").value,
        clear,
        color: q("#viewer-clear-color").value,
        threshold: Number(q("#viewer-clear-threshold").value),
      });
      note.textContent = "できました。元の絵はそのままで、新しい PNG を同じ場所に保存しました。";
      statusLine.classList.remove("error");
      statusLine.textContent = "仕上げた絵を保存しました。";
      if (typeof window.refreshHistoryFeed === "function") window.refreshHistoryFeed(false);
    } catch (error) {
      note.textContent = error.message;
    } finally {
      btn.disabled = false;
      btn.textContent = "仕上げる";
    }
  });

  function rerenderFeedBlur() {
    document.querySelectorAll("#gallery .feed-fig").forEach((fig) => {
      const entry = fig._workEntry;
      if (!entry) return;
      const clip = fig.querySelector(".thumb-clip");
      if (!clip) return;
      const should = isBlurred(entry);
      const has = clip.classList.contains("nsfw-hide");
      if (should && !has) {
        clip.classList.add("nsfw-hide");
        if (!clip.querySelector(".nsfw-label")) clip.append(el("span", "nsfw-label", "NSFW"));
        const tri = clip.querySelector(".nsfw-tri");
        if (tri) tri.remove();
      } else if (!should && has) {
        clip.classList.remove("nsfw-hide");
        const label = clip.querySelector(".nsfw-label");
        if (label) label.remove();
        if (entry.nsfw && !clip.querySelector(".nsfw-tri")) clip.append(el("span", "nsfw-tri"));
      }
    });
  }
  const feedMoreBtn = q("#feed-more");
  if (feedMoreBtn) {
    feedMoreBtn.addEventListener("click", () => loadHistoryFeed(false, true));
  }
  const inspTab = q("#feed-tab-insp");
  if (inspTab) {
    inspTab.addEventListener("click", () => {
      setView("top");
      setHomeTab("insp");
    });
  }

  /* フィード内検索: 読み込み済みの履歴カードを、プロンプト等の表示テキストで絞り込む。 */
  const feedSearchInput = q("#feed-search-input");
  function applyFeedSearch() {
    const galleryBox = q("#gallery");
    if (!galleryBox) return;
    const raw = feedSearchInput ? feedSearchInput.value.trim() : "";
    const query = raw.toLowerCase();
    let visible = 0;
    [...galleryBox.children].forEach((node) => {
      if (!node.classList.contains("task-card")) return;
      const hit = !query || (node.textContent || "").toLowerCase().includes(query);
      node.hidden = !hit;
      if (hit) visible += 1;
    });
    const nodes = [...galleryBox.children];
    nodes.forEach((node, index) => {
      if (!node.classList.contains("feed-date")) return;
      let has = false;
      for (let j = index + 1; j < nodes.length; j += 1) {
        if (nodes[j].classList.contains("feed-date")) break;
        if (nodes[j].classList.contains("task-card") && !nodes[j].hidden) { has = true; break; }
      }
      node.hidden = !has;
    });
    const note = q("#feed-note");
    if (note && query) note.textContent = `「${raw}」に一致する履歴 ${visible} 件（読み込み済みの範囲）`;
  }
  window.applyFeedSearch = applyFeedSearch;
  if (feedSearchInput) feedSearchInput.addEventListener("input", applyFeedSearch);

  /* 表示方法: 創作モード＝タスクカード（現行）／画像モード＝日付見出し＋画像だけのグリッド。 */
  let feedViewMode = (() => { try { return localStorage.getItem("atelier.feedViewMode") === "image" ? "image" : "create"; } catch (e) { return "create"; } })();
  function paintFeedViewMode() {
    const galleryBox = q("#gallery");
    if (galleryBox) galleryBox.classList.toggle("feed-img-mode", feedViewMode === "image");
    const createBtn = q("#feed-mode-create");
    const imageBtn = q("#feed-mode-image");
    if (createBtn) createBtn.setAttribute("aria-pressed", String(feedViewMode === "create"));
    if (imageBtn) imageBtn.setAttribute("aria-pressed", String(feedViewMode === "image"));
  }
  function setFeedViewMode(mode) {
    feedViewMode = mode === "image" ? "image" : "create";
    try { localStorage.setItem("atelier.feedViewMode", feedViewMode); } catch (e) { /* 保存できなくても切り替えは効く */ }
    paintFeedViewMode();
  }
  const feedModeCreateBtn = q("#feed-mode-create");
  if (feedModeCreateBtn) feedModeCreateBtn.addEventListener("click", () => setFeedViewMode("create"));
  const feedModeImageBtn = q("#feed-mode-image");
  if (feedModeImageBtn) feedModeImageBtn.addEventListener("click", () => setFeedViewMode("image"));
  paintFeedViewMode();

  /* ---- モデルカード ---- */
  function loadModelsData() {
    if (!modelsPromise) {
      modelsPromise = api("/api/creator/models").then((data) => {
        modelsData = data;
        CREATORS.forEach((creator) => {
          if (!creator.avatar && creator.avatarLora) {
            const info = (data.loras || []).find((item) => item.id === creator.avatarLora);
            if (info && info.preview) creator.avatar = info.preview;
          }
        });
        return api("/api/creator/civitai").then((civ) => {
          const grouped = { checkpoints: [], loras: [] };
          (civ.models || []).forEach((item) => { if (grouped[item.kind]) grouped[item.kind].push(item); });
          const localCivitaiIds = new Set([...(data.checkpoints || []), ...(data.loras || [])].map((item) => item.civitai_model_id).filter(Boolean));
          // ローカル（実ファイル）の一覧に無いカタログ項目は、定義により未DL。
          // カード側の「未DL」バッジが常に実態と合うよう、ここで downloaded を正す。
          const asUndownloaded = (item) => ({ ...item, downloaded: false });
          data.civitai = {
            checkpoints: grouped.checkpoints.filter((item) => !localCivitaiIds.has(item.civitai_model_id)).map(asUndownloaded),
            loras: grouped.loras.filter((item) => !localCivitaiIds.has(item.civitai_model_id)).map(asUndownloaded),
          };
          data.civitaiBuilding = Boolean(civ.building);
          return data;
        }).catch(() => { data.civitai = { checkpoints: [], loras: [] }; data.civitaiBuilding = false; return data; });
      });
    }
    return modelsPromise;
  }
  const BASE_SHORT = { sdxl: "XL", flux: "FLUX", flux2: "FLUX.2", sd3: "SD3", sd2: "SD2", sd15: "SD1.5" };
  /* モデルカードの色枠: 本家のように1枚ごとに色を変える。割り当ては id のハッシュで決定的にする。 */
  const MODEL_FRAME_PAIRS = [
    ["rgba(56, 189, 248, .95)", "rgba(37, 99, 235, .95)"],
    ["rgba(167, 139, 250, .95)", "rgba(99, 102, 241, .95)"],
    ["rgba(52, 211, 153, .92)", "rgba(14, 165, 233, .95)"],
    ["rgba(251, 191, 36, .92)", "rgba(249, 115, 22, .92)"],
    ["rgba(244, 114, 182, .92)", "rgba(167, 139, 250, .95)"],
    ["rgba(34, 211, 238, .95)", "rgba(52, 211, 153, .92)"],
  ];
  /* プレビュー画像が無いモデルの全面アート: id のハッシュで決定的に
     鮮やかなグラデーション＋模様＋大きなタイポグラフィを割り当て、本家のように全カードを全面ビジュアルにする。 */
  const MODEL_ART_GRADIENTS = [
    ["#0b3a5c", "#12295e", "#241a4d"],
    ["#5c2e0b", "#571f1f", "#471233"],
    ["#0b4636", "#0b3a5c", "#101f4d"],
    ["#33205c", "#571233", "#5c1626"],
    ["#0b4250", "#14532d", "#2c4410"],
    ["#5c2e0b", "#6b5410", "#571f1f"],
    ["#155e75", "#2c2a6e", "#4d165e"],
    ["#571f2e", "#5c2e0b", "#6b5410"],
  ];
  function modelArtFallback(item, kind) {
    const key = String(item.id || item.name || "?");
    const hash = [...key].reduce((sum, ch) => sum + ch.charCodeAt(0), 0);
    const [c1, c2, c3] = MODEL_ART_GRADIENTS[hash % MODEL_ART_GRADIENTS.length];
    const art = el("div", `model-art pat-${hash % 3}`);
    art.style.background = `linear-gradient(155deg, ${c1} 0%, ${c2} 54%, ${c3} 100%)`;
    const label = String(item.name || item.id || "?").replace(/[_-]+/g, " ").trim() || "?";
    const word = label.split(" ")[0];
    const wordEl = el("span", "model-art-word", word);
    /* 切断せず全文を出し、文字数でフォントサイズを段階調整する（CSS の w-* クラス）。
       収まりきらない長大な語は .model-art-word の overflow-wrap で箱の中に折り返す。 */
    const wlen = [...word].length;
    wordEl.classList.add(wlen <= 8 ? "w-xl" : wlen <= 11 ? "w-lg" : wlen <= 14 ? "w-md" : wlen <= 18 ? "w-sm" : "w-xs");
    art.append(wordEl);
    const sub = label !== word ? label : `${kind === "loras" ? "LoRA" : "Checkpoint"} · ${baseLabel(baseOf(item))}`;
    art.append(el("span", "model-art-sub", sub));
    return art;
  }
  function modelAuthor(item, kind) {
    if (kind === "loras") {
      const lower = String(item.id || "").toLowerCase();
      for (const creator of CREATORS) if (lower.startsWith(creator.key)) return creator;
    }
    return CREATORS[0];
  }
  /* Civitai 由来カードの動画プレビュー: 可視範囲に入ったものだけ再生し、
     NSFW ぼかし中は止める。src は初回再生時に初めて読み込む。 */
  const modelVideoObserver = ("IntersectionObserver" in window) ? new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      const video = entry.target;
      video._mvVisible = entry.isIntersecting;
      if (entry.isIntersecting) syncModelVideo(video);
      else video.pause();
    });
  }, { threshold: 0.3 }) : null;
  function syncModelVideo(video) {
    const thumb = video.closest(".model-thumb");
    if (thumb && thumb.classList.contains("nsfw-hide")) { video.pause(); return; }
    if (video._mvVisible === false) return;
    if (!video.getAttribute("src") && video.dataset.src) video.src = video.dataset.src;
    if (video.paused) video.play().catch(() => {});
  }
  function registerModelVideo(thumb, video) {
    if (modelVideoObserver) modelVideoObserver.observe(video);
    else {
      thumb.addEventListener("mouseenter", () => { video._mvVisible = true; syncModelVideo(video); });
      thumb.addEventListener("mouseleave", () => video.pause());
    }
  }

  function modelCard(item, kind) {
    const card = el("div", "model-card2");
    const framePair = MODEL_FRAME_PAIRS[[...(item.id || item.name || "?")].reduce((sum, ch) => sum + ch.charCodeAt(0), 0) % MODEL_FRAME_PAIRS.length];
    card.style.setProperty("--mc1", framePair[0]);
    card.style.setProperty("--mc2", framePair[1]);
    card._item = item;
    card._kind = kind;
    card.dataset.modelId = item.id || "";
    const thumb = el("div", "model-thumb");
    const cardPreview = safeSrc(item.preview);
    if (cardPreview) {
      const img = el("img");
      img.loading = "lazy";
      img.alt = "";
      img.src = cardPreview;
      thumb.append(img);
    } else {
      thumb.append(modelArtFallback(item, kind));
    }
    const cardVideo = safeSrc(item.preview_video);
    if (cardVideo) {
      const video = el("video", "model-video");
      video.muted = true;
      video.loop = true;
      video.playsInline = true;
      video.preload = "none";
      if (cardPreview) video.poster = cardPreview;
      video.dataset.src = cardVideo;
      thumb.append(video);
      thumb.append(el("span", "kind-badge is-video", "動画"));
      registerModelVideo(thumb, video);
    }
    const kindLabel = kind === "loras" ? "LoRA" : "Checkpoint";
    const baseShort = BASE_SHORT[baseOf(item)] || "";
    thumb.append(el("span", "kind-badge " + (kind === "loras" ? "is-lora" : "is-ckpt"), baseShort ? `${kindLabel} | ${baseShort}` : kindLabel));
    if (item.source === "civitai") thumb.append(el("span", "kind-badge is-civitai", "Civitai"));
    if (item.downloaded === false) thumb.append(el("span", "kind-badge is-nodl", "未DL"));
    if (item.nsfw) {
      thumb.dataset.nsfw = "1";
      const nsfwLabel = el("span", "nsfw-label", "NSFW");
      nsfwLabel.hidden = true;
      thumb.append(nsfwLabel);
    }
    const body = el("div", "model-body");
    const head = el("div", "model-head");
    head.append(el("strong", "model-name", item.name || item.id));
    const rate = item.rating ? Number(item.rating).toFixed(1) : (pseudo(item.id + "rate", 38, 12) / 10).toFixed(1);
    head.append(el("span", "model-rate", `★ ${rate}`));
    body.append(head);
    const desc = kind === "loras"
      ? ((item.triggers || []).slice(0, 3).join(", ") || "トリガーなし")
      : (item.source === "civitai" ? `${baseLabel(baseOf(item))} / ${item.version_name || "Checkpoint"}` : `${baseLabel(baseOf(item))} / 基礎モデル`);
    body.append(el("span", "model-desc", desc));
    let author = modelAuthor(item, kind);
    if (item.source === "civitai" && item.creator_name) author = { name: item.creator_name, avatar: item.creator_avatar || "" };
    const authorRow = el("span", "model-author");
    const authorAvatar = safeSrc(author.avatar);
    if (authorAvatar) {
      const av = el("img", "model-author-avatar");
      av.alt = "";
      av.src = authorAvatar;
      authorRow.append(av);
    }
    authorRow.append(el("span", "", author.name));
    body.append(authorRow);
    const metaText = item.source === "civitai"
      ? `DL ${fmt(item.downloads)}　♥ ${fmt(item.favorites)}`
      : `使用 ${fmt(item.uses)} 回　♥ ${fmt(pseudo(item.id + "fav", 10, 800))}` + (item.civitai_version_id ? "　Civitai掲載" : "");
    const meta = el("span", "model-meta", metaText);
    body.append(meta);
    if (item.url) {
      const link = el("a", "model-link", "詳細");
      link.href = item.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      body.append(link);
    }
    thumb.style.cursor = "pointer";
    thumb.addEventListener("click", () => {
      // ぼかし中は、作品と同じく1回目のクリックで一時表示だけ行う。
      if (modelBlurred(item)) {
        revealedModels.add(item.id);
        applyModelThumbBlur(thumb, item);
        return;
      }
      openModel(item, kind);
    });
    applyModelThumbBlur(thumb, item);
    card.append(thumb, body);
    return card;
  }

  let currentModel = null;
  function modelMainButton(item, kind, btn) {
    /* 主ボタン: DL済み（ローカル）→「創作」、未DL（Civitai由来）→「DLする」。DL完了後は「創作」に切り替わる設計。 */
    if (item.downloaded === false) {
      btn.textContent = "DLする";
      // DL は Civitai 詳細側の開始関数が担うので、詳細を開き直してそちらへ誘導する。
      btn.onclick = () => openCivitaiModel(item, kind);
      return;
    }
    btn.textContent = "創作";
    btn.onclick = () => createFromModel(item, kind);
  }
  function createFromModel(item, kind) {
    q("#model-detail").close();
    const targetId = item.local_id || item.id;
    if (kind === "checkpoints") {
      if (checkpointItems.some((entry) => entry.id === targetId)) {
        checkpointSelect.value = targetId;
        renderCheckpointCurrent();
      }
      setView("create");
      statusLine.classList.remove("error");
      statusLine.textContent = `${item.name} を基礎モデルに選びました。`;
    } else {
      setView("create");
      if (typeof window.chooseLoraForCreate === "function") window.chooseLoraForCreate(targetId, item.name);
    }
  }
  async function openModel(item, kind) {
    if (item.source === "civitai") { openCivitaiModel(item, kind); return; }
    currentModel = { item, kind };
    const dialog = q("#model-detail");
    q("#model-title").textContent = item.name || item.id;
    const badge = q("#model-kind-badge");
    const baseShort = BASE_SHORT[baseOf(item)] || "";
    badge.textContent = (kind === "loras" ? "LoRA" : "Checkpoint") + (baseShort ? ` | ${baseShort}` : "");
    badge.className = "kind-badge static " + (kind === "loras" ? "is-lora" : "is-ckpt");
    const sample = q("#model-sample-img");
    const localPreview = safeSrc(item.preview);
    if (localPreview) { sample.src = localPreview; sample.hidden = false; } else { sample.removeAttribute("src"); sample.hidden = true; }
    const versions = q("#model-versions");
    versions.replaceChildren();
    const pill = el("button", "chip", item.source === "civitai" ? "Civitai" : "ローカル");
    pill.type = "button";
    pill.setAttribute("aria-pressed", "true");
    versions.append(pill);
    const stats = q("#model-stats");
    stats.replaceChildren();
    [["使用数", fmt(item.uses)], ["お気に入り", fmt(pseudo(item.id + "fav", 10, 800))], ["DL数", item.downloaded === false ? "0" : "DL済み"]].forEach(([label, value]) => {
      const stat = el("div", "stat");
      stat.append(el("b", "", value), el("span", "", label));
      stats.append(stat);
    });
    q("#model-rate").textContent = `★ ${(pseudo(item.id + "rate", 38, 12) / 10).toFixed(1)}`;
    const author = modelAuthor(item, kind);
    const authorBox = q("#model-author");
    authorBox.replaceChildren();
    const localAvatar = safeSrc(author.avatar);
    if (localAvatar) {
      const av = el("img", "creator-card-avatar");
      av.alt = "";
      av.src = localAvatar;
      authorBox.append(av);
    }
    authorBox.append(el("strong", "", author.name), el("span", "hint", author.handle), el("span", "creator-card-bio", author.bio));
    q("#model-desc").textContent = kind === "loras"
      ? "このアトリエで使える LoRA です。トリガーワードをプロンプトに入れると、覚えた特徴が出ます。"
      : "このアトリエの基礎モデル（Checkpoint）です。生成の土台になります。";
    const triggers = q("#model-triggers");
    triggers.replaceChildren();
    (item.triggers || []).forEach((word) => triggers.append(el("span", "mini-chip", word)));
    if (!(item.triggers || []).length) triggers.append(el("span", "hint", "トリガーワードはありません。"));
    const facts = q("#model-facts");
    facts.replaceChildren(
      factRow("種類", kind === "loras" ? "LoRA" : "Checkpoint"),
      factRow("ベース", baseLabel(baseOf(item))),
      factRow("ファイル", item.id),
      factRow("入手元", item.source === "civitai" ? "Civitai" : "ローカル"),
      factRow("Civitai model id", item.civitai_model_id || ""),
      factRow("Civitai version id", item.civitai_version_id || "")
    );
    if (item.url) {
      const row = el("div", "fact-row");
      const dd = el("dd");
      const link = el("a", "model-link", item.url);
      link.href = item.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      dd.append(link);
      row.append(el("dt", "", "出典"), dd);
      facts.append(row);
    }
    modelMainButton(item, kind, q("#model-main-btn"));
    q("#model-note").textContent = "";
    if (!dialog.open) dialog.showModal();
    const worksBox = q("#model-works");
    worksBox.replaceChildren();
    q("#model-works-note").textContent = "読み込んでいます…";
    try {
      const param = kind === "loras" ? `lora=${encodeURIComponent(item.id)}` : `checkpoint=${encodeURIComponent(item.id)}`;
      const data = await api(`/api/creator/works?${param}&limit=12`);
      fillWorks(worksBox, data.works || []);
      q("#model-works-note").textContent = (data.works || []).length ? "" : "このモデルで作った作品は、まだ見つかりませんでした。";
    } catch (error) {
      q("#model-works-note").textContent = error.message;
    }
  }
  q("#model-close").addEventListener("click", () => q("#model-detail").close());
  q("#model-scrim").addEventListener("click", () => q("#model-detail").close());

  function creatorModels(key) {
    if (!modelsData) return [];
    const loras = modelsData.loras || [];
    if (key === "olivia") {
      return loras.filter((item) =>
        item.id.toLowerCase().startsWith("olivia") || STYLE_LORAS.includes(item.id));
    }
    return loras.filter((item) => item.id.toLowerCase().startsWith(key));
  }

  /* ---- トップ（ホーム: SeaArt ホーム再現 2026-12-03） ---- */
  let topLoaded = false;
  let homeTab = "tools";
  let followFilter = "all";

  function scrollHomeTo(target) {
    const sc = q("#home-scroll");
    if (!sc || !target) return;
    const scRect = sc.getBoundingClientRect();
    const r = target.getBoundingClientRect();
    sc.scrollTo({ top: Math.max(0, sc.scrollTop + (r.top - scRect.top) - 10), behavior: "smooth" });
  }
  function setHomeTab(key) {
    homeTab = key;
    document.querySelectorAll(".home-tab").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.htab === key)));
    ["follow", "tools", "models", "insp", "events"].forEach((name) => {
      const sec = q(`#home-sec-${name}`);
      if (sec) sec.hidden = name !== key;
    });
  }
  function goCreate(video) {
    setView("create");
    const btn = q(video ? "#mode-video" : "#mode-image");
    if (btn) btn.click();
  }

  /* 最近使用したモデル／LoRA（生成履歴からの実データ） */
  function recentUsedList(limit) {
    const seen = new Set();
    const out = [];
    const works = [...topWorksCache].sort((a, b) => (b.created || 0) - (a.created || 0));
    for (const work of works) {
      const push = (kind, id) => {
        if (!id || seen.has(kind + ":" + id)) return;
        seen.add(kind + ":" + id);
        out.push({ kind, id, thumb: work.filename });
      };
      push("checkpoints", work.checkpoint);
      (work.loras || []).forEach((id) => push("loras", id));
      if (out.length >= (limit || 15)) break;
    }
    return out.slice(0, limit || 15);
  }
  function recentName(entry) {
    if (entry.kind === "checkpoints") {
      const info = checkpointItems.find((item) => item.id === entry.id);
      return info && info.name ? info.name : String(entry.id || "").replace(/\.safetensors$/i, "");
    }
    const info = typeof loraById === "function" ? loraById(entry.id) : null;
    return info && info.name ? info.name : String(entry.id || "").replace(/\.safetensors$/i, "");
  }
  function applyRecent(entry) {
    if (entry.kind === "checkpoints") {
      if (checkpointItems.some((item) => item.id === entry.id)) {
        checkpointSelect.value = entry.id;
        renderCheckpointCurrent();
      }
      setView("create");
      statusLine.classList.remove("error");
      statusLine.textContent = `${recentName(entry)} を基礎モデルに選びました。`;
    } else {
      setView("create");
      if (typeof window.chooseLoraForCreate === "function") window.chooseLoraForCreate(entry.id, recentName(entry));
    }
  }
  function renderHeroRecent() {
    const row = q("#home-recent-row");
    if (row) {
      row.replaceChildren();
      const list = recentUsedList(15);
      const note = q("#home-recent-note");
      if (note) note.textContent = list.length ? "" : "まだ生成履歴がありません。";
      list.forEach((entry) => {
        const btn = el("button", "recent-item");
        btn.type = "button";
        btn.title = recentName(entry);
        const img = el("img");
        img.loading = "lazy";
        img.alt = "";
        img.src = `/api/creator/thumb?filename=${encodeURIComponent(entry.thumb)}&w=160`;
        btn.append(img, el("span", "recent-name", recentName(entry)), el("span", "recent-kind", entry.kind === "checkpoints" ? "モデル" : "LoRA"));
        btn.addEventListener("click", () => applyRecent(entry));
        row.append(btn);
      });
    }
    /* ヒーロー3枚（画像生成／動画生成／ComfyUI）は、同じ絵が並ばないよう
       プロンプトの異なる作品から選ぶ。動画生成は横長の作品を優先する。 */
    const heroSorted = [...topWorksCache].sort((a, b) => (b.created || 0) - (a.created || 0));
    const heroUsed = new Set();
    const pickHero = (pred) => {
      const hit = heroSorted.find((w) => !heroUsed.has(w.filename) && pred(w));
      if (hit) heroUsed.add(hit.filename);
      return hit || null;
    };
    const heroFirst = heroSorted[0] || null;
    if (heroFirst) heroUsed.add(heroFirst.filename);
    const heroVideo = pickHero((w) => (w.width || 0) > (w.height || 0) && w.prompt !== (heroFirst && heroFirst.prompt))
      || pickHero((w) => w.prompt !== (heroFirst && heroFirst.prompt));
    const heroComfy = pickHero((w) => w.prompt !== (heroFirst && heroFirst.prompt) && w.prompt !== (heroVideo && heroVideo.prompt) && w.checkpoint !== (heroFirst && heroFirst.checkpoint))
      || pickHero((w) => w.prompt !== (heroFirst && heroFirst.prompt) && w.prompt !== (heroVideo && heroVideo.prompt))
      || pickHero(() => true);
    const heroPicks = [heroFirst, heroVideo, heroComfy];
    document.querySelectorAll(".hero-thumb").forEach((img, i) => {
      if (heroPicks[i]) {
        img.src = `/api/creator/thumb?filename=${encodeURIComponent(heroPicks[i].filename)}&w=240`;
        img.hidden = false;
      }
    });
    renderSearchRecent();
  }

  /* 多機能カルーセル: プロモ型とモデル／APP型の混成（本家どおり） */
  const HOME_PROMOS = [
    { title: "Civitai ライブ", sub: "本家の新着・人気モデルを実データで表示", act: "live", tone: "t1" },
    { title: "2人モード", sub: "2人のキャラクターを1枚に描く", act: "create", tone: "t2" },
    { title: "LoRA学習", sub: "画風やキャラクターを覚えさせる", act: "lora", tone: "t3" },
    { title: "装飾フレーム", sub: "作品にアニメーション枠を付ける", act: "frames", tone: "t4" },
    { title: "BEN3 切り抜き", sub: "白背景からキャラクターを抜き出す", act: "comfy", tone: "t5" },
    { title: "顔リファイン＋色グレーディング", sub: "生成後の仕上げ工程", act: "create", tone: "t6" },
  ];
  function promoCard(promo) {
    const card = el("button", "promo-card " + promo.tone);
    card.type = "button";
    card.append(el("strong", "promo-title", promo.title), el("span", "promo-sub", promo.sub));
    card.addEventListener("click", () => {
      if (promo.act === "live") { setHomeTab("models"); scrollHomeTo(q("#top-live-grid")); }
      else if (promo.act === "create") goCreate(false);
      else if (promo.act === "lora") setView("lora");
      else if (promo.act === "frames") setView("creator");
      else if (promo.act === "comfy") window.open("http://localhost:8188", "_blank", "noopener");
    });
    return card;
  }
  function paintCarousel() {
    const box = q("#home-carousel");
    if (!box) return;
    box.replaceChildren();
    const locals = [];
    if (modelsData) {
      (modelsData.checkpoints || []).slice(0, 4).forEach((item) => locals.push(modelCard(item, "checkpoints")));
      (modelsData.loras || []).slice(0, 6).forEach((item) => locals.push(modelCard(item, "loras")));
    }
    const live = liveData && liveData.models ? liveData.models.slice(0, 6).map((item) => modelCard(item, item.kind)) : [];
    const seq = [];
    HOME_PROMOS.forEach((promo, i) => {
      seq.push(promoCard(promo));
      const pool = i % 2 === 0 ? locals : live;
      const sub = i % 2 === 0 ? live : locals;
      for (let k = 0; k < 2; k++) {
        const next = pool.length ? pool.shift() : (sub.length ? sub.shift() : null);
        if (next) seq.push(next);
      }
    });
    locals.forEach((c) => seq.push(c));
    live.forEach((c) => seq.push(c));
    seq.slice(0, 24).forEach((c) => box.append(c));
  }

  function renderAppTiles(container) {
    if (!container) return;
    container.replaceChildren();
    APPS.forEach((app) => {
      const tile = el(app.href ? "a" : "button", "app-tile");
      if (app.href) {
        tile.href = app.href;
        tile.target = "_blank";
        tile.rel = "noopener noreferrer";
      } else {
        tile.type = "button";
        tile.addEventListener("click", () => setView(app.view));
      }
      tile.append(el("span", "app-mark", app.mark), el("strong", "", app.name), el("span", "app-desc", app.desc));
      container.append(tile);
    });
  }
  function renderCreatorCards(box) {
    if (!box) return;
    box.replaceChildren();
    for (const creator of CREATORS) {
      const card = el("div", "creator-card");
      const img = el("img", "creator-card-avatar");
      img.alt = "";
      if (creator.avatar) img.src = creator.avatar;
      const count = el("span", "hint", "作品 …");
      api(`/api/creator/works?creator=${creator.key}&limit=1`).then((data) => {
        count.textContent = `作品 ${fmt(data.total)} 点`;
      }).catch(() => { count.textContent = ""; });
      const open = el("button", "", "ページを開く");
      open.type = "button";
      open.addEventListener("click", () => { currentCreator = creator.key; setView("creator"); });
      card.append(img, el("strong", "", creator.name), el("span", "hint", creator.handle), el("span", "creator-card-bio", creator.bio), count, open);
      box.append(card);
    }
  }
  function paintFollowFilter() {
    const show = (id, on) => { const n = q(id); if (n) n.hidden = !on; };
    const f = followFilter;
    show("#follow-block-characters", f === "all" || f === "characters");
    show("#follow-block-models", f === "all" || f === "models");
    show("#follow-block-posts", f === "all" || f === "posts");
    show("#follow-block-tools", f === "all" || f === "tools");
  }
  function paintFollow() {
    renderCreatorCards(q("#top-creators"));
    const mbox = q("#follow-models");
    if (mbox) {
      mbox.replaceChildren();
      const seen = new Set();
      CREATORS.forEach((creator) => {
        creatorModels(creator.key).forEach((item) => {
          if (seen.has(item.id)) return;
          seen.add(item.id);
          mbox.append(modelCard(item, "loras"));
        });
      });
    }
    const wbox = q("#follow-works");
    if (wbox) {
      const mine = topWorksCache.filter((w) => workCreatorOf(w));
      fillWorks(wbox, mine.slice(0, 24));
      const note = q("#follow-works-note");
      if (note) note.textContent = mine.length ? "" : "3人の LoRA で作った作品は、まだ見つかりませんでした。";
    }
    renderAppTiles(q("#follow-apps"));
    paintFollowFilter();
  }

  async function loadTop() {
    if (topLoaded) return;
    topLoaded = true;
    try {
      const data = await api("/api/creator/works?limit=60");
      topWorksCache = data.works || [];
      paintTopWorks();
      q("#top-works-note").textContent = data.building && !(data.works || []).length
        ? "作品を読み込んでいます。少し待ってから開き直してください。"
        : "";
    } catch (error) {
      q("#top-works-note").textContent = error.message;
    }
    api("/api/creator/works?creator=olivia&limit=1").then((data) => {
      const n = q("#ham-works");
      if (n) n.textContent = `${fmt(data.total)} 点`;
    }).catch(() => {});
    renderHeroRecent();
    renderAppTiles(q("#top-apps"));
    try {
      const data = await loadModelsData();
      if (data.civitaiBuilding) modelsPromise = null;
      const row = q("#top-models");
      row.replaceChildren();
      [...(data.checkpoints || []).slice(0, 6).map((item) => modelCard(item, "checkpoints")),
       ...((data.civitai || {}).checkpoints || []).slice(0, 4).map((item) => modelCard(item, "checkpoints")),
       ...(data.loras || []).slice(0, 10).map((item) => modelCard(item, "loras")),
       ...((data.civitai || {}).loras || []).slice(0, 8).map((item) => modelCard(item, "loras"))].forEach((card) => row.append(card));
      const more = el("button", "app-tile models-more", "すべて見る");
      more.type = "button";
      more.addEventListener("click", () => setView("models"));
      row.append(more);
      q("#top-models-note").textContent = data.civitaiBuilding
        ? "Civitai のモデル情報を取得しています。少し待ってから開き直してください。"
        : "";
      const ck = q("#ham-ckpt");
      if (ck) ck.textContent = `${(data.checkpoints || []).length} 件`;
      const lo = q("#ham-lora");
      if (lo) lo.textContent = `${(data.loras || []).length} 件`;
    } catch (error) {
      q("#top-models").textContent = error.message;
    }
    paintFollow();
    paintCarousel();
    loadLiveFeed();
  }

  /* ---- ホーム: ヘッダー検索 ---- */
  const SEARCH_HISTORY_KEY = "atelier.searchHistory";
  function searchHistory() {
    try { return JSON.parse(localStorage.getItem(SEARCH_HISTORY_KEY) || "[]"); } catch (e) { return []; }
  }
  function saveSearchHistory(list) {
    try { localStorage.setItem(SEARCH_HISTORY_KEY, JSON.stringify(list.slice(0, 12))); } catch (e) { /* 保存できなくても検索は動かす */ }
  }
  function renderSearchRecent() {
    const box = q("#hs-recent");
    if (!box) return;
    box.replaceChildren();
    const list = recentUsedList(8);
    const note = q("#hs-recent-note");
    if (note) note.textContent = list.length ? "" : "まだ生成履歴がありません。";
    list.forEach((entry) => {
      const row = el("button", "hs-row");
      row.type = "button";
      const img = el("img");
      img.alt = "";
      img.loading = "lazy";
      img.src = `/api/creator/thumb?filename=${encodeURIComponent(entry.thumb)}&w=96`;
      row.append(img, el("span", "hs-row-name", recentName(entry)), el("span", "hs-row-kind", entry.kind === "checkpoints" ? "モデル" : "LoRA"));
      row.addEventListener("click", () => { closeSearchDrop(); applyRecent(entry); });
      box.append(row);
    });
  }
  function renderSearchPopular() {
    const sec = q("#hs-popular-sec");
    const box = q("#hs-popular");
    if (!sec || !box) return;
    const items = liveData && liveData.models ? liveData.models.slice(0, 10) : [];
    sec.hidden = !items.length;
    box.replaceChildren();
    items.forEach((item) => {
      const chip = el("button", "hs-chip-main solo", item.name || item.id);
      chip.type = "button";
      chip.addEventListener("click", () => runHomeSearch(item.name || item.id, "models"));
      box.append(chip);
    });
  }
  function renderSearchLocals() {
    const sec = q("#hs-results-sec");
    const box = q("#hs-results");
    if (!sec || !box) return;
    const input = q("#home-search-q");
    const term = input ? input.value.trim().toLowerCase() : "";
    if (!term || !modelsData) { sec.hidden = true; box.replaceChildren(); return; }
    const hits = [];
    (modelsData.checkpoints || []).forEach((item) => { if (String(item.name || item.id).toLowerCase().includes(term)) hits.push([item, "checkpoints"]); });
    (modelsData.loras || []).forEach((item) => { if (String(item.name || item.id).toLowerCase().includes(term)) hits.push([item, "loras"]); });
    sec.hidden = !hits.length;
    box.replaceChildren();
    hits.slice(0, 8).forEach(([item, kind]) => {
      const row = el("button", "hs-row");
      row.type = "button";
      const prev = safeSrc(item.preview);
      if (prev) {
        const img = el("img");
        img.alt = "";
        img.src = prev;
        row.append(img);
      }
      row.append(el("span", "hs-row-name", item.name || item.id), el("span", "hs-row-kind", kind === "loras" ? "LoRA" : "モデル"));
      row.addEventListener("click", () => { closeSearchDrop(); openModel(item, kind); });
      box.append(row);
    });
  }
  function renderSearchDrop() {
    const hist = searchHistory();
    const hsec = q("#hs-history-sec");
    if (hsec) {
      hsec.hidden = !hist.length;
      const box = q("#hs-history");
      box.replaceChildren();
      hist.forEach((term) => {
        const chip = el("span", "hs-chip");
        const main = el("button", "hs-chip-main", term);
        main.type = "button";
        main.addEventListener("click", () => runHomeSearch(term));
        const del = el("button", "hs-chip-x", "×");
        del.type = "button";
        del.setAttribute("aria-label", `「${term}」を履歴から消す`);
        del.addEventListener("click", () => { saveSearchHistory(searchHistory().filter((t) => t !== term)); renderSearchDrop(); });
        chip.append(main, del);
        box.append(chip);
      });
    }
    renderSearchRecent();
    renderSearchPopular();
    renderSearchLocals();
  }
  function openSearchDrop() {
    const d = q("#home-search-drop");
    if (d) { renderSearchDrop(); d.hidden = false; }
  }
  function closeSearchDrop() {
    const d = q("#home-search-drop");
    if (d) d.hidden = true;
  }
  function runHomeSearch(term, scopeOverride) {
    const query = String(term || "").trim();
    if (!query) return;
    const scope = scopeOverride || (q("#home-search-scope") ? q("#home-search-scope").value : "all");
    const list = searchHistory().filter((t) => t !== query);
    list.unshift(query);
    saveSearchHistory(list);
    closeSearchDrop();
    if (scope === "works") {
      inspQuery = query;
      setView("top");
      setHomeTab("insp");
      paintTopWorks();
      scrollHomeTo(q("#top-works"));
      return;
    }
    inspQuery = "";
    setView("models");
    const form = q("#model-search");
    const input = q("#model-search-q");
    if (form && input) {
      input.value = query;
      form.requestSubmit();
    }
  }

  /* ---- モデルビュー ---- */
  let modelsFilter = "all";
  async function loadModels() {
    const data = await loadModelsData();
    // Civitai 側の取得が裏で進んでいる間は、次に開いたとき取り直せるようキャッシュを手放す。
    if (data.civitaiBuilding) modelsPromise = null;
    const grid = q("#models-grid");
    grid.replaceChildren();
    const show = (items, kind) => items.forEach((item) => grid.append(modelCard(item, kind)));
    // 種類ごとに、DL済み（ローカル）と未DL（Civitai）を同じグリッドへ続けて混ぜる。
    if (modelsFilter === "all" || modelsFilter === "checkpoints") { show(data.checkpoints || [], "checkpoints"); show((data.civitai || {}).checkpoints || [], "checkpoints"); }
    if (modelsFilter === "all" || modelsFilter === "loras") { show(data.loras || [], "loras"); show((data.civitai || {}).loras || [], "loras"); }
    q("#models-note").textContent = !data.ready
      ? "ComfyUI の準備ができていないため、一覧が空のことがあります。"
      : (data.civitaiBuilding && !((data.civitai || {}).loras || []).length && !((data.civitai || {}).checkpoints || []).length
        ? "Civitai のモデル情報を取得しています。少し待ってから開き直してください。" : "");
    loadLiveFeed();
  }
  document.querySelectorAll("#models-filter .chip").forEach((button) => {
    button.addEventListener("click", () => {
      modelsFilter = button.dataset.filter;
      document.querySelectorAll("#models-filter .chip").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      loadModels().catch((error) => { q("#models-note").textContent = error.message; });
    });
  });

  /* ---- Civitai ライブフィード（本家の新着・人気を実データで引く） ---- */
  let liveSort = "newest";
  let livePromise = null;
  let liveData = null;
  function paintLiveFeed() {
    if (!liveData) return;
    const items = liveData.models || [];
    const topGrid = q("#top-live-grid");
    if (topGrid) {
      topGrid.replaceChildren();
      items.slice(0, 24).forEach((item) => topGrid.append(modelCard(item, item.kind)));
    }
    const modelsGrid = q("#models-live-grid");
    if (modelsGrid) {
      modelsGrid.replaceChildren();
      items.forEach((item) => modelsGrid.append(modelCard(item, item.kind)));
    }
    const noteText = liveData.error
      ? (items.length
        ? `Civitai へ接続できなかったため、前回取得分を表示しています（${liveData.error}）`
        : `Civitai へ接続できませんでした（${liveData.error}）`)
      : (items.length
        ? `Civitai の実データ ${items.length} 件（サーバ側30分キャッシュ）。未DLはカードから詳細を開き、「DLする」で取り込めます。`
        : "Civitai からモデルを取得できませんでした。");
    ["#top-live-note", "#models-live-note"].forEach((sel) => {
      const note = q(sel);
      if (note) note.textContent = noteText;
    });
    paintCarousel();
    renderSearchPopular();
  }
  function loadLiveFeed() {
    if (!livePromise) {
      const sortAtCall = liveSort;
      livePromise = api(`/api/creator/civitai-feed?sort=${encodeURIComponent(sortAtCall)}&limit=100`)
        .then((data) => {
          if (sortAtCall === liveSort) {
            liveData = data;
            paintLiveFeed();
          }
          return data;
        })
        .catch((error) => {
          livePromise = null;
          ["#top-live-note", "#models-live-note"].forEach((sel) => {
            const note = q(sel);
            if (note) note.textContent = `Civitai ライブを取得できませんでした（${error.message}）`;
          });
        });
    }
    return livePromise;
  }
  document.querySelectorAll(".live-sort-chip").forEach((button) => {
    button.addEventListener("click", () => {
      const next = button.dataset.sort || "newest";
      if (liveSort === next) return;
      liveSort = next;
      document.querySelectorAll(".live-sort-chip").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.sort === liveSort)));
      livePromise = null;
      ["#top-live-note", "#models-live-note"].forEach((sel) => {
        const note = q(sel);
        if (note) note.textContent = "Civitai の最新モデルを読み込んでいます…";
      });
      loadLiveFeed();
    });
  });

  /* ---- クリエイタービュー ---- */
  function renderCreatorSwitch() {
    const box = q("#creator-switch");
    box.replaceChildren();
    CREATORS.forEach((creator) => {
      const chip = el("button", "chip", creator.name);
      chip.type = "button";
      chip.setAttribute("aria-pressed", String(creator.key === currentCreator));
      chip.addEventListener("click", () => {
        currentCreator = creator.key;
        creatorOffset = 0;
        loadCreator().catch(() => {});
      });
      box.append(chip);
    });
  }
  function renderCreatorHead(creator, coverSrc) {
    const head = q("#creator-head");
    head.replaceChildren();
    const cover = el("div", "creator-cover");
    if (coverSrc) {
      const img = el("img");
      img.alt = "";
      img.src = coverSrc;
      cover.append(img);
    }
    const main = el("div", "creator-main");
    const avatar = el("img", "creator-avatar");
    avatar.alt = "";
    if (creator.avatar) avatar.src = creator.avatar;
    const texts = el("div", "creator-texts");
    const nameRow = el("div", "creator-name-row");
    nameRow.append(el("h2", "creator-name", creator.name),
      el("span", "mini-chip accent", creator.lv), el("span", "mini-chip", creator.badge),
      el("span", "hint", creator.handle));
    texts.append(nameRow, el("p", "creator-bio", creator.bio));
    const balance = el("div", "balance-bar");
    balance.append(el("span", "", "スタミナ ∞"), el("span", "", "クレジット ∞"));
    texts.append(balance);
    const stats = el("div", "stats-row");
    [["フォロー", pseudo(creator.key + "fol", 120, 400)],
     ["フォロワー", pseudo(creator.key + "fw", 800, 9000)],
     ["お気に入り", pseudo(creator.key + "fv", 300, 4000)],
     ["閲覧数", pseudo(creator.key + "vw", 5000, 90000)],
     ["購読数", pseudo(creator.key + "sb", 40, 600)]].forEach(([label, value]) => {
      const stat = el("div", "stat");
      stat.append(el("b", "", fmt(value)), el("span", "", label));
      stats.append(stat);
    });
    main.append(avatar, texts);
    head.append(cover, main, stats);
  }
  async function loadCreator() {
    renderCreatorSwitch();
    const creator = CREATORS.find((entry) => entry.key === currentCreator) || CREATORS[0];
    await loadModelsData().catch(() => {});
    renderCreatorHead(creator, creator.avatar);
    const mine = creatorModels(creator.key);
    q("#creator-models-count").textContent = String(mine.length);
    const modelsBox = q("#creator-models");
    modelsBox.replaceChildren();
    mine.forEach((item) => modelsBox.append(modelCard(item, "loras")));
    paintCreatorTab();
    creatorOffset = 0;
    await loadCreatorWorks(false);
  }
  function paintCreatorTab() {
    document.querySelectorAll("#creator-tabs .chip").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.ctab === creatorTab));
    });
    q("#creator-works").hidden = creatorTab !== "works";
    q("#creator-more").hidden = creatorTab !== "works" || creatorOffset >= creatorTotal;
    q("#creator-works-note").hidden = creatorTab !== "works";
    q("#creator-models").hidden = creatorTab !== "models";
  }
  document.querySelectorAll("#creator-tabs .chip").forEach((button) => {
    button.addEventListener("click", () => {
      creatorTab = button.dataset.ctab;
      paintCreatorTab();
    });
  });
  async function loadCreatorWorks(append) {
    const box = q("#creator-works");
    try {
      const data = await api(`/api/creator/works?creator=${currentCreator}&offset=${creatorOffset}&limit=${PAGE}`);
      creatorTotal = data.total;
      const works = data.works || [];
      creatorWorksCache = append ? creatorWorksCache.concat(works) : works;
      fillWorks(box, works, append);
      creatorOffset += works.length;
      q("#creator-works-count").textContent = String(creatorTotal);
      q("#creator-works-note").textContent = data.building && !works.length
        ? "作品を読み込んでいます。少し待ってから開き直してください。"
        : (creatorTotal ? "" : "このクリエイターの LoRA で作った作品は、まだ見つかりませんでした。");
      if (!append && works.length) {
        const creator = CREATORS.find((entry) => entry.key === currentCreator) || CREATORS[0];
        renderCreatorHead(creator, `/api/creator/thumb?filename=${encodeURIComponent(works[0].filename)}&w=960`);
      }
    } catch (error) {
      q("#creator-works-note").textContent = error.message;
    }
    paintCreatorTab();
  }
  q("#creator-more").addEventListener("click", () => loadCreatorWorks(true).catch(() => {}));

  const searchForm = q("#model-search");
  if (searchForm) {
    searchForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const query = q("#model-search-q").value.trim();
      if (!query) return;
      const grid = q("#models-grid");
      grid.replaceChildren();
      q("#models-note").textContent = "Civitai を検索しています…";
      try {
        const data = await api(`/api/creator/civitai-search?q=${encodeURIComponent(query)}`);
        (data.models || []).forEach((item) => grid.append(modelCard(item, item.kind)));
        q("#models-note").textContent = (data.models || []).length ? `Civitai の検索結果: ${(data.models || []).length} 件` : "見つかりませんでした。";
      } catch (error) {
        q("#models-note").textContent = error.message;
      }
    });
  }
  document.querySelectorAll(".feed-tab").forEach((button) => {
    button.addEventListener("click", () => {
      topFeedMode = button.dataset.feed || "recommend";
      document.querySelectorAll(".feed-tab").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      paintTopWorks();
    });
  });
  /* ホームのフィードタブ（本家の文法）: 既定はクイックツール。 */
  document.querySelectorAll(".home-tab").forEach((button) => {
    button.addEventListener("click", () => setHomeTab(button.dataset.htab || "tools"));
  });
  document.querySelectorAll("[data-ffilter]").forEach((button) => {
    button.addEventListener("click", () => {
      followFilter = button.dataset.ffilter || "all";
      document.querySelectorAll("[data-ffilter]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      paintFollowFilter();
    });
  });
  document.querySelectorAll("[data-icat]").forEach((button) => {
    button.addEventListener("click", () => {
      inspCat = button.dataset.icat || "all";
      document.querySelectorAll("[data-icat]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      paintTopWorks();
    });
  });
  const carouselNext = q("#home-carousel-next");
  if (carouselNext) carouselNext.addEventListener("click", () => {
    const box = q("#home-carousel");
    if (box) box.scrollBy({ left: Math.floor(box.clientWidth * 0.8), behavior: "smooth" });
  });

  /* ホーム: ヘッダー（バーガー／検索／作成／アバター） */
  const burger = q("#home-burger");
  if (burger) burger.addEventListener("click", () => {
    const nav = q("#home-nav");
    if (nav) nav.classList.toggle("is-collapsed");
    ["#home-lab-pop", "#home-more-pop"].forEach((sel) => { const n = q(sel); if (n) n.hidden = true; });
  });
  const homeSearchForm = q("#home-search-form");
  if (homeSearchForm) {
    homeSearchForm.addEventListener("submit", (event) => {
      event.preventDefault();
      runHomeSearch(q("#home-search-q").value);
    });
    const input = q("#home-search-q");
    input.addEventListener("focus", openSearchDrop);
    input.addEventListener("input", renderSearchLocals);
    input.addEventListener("keydown", (event) => { if (event.key === "Escape") closeSearchDrop(); });
  }
  const hsClear = q("#hs-clear");
  if (hsClear) hsClear.addEventListener("click", () => { saveSearchHistory([]); renderSearchDrop(); });
  const createMain = q("#home-create-main");
  if (createMain) createMain.addEventListener("click", () => goCreate(false));
  const createArrow = q("#home-create-arrow");
  if (createArrow) createArrow.addEventListener("click", () => {
    const menu = q("#home-create-menu");
    const open = menu.hidden;
    menu.hidden = !open;
    createArrow.setAttribute("aria-expanded", String(open));
  });
  document.querySelectorAll("#home-create-menu [data-cact]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const act = btn.dataset.cact;
      q("#home-create-menu").hidden = true;
      createArrow.setAttribute("aria-expanded", "false");
      if (act === "image") goCreate(false);
      else if (act === "video") goCreate(true);
      else if (act === "models") setView("models");
      else if (act === "character") setView("creator");
    });
  });
  const avatarBtn = q("#home-avatar-btn");
  if (avatarBtn) avatarBtn.addEventListener("click", () => {
    const menu = q("#home-avatar-menu");
    const open = menu.hidden;
    menu.hidden = !open;
    avatarBtn.setAttribute("aria-expanded", String(open));
  });
  const hamOpen = q("#ham-open-creator");
  if (hamOpen) hamOpen.addEventListener("click", () => {
    q("#home-avatar-menu").hidden = true;
    avatarBtn.setAttribute("aria-expanded", "false");
    currentCreator = "olivia";
    setView("creator");
  });
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".home-search")) closeSearchDrop();
    if (!event.target.closest(".home-create")) {
      const m = q("#home-create-menu");
      if (m) m.hidden = true;
      if (createArrow) createArrow.setAttribute("aria-expanded", "false");
    }
    if (!event.target.closest(".home-avatar-wrap")) {
      const m = q("#home-avatar-menu");
      if (m) m.hidden = true;
      if (avatarBtn) avatarBtn.setAttribute("aria-expanded", "false");
    }
    if (!event.target.closest(".hn-pop-wrap")) {
      ["#home-lab-pop", "#home-more-pop"].forEach((sel) => { const n = q(sel); if (n) n.hidden = true; });
    }
  });

  /* ホーム: 左ナビ */
  document.querySelectorAll(".hn-item[data-hnav]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const act = btn.dataset.hnav;
      if (act === "lab" || act === "more") {
        const pop = q(act === "lab" ? "#home-lab-pop" : "#home-more-pop");
        const open = pop.hidden;
        ["#home-lab-pop", "#home-more-pop"].forEach((sel) => { const n = q(sel); if (n) n.hidden = true; });
        if (open) {
          const rect = btn.getBoundingClientRect();
          pop.style.left = `${Math.floor(rect.right + 10)}px`;
          pop.style.top = `${Math.floor(Math.max(8, Math.min(rect.top, window.innerHeight - 280)))}px`;
          pop.hidden = false;
        }
        btn.setAttribute("aria-expanded", String(open));
        return;
      }
      document.querySelectorAll(".hn-item").forEach((b) => b.classList.toggle("is-active", b === btn));
      if (act === "home") { const sc = q("#home-scroll"); if (sc) sc.scrollTo({ top: 0, behavior: "smooth" }); }
      else if (act === "image") goCreate(false);
      else if (act === "video") goCreate(true);
      else if (act === "lora") setView("lora");
      else if (act === "insp") { setHomeTab("insp"); scrollHomeTo(q(".home-feed-tabs")); }
      else if (act === "models") setView("models");
      else if (act === "characters" || act === "hub" || act === "mypage") setView("creator");
    });
  });
  document.querySelectorAll(".hero-card[data-hero]").forEach((card) => {
    card.addEventListener("click", () => goCreate(card.dataset.hero === "video"));
  });
  const homeScrollEl = q("#home-scroll");
  const homeTopBtn = q("#home-top-btn");
  if (homeScrollEl && homeTopBtn) {
    homeScrollEl.addEventListener("scroll", () => { homeTopBtn.hidden = homeScrollEl.scrollTop < 600; }, { passive: true });
    homeTopBtn.addEventListener("click", () => homeScrollEl.scrollTo({ top: 0, behavior: "smooth" }));
  }
  const tpbImage = q("#tpb-image");
  if (tpbImage) tpbImage.addEventListener("click", () => goCreate(false));
  const tpbVideo = q("#tpb-video");
  if (tpbVideo) tpbVideo.addEventListener("click", () => goCreate(true));
  q("#top-prompt-bar").addEventListener("submit", (event) => {
    event.preventDefault();
    const text = q("#top-prompt-input").value.trim();
    setView("create");
    const prompt = q("#prompt");
    if (text) {
      prompt.value = text;
      prompt.dispatchEvent(new Event("input", { bubbles: true }));
    }
    prompt.focus();
  });
  ["#nsfw-blur-top", "#nsfw-blur-creator", "#nsfw-blur-live-top", "#nsfw-blur-live-models"].forEach((sel) => {
    const box = q(sel);
    if (box) box.addEventListener("change", () => setBlurNsfw(box.checked));
  });
  const nsfwEyeBtn = q("#nsfw-eye-create");
  if (nsfwEyeBtn) {
    nsfwEyeBtn.addEventListener("click", () => {
      setBlurNsfw(!blurNsfw);
      showToast(blurNsfw ? "NSFWをぼかします" : "NSFWを表示します");
    });
  }
  syncNsfwToggles();
  loadFrames();

  const initial = location.hash.replace("#", "");
  setView(VIEWS.includes(initial) ? initial : "top");
  loadModelsData().catch((error) => { q("#models-note").textContent = error.message; });
})();
