/**
 * Help view initialization.
 */

export function bindHelpEvents(switchView) {
  const openBtn = document.getElementById('open-runner-btn');
  if (openBtn) {
    openBtn.addEventListener('click', () => switchView('measure'));
  }
}
