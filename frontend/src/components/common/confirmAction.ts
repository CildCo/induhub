import { nextTick } from "vue";
import { ElMessageBox, type ElMessageBoxOptions } from "element-plus";

/**
 * Destructive confirmations must default to the safe action. Element Plus
 * focuses the confirm button by default, so this helper disables that,
 * distinguishes the box with a unique class, and pins focus to the cancel
 * button while the Element Plus focus trap settles.
 *
 * Resolves `true` only when the confirm button is chosen; cancel, Escape and
 * close all resolve `false`.
 */

let confirmSequence = 0;

const FOCUS_FRAMES = 10;

function nextFrame(): Promise<void> {
  return new Promise<void>((resolve) => {
    if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => resolve());
    } else {
      setTimeout(resolve, 0);
    }
  });
}

/**
 * The element that opened the confirmation. Element Plus cannot always record
 * it itself after we move focus to the cancel button, so the helper restores
 * it explicitly.
 */
function currentTrigger(): HTMLElement | null {
  const element = document.activeElement;
  if (!(element instanceof HTMLElement)) return null;
  if (element === document.body) return null;
  // Only the message box itself is excluded. A confirmation opened from a
  // normal el-dialog also lives under `.el-overlay`, and that trigger must be
  // captured so focus can return to it (or to its dialog if it is removed).
  if (element.closest(".el-message-box, .el-overlay-message-box")) return null;
  return element;
}

function visibleAppDialog(): HTMLElement | null {
  const dialogs = Array.from(
    document.querySelectorAll<HTMLElement>('[role="dialog"]'),
  ).reverse();
  return (
    dialogs.find(
      (candidate) =>
        candidate.isConnected &&
        !candidate.classList.contains("el-message-box") &&
        !candidate.closest(".el-message-box, .el-overlay-message-box") &&
        candidate.getClientRects().length > 0,
    ) ?? null
  );
}

function focusElement(element: HTMLElement): void {
  if (!element.hasAttribute("tabindex")) {
    element.setAttribute("tabindex", "-1");
  }
  element.focus();
}

/**
 * Stable landing spot when the trigger was removed by the action. A
 * confirmation opened from inside a modal must return focus to that modal, not
 * to the page behind it. The message box may still be closing when the trigger
 * row disappears, so wait for it to leave the layout before choosing a target.
 */
function focusFallback(retries = 12): void {
  const messageBox = document.querySelector<HTMLElement>(
    ".el-message-box, .el-overlay-message-box",
  );
  if (
    messageBox &&
    messageBox.getClientRects().length > 0 &&
    retries > 0 &&
    typeof window !== "undefined"
  ) {
    window.setTimeout(() => focusFallback(retries - 1), 50);
    return;
  }
  const dialog = visibleAppDialog();
  if (dialog) {
    focusElement(dialog);
    return;
  }
  const activeTab = document.querySelector<HTMLElement>(
    '[role="tab"][aria-selected="true"]',
  );
  if (activeTab?.isConnected) {
    activeTab.focus();
    return;
  }
  const main = document.querySelector<HTMLElement>("#main-content");
  if (main) {
    focusElement(main);
    return;
  }
  const heading = document.querySelector<HTMLElement>("h1");
  if (heading) focusElement(heading);
}

/**
 * Return focus to the trigger. If the action removes the trigger while it is
 * focused, move focus to the active tab (or the page heading) instead of
 * leaving it on the body.
 */
function restoreFocus(trigger: HTMLElement | null): void {
  if (!trigger || !trigger.isConnected) {
    focusFallback();
    return;
  }
  trigger.focus();
  if (typeof MutationObserver === "undefined") return;
  const observer = new MutationObserver(() => {
    if (trigger.isConnected) return;
    observer.disconnect();
    const active = document.activeElement;
    if (active === null || active === document.body) focusFallback();
  });
  observer.observe(document.body, { childList: true, subtree: true });
  window.setTimeout(() => observer.disconnect(), 5000);
}

async function focusCancelButton(
  className: string,
  isSettled: () => boolean,
): Promise<void> {
  for (let attempt = 0; attempt < FOCUS_FRAMES; attempt += 1) {
    if (isSettled()) return;
    await nextTick();
    if (isSettled()) return;
    const box = document.querySelector(`.${className}`);
    const cancel = box?.querySelector<HTMLElement>(
      ".el-message-box__btns .el-button:not(.el-button--primary)",
    );
    cancel?.focus();
    await nextFrame();
  }
}

export async function confirmDestructive(
  message: string,
  title: string,
  options: Partial<ElMessageBoxOptions> = {},
): Promise<boolean> {
  confirmSequence += 1;
  const className = `induhub-destructive-confirm-${confirmSequence}`;
  const trigger = currentTrigger();
  let settled = false;

  const decision = ElMessageBox.confirm(message, title, {
    type: "warning",
    autofocus: false,
    ...options,
    customClass: [options.customClass, className].filter(Boolean).join(" "),
  })
    .then(() => {
      settled = true;
      return true;
    })
    .catch(() => {
      settled = true;
      return false;
    });

  await focusCancelButton(className, () => settled);
  const confirmed = await decision;
  // Let the focus trap release and its closing focus settle before handing
  // focus back to the trigger.
  await nextFrame();
  await nextFrame();
  restoreFocus(trigger);
  return confirmed;
}
