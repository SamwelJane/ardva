"""Makes the browser tests read the page only when it is at rest.

Playwright waits before it clicks or fills, but count(), inner_text(), is_visible() and the like answer at once. After
a save the app shows its notice first and reloads the list behind it, so an immediate read saw the old list on a slow
machine. Importing this module makes those reads wait until no API request is running and none has just finished.
What is checked does not change. Set ARDVA_E2E_DELAY_MS to delay every API reply and prove that no test depends on
speed (CI runs the suites once with it)."""

from __future__ import annotations

import os

from playwright.sync_api import Browser, BrowserContext, Locator

QUIET_MS = 60
SCRIPT = """(() => {
  const real = window.fetch; let running = 0, last = 0;
  window.fetch = async (...args) => {
    running += 1;
    try {
      const reply = await real(...args);
      if (%d) await new Promise((done) => setTimeout(done, %d));
      return reply;
    } finally { running -= 1; last = performance.now(); }
  };
  window.__atRest = () => running === 0 && performance.now() - last > %d;
})();"""


def _watched(new_page):
    def wrapper(self, *args, **kwargs):
        page = new_page(self, *args, **kwargs)
        delay = int(os.environ.get("ARDVA_E2E_DELAY_MS", "0"))
        page.add_init_script(SCRIPT % (delay, delay, QUIET_MS))
        return page
    return wrapper


def _at_rest(read):
    def wrapper(self, *args, **kwargs):
        self.page.wait_for_function("() => !window.__atRest || window.__atRest()")
        return read(self, *args, **kwargs)
    return wrapper


for _cls in (Browser, BrowserContext):
    _cls.new_page = _watched(_cls.new_page)
for _name in ("count", "inner_text", "all_inner_texts", "text_content", "all_text_contents", "is_visible", "is_hidden",
              "is_enabled", "is_disabled", "is_checked", "input_value", "get_attribute"):
    setattr(Locator, _name, _at_rest(getattr(Locator, _name)))
