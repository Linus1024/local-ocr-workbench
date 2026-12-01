const params = new URLSearchParams(window.location.search);
const status = document.getElementById("status");
const container = document.getElementById("viewer-container");
const pageInput = document.getElementById("page");
const controls = Object.fromEntries(
  ["previous", "next", "zoom-out", "zoom-in", "fit"].map((id) => [id, document.getElementById(id)]),
);

let disposed = false;
let loadingTask;
let viewer;
let links;
let resizeObserver;
let resizeFrame;
let fitWidth = true;
let ready = false;

const dispose = () => {
  if (disposed) return;
  disposed = true;
  cancelAnimationFrame(resizeFrame);
  resizeObserver?.disconnect();
  try {
    viewer?.setDocument(null);
    links?.setDocument(null);
  } finally {
    loadingTask?.destroy().catch(() => {});
  }
};

window.__mineruPdfDisposePreview = dispose;
window.addEventListener("pagehide", dispose, { once: true });

const updateControls = () => {
  if (disposed || !viewer || !ready) return;
  pageInput.disabled = false;
  pageInput.value = String(viewer.currentPageNumber);
  pageInput.max = String(viewer.pagesCount);
  document.getElementById("pages").textContent = String(viewer.pagesCount);
  document.getElementById("scale").textContent = `${Math.round(viewer.currentScale * 100)}%`;
  controls.previous.disabled = viewer.currentPageNumber <= 1;
  controls.next.disabled = viewer.currentPageNumber >= viewer.pagesCount;
  controls["zoom-out"].disabled = viewer.currentScale <= 0.25;
  controls["zoom-in"].disabled = viewer.currentScale >= 4;
  controls.fit.disabled = false;
};

const resize = () => {
  if (disposed || !viewer || !ready) return;
  if (fitWidth) viewer.currentScaleValue = "page-width";
  viewer.update();
  updateControls();
};

const goToPage = (value) => {
  if (!ready || disposed) return;
  const page = Number(value);
  if (Number.isInteger(page) && page >= 1 && page <= viewer.pagesCount) {
    viewer.currentPageNumber = page;
  }
  updateControls();
};

const zoom = (delta) => {
  if (!ready || disposed) return;
  fitWidth = false;
  viewer.currentScaleValue = String(Math.min(4, Math.max(0.25, viewer.currentScale + delta)));
  updateControls();
};

try {
  const missingControls = [
    ["status", status],
    ["viewer-container", container],
    ["page", pageInput],
    ...Object.entries(controls),
  ].filter(([, element]) => !element).map(([name]) => name);
  if (missingControls.length) {
    throw new Error(`Missing controls: ${missingControls.join(", ")}`);
  }
  const source = new URL(params.get("file") || "", window.location.href);
  if (!params.get("file") || source.origin !== window.location.origin || !source.pathname.startsWith("/api/tasks/")) {
    throw new Error("Invalid PDF source");
  }
  const base = "/pdf-viewer/vendor/pdfjs/legacy/";
  const pdfjs = await import(`${base}build/pdf.min.mjs`);
  globalThis.pdfjsLib = pdfjs;
  const { EventBus, PDFViewer, PDFLinkService } = await import(`${base}web/pdf_viewer.mjs`);
  if (!disposed) {
    pdfjs.GlobalWorkerOptions.workerSrc = "/pdf-viewer/vendor/pdfjs/legacy/build/pdf.worker.min.mjs";
    const eventBus = new EventBus();
    links = new PDFLinkService({ eventBus, externalLinkEnabled: false });
    viewer = new PDFViewer({
      container,
      eventBus,
      linkService: links,
      textLayerMode: 0,
      annotationMode: 1,
      annotationEditorMode: -1,
      removePageBorders: true,
    });
    links.setViewer(viewer);
    eventBus.on("pagesinit", () => {
      ready = true;
      resize();
    });
    eventBus.on("pagechanging", updateControls);
    eventBus.on("scalechanging", updateControls);
    eventBus.on("pagerendered", (event) => {
      if (!disposed) {
        status.textContent = event.error ? "原文页面加载失败" : "";
        document.body.dataset.rendered = event.error ? "error" : "true";
      }
    });
    controls.previous.addEventListener("click", () => goToPage(viewer.currentPageNumber - 1));
    controls.next.addEventListener("click", () => goToPage(viewer.currentPageNumber + 1));
    pageInput.addEventListener("change", () => goToPage(pageInput.value));
    pageInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter") goToPage(pageInput.value);
    });
    controls["zoom-out"].addEventListener("click", () => zoom(-0.25));
    controls["zoom-in"].addEventListener("click", () => zoom(0.25));
    controls.fit.addEventListener("click", () => {
      fitWidth = true;
      resize();
    });
    resizeObserver = new ResizeObserver(() => {
      cancelAnimationFrame(resizeFrame);
      resizeFrame = requestAnimationFrame(resize);
    });
    resizeObserver.observe(container);
    loadingTask = pdfjs.getDocument({
      url: source.href,
      withCredentials: true,
      cMapUrl: "/pdf-viewer/vendor/pdfjs/cmaps/",
      cMapPacked: true,
      standardFontDataUrl: "/pdf-viewer/vendor/pdfjs/standard_fonts/",
      wasmUrl: "/pdf-viewer/vendor/pdfjs/wasm/",
      isEvalSupported: false,
      enableXfa: false,
    });
    const pdf = await loadingTask.promise;
    if (!disposed) {
      viewer.setDocument(pdf);
      links.setDocument(pdf);
    }
  }
} catch (error) {
  if (!disposed) {
    console.error("MinerU PDF preview failed", error);
    status.textContent = error?.name === "InvalidPDFException"
      ? "原文 PDF 格式无效"
      : `原文页面加载失败：${error?.name || "Error"} ${error?.message || ""}`.trim();
    status.setAttribute("role", "alert");
    document.body.dataset.rendered = "error";
  }
}
