const state = {
  tasks: [],
  counts: { running: 0, queued: 0, completed: 0, failed: 0 },
  filter: "all",
  apiConnected: false,
  currentTaskId: null,
  webuiUrl: "http://127.0.0.1:7860",
  lastSyncAt: null,
  toastTimer: null,
  currentTaskData: null,
  hardware: null,
  sourceLoadedFor: null,
  readerLoadedFor: null,
  imageTaskId: null,
  imageTaskData: null,
  imageOverlayLoadedFor: null,
  imageNaturalWidth: 0,
  imageNaturalHeight: 0,
  imageFitScale: 1,
  imageZoom: 1,
  imageTextBoxesVisible: false,
  imageSidebarVisible: false,
  imageFullText: "",
};

const statusMeta = {
  queued: { label: "等待中", glyph: "◷" },
  running: { label: "正在解析", glyph: "●" },
  completed: { label: "已完成", glyph: "✓" },
  partial: { label: "部分完成", glyph: "◐" },
  failed: { label: "失败", glyph: "!" },
  canceled: { label: "已取消", glyph: "×" },
  unknown: { label: "状态未知", glyph: "?" },
};

const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    try {
      const body = await response.json();
      detail = body.detail || detail;
    } catch {
      // Keep the HTTP status when the body is not JSON.
    }
    throw new Error(detail);
  }
  return response.json();
}

function parseDate(value) {
  if (!value) return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

function formatDate(value) {
  const date = parseDate(value);
  if (!date) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

function formatFullDate(value) {
  const date = parseDate(value);
  if (!date) return "—";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  }).format(date);
}

function elapsedText(task) {
  const start = parseDate(task.started_at) || parseDate(task.created_at);
  const end = parseDate(task.finished_at) || new Date();
  if (!start) return "—";
  const seconds = Math.max(0, Math.round((end - start) / 1000));
  if (seconds < 60) return `${seconds} 秒`;
  const minutes = Math.floor(seconds / 60);
  const rest = seconds % 60;
  if (minutes < 60) return `${minutes} 分 ${rest} 秒`;
  const hours = Math.floor(minutes / 60);
  return `${hours} 小时 ${minutes % 60} 分`;
}

function fileSize(bytes) {
  if (!Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function progressFor(task) {
  if (task.status === "completed" || task.status === "partial") return 100;
  const current = Number(task.current_percent);
  return Number.isFinite(current) ? Math.round(current) : 0;
}

function taskActivity(task) {
  if (task.status === "queued") {
    return task.queue_position ? `队列第 ${task.queue_position} 位` : "等待前序任务完成";
  }
  if (task.status === "running") {
    return task.current_activity || "模型解析中";
  }
  return statusMeta[task.status]?.label || task.status;
}

function matchesFilter(task) {
  if (state.filter === "all") return true;
  if (state.filter === "active") return ["queued", "running"].includes(task.status);
  if (state.filter === "completed") return ["completed", "partial"].includes(task.status);
  if (state.filter === "failed") return ["failed", "canceled"].includes(task.status);
  return task.status === state.filter;
}

function renderStats() {
  $("#statRunning").textContent = state.counts.running || 0;
  $("#statQueued").textContent = state.counts.queued || 0;
  $("#statCompleted").textContent = state.counts.completed || 0;
  $("#statFailed").textContent = state.counts.failed || 0;
}

function renderConnection() {
  const connection = $("#connection");
  const text = $("#connectionText");
  connection.classList.toggle("is-online", state.apiConnected);
  connection.classList.toggle("is-offline", !state.apiConnected);
  text.textContent = state.apiConnected ? "本地服务已连接" : "本地服务未连接";
  $("#syncMeta").textContent = state.apiConnected
    ? `自动同步中 · 上次更新 ${formatDate(state.lastSyncAt)}`
    : "任务记录已保留，等待本地 OCR 服务启动";
  $("#footerSync").textContent = state.lastSyncAt
    ? `上次同步 ${formatFullDate(state.lastSyncAt)}`
    : "";
}

function renderTaskCard(task) {
  const meta = statusMeta[task.status] || statusMeta.unknown;
  const progress = progressFor(task);
  const title = task.file_name || "未命名文档";
  const pageRange = task.page_range || "全部页";
  const outputHint = task.output_dir ? "结果已保存" : "等待结果";
  return `
    <article class="task-card" data-task-id="${escapeHtml(task.job_id)}" tabindex="0">
      <div class="task-main">
        <span class="task-glyph ${escapeHtml(task.status)}">${escapeHtml(meta.glyph)}</span>
        <div style="min-width:0">
          <div class="task-name" title="${escapeHtml(title)}">${escapeHtml(title)}</div>
          <div class="task-sub">
            <span>${escapeHtml(task.tier || "standard")}</span>
            <span>·</span>
            <span>${escapeHtml(pageRange)}</span>
            <span>·</span>
            <span>${escapeHtml(outputHint)}</span>
          </div>
        </div>
      </div>
      <div class="task-progress">
        <div class="task-progress-copy">
          <span>${escapeHtml(taskActivity(task))}</span>
          <span>${progress}%</span>
        </div>
        <div class="progress-track"><span style="width:${progress}%"></span></div>
      </div>
      <span class="status-badge ${escapeHtml(task.status)}">${escapeHtml(meta.label)}</span>
      <div class="task-time">
        <div>${formatDate(task.created_at)}</div>
        <div>${elapsedText(task)}</div>
      </div>
      <div class="task-actions">
        ${["queued", "running"].includes(task.status)
          ? `<button class="mini-action" data-action="cancel" data-id="${escapeHtml(task.job_id)}">取消</button>`
          : ""}
        <button class="mini-action danger" data-action="delete" data-id="${escapeHtml(task.job_id)}">删除</button>
        ${task.original_workspace_url
          ? `<button class="mini-action" data-action="original" data-id="${escapeHtml(task.job_id)}">详情</button>
             <button class="mini-action" data-action="open" data-id="${escapeHtml(task.job_id)}">信息</button>`
          : `<button class="mini-action" data-action="open" data-id="${escapeHtml(task.job_id)}">详情</button>`}
      </div>
    </article>
  `;
}

function renderTasks() {
  renderStats();
  renderConnection();
  const list = $("#taskList");
  const tasks = state.tasks.filter(matchesFilter);
  if (!tasks.length) {
    const text = state.filter === "all"
      ? "还没有任务记录。从“新建 OCR”上传文档后，任务会自动出现在这里。"
      : "当前筛选条件下没有任务。";
    list.innerHTML = `
      <div class="empty-card">
        <span class="empty-icon">◎</span>
        <strong>${state.filter === "all" ? "队列现在很安静" : "没有匹配的任务"}</strong>
        <p>${escapeHtml(text)}</p>
        ${state.filter === "all" ? `<a class="button button-secondary" href="${escapeHtml(state.webuiUrl)}">开始新建任务</a>` : ""}
      </div>
    `;
    return;
  }
  list.innerHTML = tasks.map(renderTaskCard).join("");
}

async function loadTasks() {
  try {
    const data = await fetchJson("/api/tasks");
    state.tasks = data.tasks || [];
    state.counts = data.counts || state.counts;
    state.apiConnected = Boolean(data.api_connected);
    state.lastSyncAt = data.last_sync_at;
    renderTasks();
    if (state.currentTaskId) {
      await refreshTaskDetail(state.currentTaskId);
    }
    if (state.imageTaskId && !$("#imageView").hidden) {
      await refreshImageTask();
    }
  } catch (error) {
    state.apiConnected = false;
    renderConnection();
    showToast(`读取任务失败：${error.message}`, true);
  }
}

async function loadHealth() {
  try {
    const health = await fetchJson("/api/health");
    state.webuiUrl = health.webui_url || state.webuiUrl;
    $("#newTaskLink").href = state.webuiUrl;
    state.hardware = health.hardware || null;
    renderHardwareBadge();
  } catch {
    // The task list shows the concrete connection state.
  }
}

function renderHardwareBadge() {
  const badge = $("#hardwareBadge");
  if (!badge) return;
  const hardware = state.hardware;
  if (!hardware || hardware.state === "unavailable" || hardware.state === "error") {
    badge.textContent = "硬件状态未知";
    badge.className = "hardware-badge is-warning";
    badge.title = hardware?.message || "尚未读取到硬件状态";
    return;
  }
  const gpuName = Array.isArray(hardware.gpus) && hardware.gpus.length ? hardware.gpus[0] : hardware.vendor;
  const providers = hardware.runtime?.onnxruntime_providers || [];
  let label = hardware.display_name || hardware.profile || "硬件配置";
  let accelerated = true;
  if (hardware.profile === "amd-windows") {
    const directml = providers.includes("DmlExecutionProvider");
    const vulkan = Boolean(hardware.vulkan?.matching_devices?.length && hardware.vulkan?.ok);
    label = directml ? "AMD · DirectML + Vulkan" : "AMD · CPU 回退";
    accelerated = directml && vulkan;
  } else if (hardware.profile === "nvidia-cuda") {
    label = "NVIDIA · CUDA + LMDeploy";
    accelerated = hardware.runtime?.torch_cuda_available !== false;
  }
  badge.textContent = label;
  badge.className = `hardware-badge ${accelerated ? "is-ready" : "is-warning"}`;
  badge.title = `${gpuName || "GPU"} · ${hardware.small_backend || ""} / ${hardware.vlm_engine || ""}`;
}

function setView(isDetail, { resetScroll = false } = {}) {
  const changed = $("#detailView").hidden !== isDetail;
  $("#listView").hidden = isDetail;
  $("#detailView").hidden = !isDetail;
  $("#imageView").hidden = true;
  if (changed && resetScroll) {
    window.scrollTo({ top: 0, behavior: "auto" });
  }
}

function statusBadge(status) {
  const meta = statusMeta[status] || statusMeta.unknown;
  return `<span class="status-badge ${escapeHtml(status)}">${escapeHtml(meta.label)}</span>`;
}

function renderSourceViewer(task) {
  if (state.sourceLoadedFor === task.job_id) return;
  state.sourceLoadedFor = task.job_id;
  const viewer = $("#sourceViewer");
  if (!task.source_available || !task.source_url) {
    viewer.innerHTML = `
      <div class="reader-empty">
        <div>
          <strong>源文件尚未恢复</strong><br>
          本地服务整理完成后会自动保存原始文档。
        </div>
      </div>`;
    return;
  }
  const kind = task.source_kind || "";
  if (kind === "pdf") {
    const pdfViewerUrl = `/static/pdf-viewer/viewer.html?file=${encodeURIComponent(task.source_url)}`;
    viewer.innerHTML = `<iframe title="源文件预览" src="${escapeHtml(pdfViewerUrl)}"></iframe>`;
    return;
  }
  if (["jpg", "jpeg", "png", "webp", "bmp", "tif", "tiff"].includes(kind)) {
    viewer.innerHTML = `<img alt="源文件预览" src="${escapeHtml(task.source_url)}">`;
    return;
  }
  viewer.innerHTML = `
    <div class="reader-empty">
      <div>
        此格式无法直接预览。<br>
        <a class="button button-secondary" href="${escapeHtml(task.source_download_url || task.source_url)}">下载原始文件</a>
      </div>
    </div>`;
}

async function loadMarkdownReader(task) {
  if (state.readerLoadedFor === task.job_id) return;
  if (!task.markdown_available || !task.reader_url) {
    $("#markdownReader").innerHTML = `
      <div class="reader-empty">
        <div>
          <strong>${["queued", "running"].includes(task.status) ? "识别结果尚未生成" : "Markdown 文件不可用"}</strong><br>
          ${["queued", "running"].includes(task.status) ? "任务完成后会自动加载，无需保持浏览器打开。" : "请检查结果目录中的 markdown.md。"}
        </div>
      </div>`;
    state.readerLoadedFor = null;
    return;
  }
  state.readerLoadedFor = task.job_id;
  const reader = $("#markdownReader");
  reader.innerHTML = `<div class="reader-empty"><span><span class="spinner" style="display:inline-block"></span><br>正在整理 Markdown…</span></div>`;
  try {
    const response = await fetch(task.reader_url);
    if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
    reader.innerHTML = await response.text();
    $("#markdownMeta").textContent = "已从本地结果恢复";
  } catch (error) {
    state.readerLoadedFor = null;
    reader.innerHTML = `<div class="reader-empty"><div><strong>识别结果加载失败</strong><br>${escapeHtml(error.message)}</div></div>`;
  }
}

function renderWorkspace(task) {
  const sourceButton = $("#downloadSourceButton");
  sourceButton.hidden = !task.source_available;
  sourceButton.href = task.source_download_url || task.source_url || "#";
  $("#sourceMeta").textContent = task.source_name || "等待本地保存";

  const markdownButton = $("#downloadMarkdownButton");
  markdownButton.hidden = !task.markdown_available;
  markdownButton.href = task.markdown_download_url || "#";

  const pdfButton = $("#exportPdfButton");
  pdfButton.hidden = !task.markdown_available;
  pdfButton.disabled = false;
  pdfButton.textContent = "导出 OCR 重绘 PDF";
  pdfButton.onclick = () => {
    if (!task.export_pdf_url) return;
    pdfButton.disabled = true;
    pdfButton.textContent = "正在生成…";
    const anchor = document.createElement("a");
    anchor.href = task.export_pdf_url;
    anchor.download = "";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    showToast("正在生成 PDF，文件较大时可能需要一些时间。");
    window.setTimeout(() => {
      pdfButton.disabled = false;
      pdfButton.textContent = "导出 OCR 重绘 PDF";
    }, 2500);
  };

  renderSourceViewer(task);
  loadMarkdownReader(task);
}

function renderDetail(task) {
  state.currentTaskData = task;
  const progress = progressFor(task);
  const detailStatus = $("#detailStatus");
  detailStatus.className = `status-badge ${task.status}`;
  detailStatus.textContent = statusMeta[task.status]?.label || task.status;
  $("#detailTitle").textContent = task.file_name || "任务详情";
  $("#detailSubtitle").textContent = `${task.tier || "standard"} · ${task.page_range || "全部页"} · ${task.job_id}`;
  $("#detailPercent").textContent = `${progress}%`;
  $("#detailProgressBar").style.width = `${progress}%`;
  $("#detailActivity").textContent = [task.current_window, task.current_activity]
    .filter(Boolean)
    .join(" · ") || taskActivity(task);
  $("#detailElapsed").textContent = `已用时 ${elapsedText(task)}`;

  const error = $("#detailError");
  error.hidden = !task.error;
  error.textContent = task.error || "";

  $("#detailMeta").innerHTML = [
    ["任务状态", statusMeta[task.status]?.label || task.status],
    ["解析档位", task.tier || "—"],
    ["页码范围", task.page_range || "全部页"],
    ["原始文件", task.source_name || "—"],
    ["队列位次", task.queue_position ? `第 ${task.queue_position} 位` : "—"],
    ["创建时间", formatFullDate(task.created_at)],
    ["开始时间", formatFullDate(task.started_at)],
    ["完成时间", formatFullDate(task.finished_at)],
    ["模型活动", task.current_activity || "—"],
    ["任务编号", task.job_id],
    ["结果目录", task.output_dir || "尚未保存"],
  ].map(([label, value]) => `
    <div>
      <dt>${escapeHtml(label)}</dt>
      <dd>${escapeHtml(value)}</dd>
    </div>
  `).join("");

  const isActive = ["queued", "running"].includes(task.status);
  const imageSuffixes = ["bmp", "gif", "jpeg", "jpg", "png", "tif", "tiff", "webp"];
  const isImage = imageSuffixes.includes(task.source_kind)
    || imageSuffixes.some((suffix) => String(task.file_name || "").toLowerCase().endsWith(`.${suffix}`));
  $("#detailActions").innerHTML = `
    ${task.original_workspace_url ? `<a class="button button-primary" href="${escapeHtml(task.original_workspace_url)}">打开原任务页面</a>` : ""}
    ${isImage ? `<button class="button button-secondary" id="detailImageViewer">图片文字层</button>` : ""}
    ${isActive ? `<button class="button button-secondary" id="detailCancel">取消任务</button>` : ""}
    <button class="button button-danger" id="detailDelete">删除任务</button>
  `;
  $("#detailImageViewer")?.addEventListener("click", () => loadImageTask(task.job_id));
  $("#detailCancel")?.addEventListener("click", () => requestCancel(task));
  $("#detailDelete").addEventListener("click", () => requestDelete(task));

  const folderButton = $("#openFolderButton");
  folderButton.hidden = !task.output_dir;
  folderButton.onclick = async () => {
    try {
      await fetchJson(`/api/tasks/${encodeURIComponent(task.job_id)}/open-folder`, { method: "POST" });
    } catch (error) {
      showToast(`无法打开文件夹：${error.message}`, true);
    }
  };

  renderWorkspace(task);

  const outputList = $("#outputList");
  if (!task.outputs?.length) {
    outputList.innerHTML = `
      <div class="empty-card" style="min-height:130px">
        <strong>${isActive ? "任务完成后会自动保存结果" : "没有可下载的结果文件"}</strong>
        <p>${isActive ? "无需保持浏览器页面打开。" : "结果可能已被删除，或任务在输出前结束。"}</p>
      </div>
    `;
    return;
  }
  const primaryFiles = task.outputs.filter((file) => file.primary);
  const supportingFiles = task.outputs.filter((file) => !file.primary);
  const outputRow = (file) => `
    <div class="output-row">
      <div class="output-file">
        <div class="output-name">${escapeHtml(file.name)}</div>
        <div class="output-path">${escapeHtml(file.path)} · ${fileSize(file.bytes)}</div>
      </div>
      <a class="download-link" href="${escapeHtml(file.download_url)}">下载</a>
    </div>
  `;
  outputList.innerHTML = [
    ...primaryFiles.map(outputRow),
    supportingFiles.length
      ? `<details class="image-group">
          <summary>页面图片与过程文件 <span>${supportingFiles.length}</span></summary>
          <div class="image-list">${supportingFiles.map(outputRow).join("")}</div>
        </details>`
      : "",
  ].join("");
}

async function loadTaskDetail(jobId, updateRoute = true) {
  try {
    const task = await fetchJson(`/api/tasks/${encodeURIComponent(jobId)}`);
    state.currentTaskId = jobId;
    state.currentTaskData = null;
    state.sourceLoadedFor = null;
    state.readerLoadedFor = null;
    if (updateRoute) {
      history.pushState({ jobId }, "", `#/task/${encodeURIComponent(jobId)}`);
    }
    setView(true, { resetScroll: true });
    renderDetail(task);
  } catch (error) {
    showToast(`无法打开任务：${error.message}`, true);
    goToList();
  }
}

async function refreshTaskDetail(jobId) {
  if (!jobId || state.currentTaskId !== jobId) return;
  try {
    const task = await fetchJson(`/api/tasks/${encodeURIComponent(jobId)}`);
    renderDetail(task);
  } catch (error) {
    showToast(`刷新任务详情失败：${error.message}`, true);
  }
}

function goToList() {
  state.currentTaskId = null;
  state.currentTaskData = null;
  state.sourceLoadedFor = null;
  state.readerLoadedFor = null;
  state.imageTaskId = null;
  state.imageTaskData = null;
  state.imageOverlayLoadedFor = null;
  history.pushState({}, "", "#/");
  setView(false, { resetScroll: true });
  loadTasks();
}

function showImageView({ resetScroll = false } = {}) {
  $("#listView").hidden = true;
  $("#detailView").hidden = true;
  const changed = $("#imageView").hidden;
  $("#imageView").hidden = false;
  if (changed && resetScroll) window.scrollTo({ top: 0, behavior: "auto" });
}

function updateImageGeometry() {
  const stage = $("#imageStage");
  const scroll = $("#imageScroll");
  if (!state.imageNaturalWidth || !state.imageNaturalHeight || $("#imageView").hidden) return;
  const availableWidth = Math.max(120, scroll.clientWidth - 48);
  const availableHeight = Math.max(120, scroll.clientHeight - 48);
  state.imageFitScale = Math.min(
    availableWidth / state.imageNaturalWidth,
    availableHeight / state.imageNaturalHeight,
  );
  const scale = state.imageFitScale * state.imageZoom;
  stage.style.width = `${Math.max(1, Math.round(state.imageNaturalWidth * scale))}px`;
  stage.style.height = `${Math.max(1, Math.round(state.imageNaturalHeight * scale))}px`;
  $("#imageZoomLabel").textContent = `${Math.round(state.imageZoom * 100)}%`;
  updateTextBoxFontSizes();
}

function updateTextBoxFontSizes() {
  const stageHeight = $("#imageStage").clientHeight;
  const stageWidth = $("#imageStage").clientWidth;
  if (!stageHeight || !stageWidth) return;
  for (const box of $("#imageTextOverlay").querySelectorAll(".image-text-box")) {
    const width = Number(box.dataset.width) * stageWidth;
    const height = Number(box.dataset.height) * stageHeight;
    const textLength = Math.max(1, box.textContent.length);
    const estimatedChars = Math.max(1, Math.floor(width / Math.max(7, height * 0.28)));
    const estimatedLines = Math.max(1, Math.ceil(textLength / estimatedChars));
    box.style.fontSize = `${Math.max(7, Math.min(30, height / estimatedLines * 0.9))}px`;
  }
}

function renderImageOverlay(data) {
  state.imageFullText = data.full_text || "";
  $("#ocrSidebarText").textContent = state.imageFullText;
  $("#imageMeta").textContent = `${data.image_width} × ${data.image_height} · ${data.boxes.length} 个文字区域`;
  const overlay = $("#imageTextOverlay");
  overlay.innerHTML = "";
  for (const item of data.boxes || []) {
    const [x0, y0, x1, y1] = item.bbox;
    const box = document.createElement("div");
    box.className = "image-text-box";
    box.textContent = item.text;
    box.title = item.text;
    box.dataset.width = String(Math.max(0, x1 - x0));
    box.dataset.height = String(Math.max(0, y1 - y0));
    box.style.left = `${x0 * 100}%`;
    box.style.top = `${y0 * 100}%`;
    box.style.width = `${Math.max(0, x1 - x0) * 100}%`;
    box.style.height = `${Math.max(0, y1 - y0) * 100}%`;
    overlay.appendChild(box);
  }
  updateTextBoxFontSizes();
}

async function loadImageOverlay(task) {
  if (!task.output_dir || state.imageOverlayLoadedFor === task.job_id) return;
  try {
    const data = await fetchJson(`/api/tasks/${encodeURIComponent(task.job_id)}/image-overlay`);
    state.imageOverlayLoadedFor = task.job_id;
    renderImageOverlay(data);
    $("#imageStatus").textContent = "OCR 完成，可直接在图片上拖动选择文字。";
  } catch (error) {
    if (!error.message.includes("409")) {
      $("#imageStatus").textContent = `文字层加载失败：${error.message}`;
    }
  }
}

function renderImageTask(task) {
  state.imageTaskData = task;
  $("#imageTitle").textContent = task.source_name || task.file_name || "图片文字识别";
  const labels = {
    queued: "OCR 任务已提交，正在排队…",
    running: task.current_activity || "正在识别图片文字…",
    completed: "识别完成",
    partial: "识别部分完成",
    failed: "识别失败",
    canceled: "识别已取消",
  };
  $("#imageStatus").textContent = labels[task.status] || task.status;

  const image = $("#imageCanvas");
  if (task.source_url && image.dataset.taskId !== task.job_id) {
    image.dataset.taskId = task.job_id;
    image.src = task.source_url;
    $("#imageLoading").hidden = false;
    $("#imageLoading").textContent = "正在读取图片…";
  }

  if (["completed", "partial"].includes(task.status)) {
    loadImageOverlay(task);
  }
  if (task.error) {
    $("#imageStatus").textContent = `识别失败：${task.error}`;
  }
}

async function loadImageTask(jobId, updateRoute = true) {
  try {
    const task = await fetchJson(`/api/tasks/${encodeURIComponent(jobId)}`);
    state.imageTaskId = jobId;
    state.imageOverlayLoadedFor = null;
    state.imageFullText = "";
    state.imageZoom = 1;
    state.imageTextBoxesVisible = false;
    state.imageSidebarVisible = false;
    $("#imageTextOverlay").innerHTML = "";
    $("#imageTextOverlay").classList.remove("show-boxes");
    $("#toggleTextBoxes").textContent = "显示文本框";
    $("#toggleTextSidebar").textContent = "查看识别文字";
    $("#imageLayout").classList.add("sidebar-collapsed");
    $("#ocrSidebarText").textContent = "";
    if (updateRoute) {
      history.pushState({ imageTaskId: jobId }, "", `#/image/${encodeURIComponent(jobId)}`);
    }
    showImageView({ resetScroll: true });
    renderImageTask(task);
  } catch (error) {
    showToast(`无法打开图片 OCR：${error.message}`, true);
    goToList();
  }
}

async function refreshImageTask() {
  if (!state.imageTaskId || $("#imageView").hidden) return;
  try {
    const task = await fetchJson(`/api/tasks/${encodeURIComponent(state.imageTaskId)}`);
    renderImageTask(task);
  } catch (error) {
    $("#imageStatus").textContent = `读取 OCR 状态失败：${error.message}`;
  }
}

async function submitImageForOcr(file) {
  if (!file) return;
  const button = $("#imageOcrButton");
  button.disabled = true;
  button.textContent = "提交中…";
  const form = new FormData();
  form.append("file", file);
  form.append("tier", "standard");
  try {
    const response = await fetch("/api/image-ocr", { method: "POST", body: form });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `${response.status} ${response.statusText}`);
    await loadImageTask(data.job_id, true);
  } catch (error) {
    showToast(`图片 OCR 提交失败：${error.message}`, true);
  } finally {
    button.disabled = false;
    button.textContent = "图片 OCR";
    $("#imageFileInput").value = "";
  }
}

function showToast(message, isError = false) {
  const toast = $("#toast");
  window.clearTimeout(state.toastTimer);
  toast.textContent = message;
  toast.classList.toggle("is-error", isError);
  toast.classList.add("is-visible");
  state.toastTimer = window.setTimeout(() => toast.classList.remove("is-visible"), 3600);
}

function askConfirmation({ title, message, confirmLabel, deleteOption = false }) {
  const dialog = $("#actionDialog");
  $("#dialogTitle").textContent = title;
  $("#dialogMessage").textContent = message;
  $("#dialogConfirm").textContent = confirmLabel;
  const option = $("#deleteFilesOption");
  const checkbox = $("#deleteFilesCheckbox");
  option.hidden = !deleteOption;
  checkbox.checked = false;
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      resolve({
        confirmed: dialog.returnValue === "confirm",
        deleteFiles: !option.hidden && checkbox.checked,
      });
    }, { once: true });
  });
}

async function requestCancel(task) {
  const answer = await askConfirmation({
    title: "取消这个任务？",
    message: "正在解析的任务会停止，排队任务会直接退出队列。已有结果文件不会受到影响。",
    confirmLabel: "确认取消",
  });
  if (!answer.confirmed) return;
  try {
    await fetchJson(`/api/tasks/${encodeURIComponent(task.job_id)}/cancel`, { method: "POST" });
    showToast("任务已取消");
    await loadTasks();
  } catch (error) {
    showToast(`取消失败：${error.message}`, true);
  }
}

async function requestDelete(task) {
  const active = ["queued", "running"].includes(task.status);
  const answer = await askConfirmation({
    title: active ? "取消并删除任务？" : "从任务中心删除？",
    message: active
      ? "该任务尚未结束，将从队列中取消，并从任务中心移除。"
      : "任务记录将从任务中心移除。默认保留已经保存的 Markdown 和图片。",
    confirmLabel: "确认删除",
    deleteOption: Boolean(task.output_dir),
  });
  if (!answer.confirmed) return;
  try {
    const query = answer.deleteFiles ? "?delete_output=true" : "?delete_output=false";
    await fetchJson(`/api/tasks/${encodeURIComponent(task.job_id)}${query}`, { method: "DELETE" });
    showToast(answer.deleteFiles ? "任务和本地结果已删除" : "任务记录已删除");
    if (state.currentTaskId === task.job_id) {
      goToList();
    } else {
      await loadTasks();
    }
  } catch (error) {
    showToast(`删除失败：${error.message}`, true);
  }
}

function applyFilter(filter) {
  state.filter = filter;
  document.querySelectorAll(".filter").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.filter === filter);
  });
  renderTasks();
}

document.addEventListener("click", (event) => {
  const filter = event.target.closest("[data-filter]");
  if (filter) {
    const value = filter.dataset.filter;
    applyFilter(value === "active" ? "active" : value);
    return;
  }

  const action = event.target.closest("[data-action]");
  if (action) {
    event.stopPropagation();
    const task = state.tasks.find((item) => item.job_id === action.dataset.id);
    if (!task) return;
    if (action.dataset.action === "original") {
      window.location.href = task.original_workspace_url;
      return;
    }
    if (action.dataset.action === "open") loadTaskDetail(task.job_id);
    if (action.dataset.action === "cancel") requestCancel(task);
    if (action.dataset.action === "delete") requestDelete(task);
    return;
  }

  const card = event.target.closest(".task-card");
  if (card?.dataset.taskId) {
    const task = state.tasks.find((item) => item.job_id === card.dataset.taskId);
    if (task?.original_workspace_url) window.location.href = task.original_workspace_url;
    else if (task) loadTaskDetail(task.job_id);
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const card = document.activeElement?.closest?.(".task-card");
  if (card?.dataset.taskId) {
    event.preventDefault();
    const task = state.tasks.find((item) => item.job_id === card.dataset.taskId);
    if (task?.original_workspace_url) window.location.href = task.original_workspace_url;
    else if (task) loadTaskDetail(task.job_id);
  }
});

$("#refreshButton").addEventListener("click", () => loadTasks());
$("#backButton").addEventListener("click", goToList);
$("#imageBackButton").addEventListener("click", goToList);
$("#imageOcrButton").addEventListener("click", () => $("#imageFileInput").click());
$("#imageFileInput").addEventListener("change", (event) => {
  submitImageForOcr(event.target.files?.[0]);
});
$("#imageCanvas").addEventListener("load", () => {
  const image = $("#imageCanvas");
  state.imageNaturalWidth = image.naturalWidth;
  state.imageNaturalHeight = image.naturalHeight;
  $("#imageStage").classList.add("is-ready");
  $("#imageLoading").hidden = true;
  updateImageGeometry();
});
$("#imageZoomOut").addEventListener("click", () => {
  state.imageZoom = Math.max(0.25, state.imageZoom - 0.25);
  updateImageGeometry();
});
$("#imageZoomIn").addEventListener("click", () => {
  state.imageZoom = Math.min(4, state.imageZoom + 0.25);
  updateImageGeometry();
});
$("#imageFit").addEventListener("click", () => {
  state.imageZoom = 1;
  updateImageGeometry();
});
$("#toggleTextBoxes").addEventListener("click", () => {
  state.imageTextBoxesVisible = !state.imageTextBoxesVisible;
  $("#imageTextOverlay").classList.toggle("show-boxes", state.imageTextBoxesVisible);
  $("#toggleTextBoxes").textContent = state.imageTextBoxesVisible ? "隐藏文本框" : "显示文本框";
});
$("#toggleTextSidebar").addEventListener("click", () => {
  state.imageSidebarVisible = !state.imageSidebarVisible;
  $("#imageLayout").classList.toggle("sidebar-collapsed", !state.imageSidebarVisible);
  $("#toggleTextSidebar").textContent = state.imageSidebarVisible ? "收起识别文字" : "查看识别文字";
  requestAnimationFrame(updateImageGeometry);
});
$("#copyAllText").addEventListener("click", async () => {
  if (!state.imageFullText) return;
  try {
    await navigator.clipboard.writeText(state.imageFullText);
    showToast("识别文字已复制");
  } catch (error) {
    showToast(`复制失败：${error.message}`, true);
  }
});
window.addEventListener("resize", updateImageGeometry);
window.addEventListener("popstate", () => {
  const imageMatch = location.hash.match(/^#\/image\/(.+)$/);
  if (imageMatch) {
    loadImageTask(decodeURIComponent(imageMatch[1]), false);
    return;
  }
  const match = location.hash.match(/^#\/task\/(.+)$/);
  if (match) loadTaskDetail(decodeURIComponent(match[1]), false);
  else goToList();
});

async function boot() {
  await loadHealth();
  await loadTasks();
  const imageMatch = location.hash.match(/^#\/image\/(.+)$/);
  const detailMatch = location.hash.match(/^#\/task\/(.+)$/);
  if (imageMatch) await loadImageTask(decodeURIComponent(imageMatch[1]), false);
  else if (detailMatch) await loadTaskDetail(decodeURIComponent(detailMatch[1]), false);
  window.setInterval(loadTasks, 2000);
}

boot();
