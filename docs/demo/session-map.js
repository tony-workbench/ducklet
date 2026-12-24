// The thoughts above the friend's head: a bubble for each point, and the note a press opens under it. The bubbles
// sit in a wrapped row in their own panel; the open note goes right under the row of its bubble, so it pushes the
// rest down and lies over nothing.

import { h } from './dom.js';
import { bubble } from './session-parts.js';
import { chime } from './sounds.js';
import { points as words, session as sessionWords } from './strings-session.js';

const capital = (text) => text.replace(/^./, (c) => c.toUpperCase());

function adviceFor(point, asked, who) {
  if (point.status === 'clear') return words.adviceClear;
  if (point.status === 'vague') return words.adviceVague(who);
  if (point.status === 'wrong') return point.id === asked ? words.adviceAsked(who) : words.adviceWrong;
  return words.adviceUnseen;
}

function redraw(node, point, { focus, asked, over }) {
  const before = node.el.dataset.status;
  node.update(point);
  node.wrap.classList.toggle('focus', point.id === focus && !over);
  node.wrap.classList.toggle('asked', point.id === asked);
  if (before === point.status) return;
  node.el.classList.remove('pop');
  void node.el.offsetWidth; // start the pop again
  node.el.classList.add('pop');
  if (point.status === 'clear') chime();
}

export class PointMap {
  nodes = new Map(); // point id -> { el, wrap, update }
  openId = null; // the bubble whose note is open
  note = h('div', { class: 'note-pop', role: 'dialog', 'aria-label': words.about, hidden: true });
  listening = new AbortController();

  constructor(live) {
    this.live = live;
    this.panel = live.ui.thoughts;
    const { signal } = this.listening;
    document.addEventListener('keydown', (e) => e.key === 'Escape' && this.escape(), { signal });
    document.addEventListener('click', (e) => !this.note.contains(e.target) && this.close(), { signal });
  }

  add(point) {
    const node = bubble(point);
    node.wrap = h('div', { class: 'thought' }, node.el);
    node.el.addEventListener('click', (e) => {
      e.stopPropagation();
      this.toggle(point.id);
    });
    this.nodes.set(point.id, node);
    this.panel.append(node.wrap);
    return node;
  }

  fill() {
    const { live, note } = this;
    const point = live.s.map.find((p) => p.id === this.openId);
    if (!point) return this.close();
    note.dataset.status = point.status;
    note.replaceChildren(
      h('p', { class: 'note-state', text: capital(words[point.status]) }),
      h('p', { class: 'note-advice', text: adviceFor(point, live.asked(), live.who) }),
    );
  }

  toggle(id) {
    const again = this.openId === id;
    this.close();
    if (again) return;
    this.openId = id;
    this.nodes.get(id).el.setAttribute('aria-expanded', 'true');
    this.panel.append(this.note);
    this.note.hidden = false;
    this.fill();
    this.layout();
  }

  close() {
    this.nodes.get(this.openId)?.el.setAttribute('aria-expanded', 'false');
    this.openId = null;
    this.note.hidden = true;
    this.note.remove();
  }

  escape() {
    const open = this.nodes.get(this.openId);
    this.close();
    open?.el.focus();
  }

  /** Puts the open note after the last bubble of its row, its tail pointing at its bubble. */
  layout() {
    const { note, panel } = this;
    const open = this.nodes.get(this.openId);
    if (!open) return;
    let after = open.wrap;
    for (let el = after.nextElementSibling; el && el !== note; el = el.nextElementSibling) {
      if (el.offsetTop > open.wrap.offsetTop + 4) break;
      after = el;
    }
    if (after.nextElementSibling !== note) after.after(note);
    const spot = open.el.getBoundingClientRect();
    const x = (spot.left + spot.right) / 2 - panel.getBoundingClientRect().left;
    note.style.setProperty('--tail', `${Math.max(12, Math.round(x - 14))}px`);
  }

  draw() {
    const { live } = this;
    const { s } = live;
    const marks = { focus: live.help().point, asked: live.asked(), over: s.done };
    for (const point of s.map) redraw(this.nodes.get(point.id) || this.add(point), point, marks);
    const clear = s.map.filter((p) => p.status === 'clear').length;
    live.ui.count.textContent = sessionWords.gets(live.who, clear, s.map.length);
    if (this.openId) this.fill();
    this.layout();
  }

  destroy() {
    this.listening.abort();
  }
}
