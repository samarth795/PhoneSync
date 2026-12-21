// Keep keyboard focus inside the frontmost modal and restore the opener.
const selector =
  'button:not(:disabled),input:not(:disabled),textarea,select,a[href],summary,video[controls],[tabindex="0"]';
let current;
const openers = new WeakMap();
function controls() {
  return [...current.querySelectorAll(selector)].filter(
    (el) => el.getClientRects().length,
  );
}
function sync() {
  const top = [...document.querySelectorAll("[role=dialog]")].at(-1);
  if (top === current) return;
  const previous = current;
  current = top;
  if (previous && !previous.isConnected) openers.get(previous)?.focus();
  if (current && !current.contains(document.activeElement)) {
    openers.set(current, document.activeElement);
    controls()[0]?.focus();
  }
}
new MutationObserver(sync).observe(document.getElementById("root"), {
  childList: true,
  subtree: true,
});
document.addEventListener(
  "keydown",
  (e) => {
    if (!current) return;
    if (e.key === "Escape") {
      const label = current.getAttribute("aria-label");
      if (
        label === "Send to phone" ||
        label === "Compare" ||
        label === "Welcome to PhoneSync"
      ) {
        e.stopPropagation();
        controls()[0]?.click();
      }
    }
    if (e.key !== "Tab") return;
    const list = controls();
    if (!list.length) {
      e.preventDefault();
      return;
    }
    const index = list.indexOf(document.activeElement);
    if (index < 0 || index === (e.shiftKey ? 0 : list.length - 1)) {
      e.preventDefault();
      list[e.shiftKey ? list.length - 1 : 0].focus();
    }
  },
  true,
);
