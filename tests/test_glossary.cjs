const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

function makeNode(tag, text = '') {
  const attrs = new Map();
  const listeners = new Map();
  const classSet = new Set();
  const node = {
    tagName: tag.toUpperCase(),
    textContent: text,
    type: '',
    title: '',
    hidden: false,
    dataset: {},
    children: [],
    parentNode: null,
    nextElementSibling: null,
    classList: {
      add(...cs) { cs.forEach((c) => classSet.add(c)); },
      remove(...cs) { cs.forEach((c) => classSet.delete(c)); },
      contains(c) { return classSet.has(c); },
    },
    setAttribute(k, v) { attrs.set(k, String(v)); },
    getAttribute(k) { return attrs.has(k) ? attrs.get(k) : null; },
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, []);
      listeners.get(type).push(fn);
    },
    dispatch(type, ev = {}) {
      const e = { preventDefault() {}, stopPropagation() {}, ...ev };
      for (const fn of listeners.get(type) || []) fn(e);
    },
    append(...items) {
      for (const item of items) {
        if (this.children.length) {
          this.children[this.children.length - 1].nextElementSibling = item;
        }
        item.parentNode = this;
        this.children.push(item);
      }
    },
    querySelector(sel) {
      if (sel === '.term-tip') {
        return this.children.find((c) => c.classList.contains('term-tip')) || null;
      }
      return null;
    },
    set className(val) {
      classSet.clear();
      String(val || '').split(/\s+/).filter(Boolean).forEach((c) => classSet.add(c));
    },
    get className() { return [...classSet].join(' '); },
  };
  return node;
}

const h3Ratio = makeNode('h3', '历史市赚率');
const h3Dupont = makeNode('h3', '杜邦拆解');
const h3Plain = makeNode('h3', '其他普通标题');
const allNodes = [h3Ratio, h3Dupont, h3Plain];
const docListeners = new Map();

const doc = {
  createElement: (tag) => makeNode(tag),
  querySelectorAll(sel) {
    if (sel === '.term-tip[aria-expanded="true"]') {
      const open = [];
      for (const n of allNodes) {
        for (const c of n.children) {
          if (c.classList.contains('term-tip') && c.getAttribute('aria-expanded') === 'true') open.push(c);
        }
      }
      return open;
    }
    return allNodes;
  },
  addEventListener(type, fn) {
    if (!docListeners.has(type)) docListeners.set(type, []);
    docListeners.get(type).push(fn);
  },
};

const src = fs.readFileSync(__dirname + '/../program/glossary.js', 'utf8');
assert.doesNotMatch(src, /\b(innerHTML|outerHTML|document\.write|insertAdjacentHTML|eval\s*\(|new\s+Function)\b/);

const ctx = { document: doc, console };
vm.runInNewContext(src, ctx);
assert.ok(ctx.caitouGlossary && ctx.caitouGlossary.TERMS['市赚率']);
assert.ok(ctx.caitouGlossary.TERMS['杜邦拆解']);
assert.ok(ctx.caitouGlossary.TERMS['历史市赚率']);

const firstCount = ctx.caitouGlossary.attach(doc);
assert.equal(firstCount, 2, 'should attach exactly two glossary tooltips');
assert.equal(h3Ratio.children.length, 2);
assert.equal(h3Dupont.children.length, 2);
assert.equal(h3Plain.children.length, 0);

// Idempotence check
const secondCount = ctx.caitouGlossary.attach(doc);
assert.equal(secondCount, 0, 'repeated attach must not duplicate tooltips');

// Click toggles open/close and closes previously open tooltip
const [btnRatio, popRatio] = h3Ratio.children;
const [btnDupont, popDupont] = h3Dupont.children;
assert.equal(popRatio.hidden, true);
assert.match(popRatio.textContent, /公告/); // matches 历史市赚率 explanation, not generic 市赚率

btnRatio.dispatch('click');
assert.equal(btnRatio.getAttribute('aria-expanded'), 'true');
assert.equal(popRatio.hidden, false);

btnDupont.dispatch('click');
assert.equal(btnRatio.getAttribute('aria-expanded'), 'false');
assert.equal(popRatio.hidden, true);
assert.equal(btnDupont.getAttribute('aria-expanded'), 'true');
assert.equal(popDupont.hidden, false);

// Escape closes open tooltip
for (const fn of docListeners.get('keydown') || []) fn({ key: 'Escape' });
assert.equal(btnDupont.getAttribute('aria-expanded'), 'false');
assert.equal(popDupont.hidden, true);

console.log('glossary.js tests passed');
