"""Real-DOM port geometry and no-layout-read regression for server-driven moves."""
import os
import unittest
from playwright.sync_api import expect, sync_playwright


class PortGeometryTests(unittest.TestCase):
    def test_moves_reuse_offsets_and_layout_changes_remeasure(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH", "/usr/bin/chromium"))
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script("""{
                window.geometryReads = 0;
                const rect = Element.prototype.getBoundingClientRect;
                Element.prototype.getBoundingClientRect = function() {
                    if (this.hasAttribute('data-anchor-dot')) window.geometryReads++;
                    return rect.call(this);
                };
                const offset = Object.getOwnPropertyDescriptor(HTMLElement.prototype, 'offsetTop');
                Object.defineProperty(HTMLElement.prototype, 'offsetTop', {
                    ...offset, get() {
                        if (this.hasAttribute('data-node-ports')) window.geometryReads++;
                        return offset.get.call(this);
                    }
                });
            }""")
            page.goto(os.environ.get("GEOMETRY_TEST_URL", "http://127.0.0.1:8181/?port-geometry-regression"))
            expect(page.locator("[data-anchor-dot]")).to_have_count(2)

            def settled():
                page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                page.wait_for_function("""() => {
                    const text = document.querySelector('#geometry').textContent;
                    const positions = Object.fromEntries(text.split(';').map(p => {
                        const [id, xy] = p.split(':'); return [id, xy?.split(',').map(Number)];
                    }));
                    const canvas = document.querySelector('.node-editor__canvas');
                    const m = new DOMMatrix(getComputedStyle(canvas).transform);
                    return [...document.querySelectorAll('[data-anchor]')].every(row => {
                        const id = row.textContent.trim();
                        const rect = row.querySelector('[data-anchor-dot]').getBoundingClientRect();
                        const node = row.closest('[data-node]');
                        const origin = node.getBoundingClientRect();
                        const expected = [(rect.x + rect.width/2-origin.x)/m.a + parseFloat(node.style.left), (rect.y + rect.height/2-origin.y)/m.d + parseFloat(node.style.top)];
                        return positions[id] && expected.every((v,i) => Math.abs(v-positions[id][i]) < 1);
                    });
                }""")

            settled()
            for action in [None, "resize-body", "reverse-ports"]:
                if action:
                    page.locator("#" + action).click()
                    settled()
                page.evaluate("window.geometryReads = 0")
                for _ in range(5):
                    page.locator("#move-node").click()
                    # Probe DOM through the saved native method only after asserting
                    # production has not remeasured; our geometry check reads dots too.
                    page.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
                self.assertEqual(page.evaluate("window.geometryReads"), 0)
                settled()
            # A declared port can coexist with a measured fallback port. Its
            # offset is authoritative even when deliberately unlike the dot.
            def declared_settled(offset):
                page.wait_for_function("""([x, y]) => {
                    const positions = Object.fromEntries(document.querySelector('#geometry').textContent.split(';').map(p => {
                        const [id, xy] = p.split(':'); return [id, xy.split(',').map(Number)];
                    }));
                    const node = document.querySelector('[data-node]');
                    const origin = [parseFloat(node.style.left), parseFloat(node.style.top)];
                    const row = [...document.querySelectorAll('[data-anchor]')].find(row => row.textContent.trim() === 'b');
                    const dot = row.querySelector('[data-anchor-dot]').getBoundingClientRect();
                    const rect = node.getBoundingClientRect();
                    const m = new DOMMatrix(getComputedStyle(document.querySelector('.node-editor__canvas')).transform);
                    const measured = [(dot.x + dot.width/2 - rect.x)/m.a + origin[0], (dot.y + dot.height/2 - rect.y)/m.d + origin[1]];
                    return positions.a.every((v, i) => Math.abs(v - origin[i] - [x, y][i]) < 1)
                        && positions.b.every((v, i) => Math.abs(v - measured[i]) < 1);
                }""", arg=offset)

            page.locator('#toggle-declared').click()
            declared_settled([40, 60])
            page.locator('#shift-declared').click()
            declared_settled([55, 75])
            for action in [None, 'resize-body', 'reverse-ports']:
                if action:
                    page.locator('#' + action).click()
                    declared_settled([55, 75])
                page.evaluate('window.geometryReads = 0')
                for _ in range(5):
                    page.locator('#move-node').click()
                    page.evaluate('() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))')
                self.assertEqual(page.evaluate('window.geometryReads'), 0)
                declared_settled([55, 75])
            page.locator('#toggle-declared').click()
            settled()
            self.assertEqual(errors, [])
            browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
