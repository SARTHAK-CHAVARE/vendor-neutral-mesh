// Parse every ```mermaid block in the given Markdown files with the real Mermaid
// parser, so a typo in a diagram is caught before GitHub shows "Unable to render".
// Run through scripts/check-docs.sh, which installs the pinned packages it needs
// (mermaid, jsdom) into .tools/mermaid-check/ and runs this file from there.
import { readFileSync } from 'node:fs';
import { JSDOM } from 'jsdom';
const dom = new JSDOM('<!doctype html><html><body></body></html>', { pretendToBeVisual: true });
globalThis.window = dom.window; globalThis.document = dom.window.document;
for (const k of ['Element', 'HTMLElement', 'SVGElement', 'Node', 'DOMParser', 'navigator']) {
  if (!(k in globalThis)) { try { globalThis[k] = dom.window[k]; } catch {} }
}
const { default: mermaid } = await import('mermaid');
mermaid.initialize({ startOnLoad: false });
let failures = 0, count = 0;
for (const file of process.argv.slice(2)) {
  const text = readFileSync(file, 'utf8');
  const re = /```mermaid\n([\s\S]*?)```/g;
  let m;
  while ((m = re.exec(text))) {
    count++;
    const line = text.slice(0, m.index).split('\n').length;
    try {
      const r = await mermaid.parse(m[1]);
      console.log(`OK   ${file}:${line} ${r.diagramType}`);
    } catch (e) {
      failures++;
      console.log(`FAIL ${file}:${line} ${String(e.message || e).split('\n').slice(0, 4).join(' | ')}`);
    }
  }
}
// negative control: a broken diagram must fail
try { await mermaid.parse('flowchart LR\n  a --> '); console.log('NEGATIVE CONTROL DID NOT FAIL'); failures++; }
catch { console.log('negative control: broken diagram rejected as expected'); }
console.log(`${count} diagrams, ${failures} failures`);
process.exit(failures ? 1 : 0);
