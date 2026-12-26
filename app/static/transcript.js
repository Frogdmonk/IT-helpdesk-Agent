"use strict";

// Draws the conversation. All text is added as text, never as HTML.
const transcript = (() => {
  const log = document.getElementById("log");
  const BLOCKED = {
    injection: "Blocked by the safety check",
    off_topic: "Outside HR and IT",
    guard_error: "Safety check unavailable",
  };
  const KEEPS_DRAFT = ["not_heard", "error"]; // after any other reply an older draft is gone
  const DRAFT = /\n*Ticket draft \((HR|IT), (low|medium|high) priority\): "([\s\S]*)"\nReply "yes" to create it\.\s*$/;

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function toLatest() { log.scrollTop = log.scrollHeight; }

  // Follows the answer itself, because an open list of steps can be taller than it.
  function keepInView(node) { node.scrollIntoView({ block: "nearest" }); }

  // Handles **bold** and source numbers such as [1].
  function addInline(parent, text) {
    for (const part of text.split(/(\*\*.+?\*\*|\s*\[\d+\])/)) {
      const bold = part.match(/^\*\*(.+)\*\*$/);
      const source = part.match(/^\s*\[(\d+)\]$/);
      if (bold) parent.append(element("strong", bold[1]));
      else if (source) parent.append(element("sup", source[1], "cite"));
      else if (part) parent.append(part);
    }
  }

  function addFormatted(parent, text) {
    let list = null;
    for (const line of text.split("\n")) {
      if (!line.trim()) { list = null; continue; }
      const bullet = line.match(/^\s*(?:[-*]|\d+\.)\s+(.*)/);
      const target = element(bullet ? "li" : "p");
      addInline(target, bullet ? bullet[1] : line);
      if (bullet) {
        if (!list) { list = element("ul"); parent.append(list); }
        list.append(target);
      } else {
        list = null;
        parent.append(target);
      }
    }
  }

  function ticketCard([, team, priority, summary], onConfirm) {
    const card = element("div", "", "ticket");
    card.append(element("p", summary, "ticket-summary"));
    card.append(element("p", `${team} ticket, ${priority} priority`, "ticket-meta"));
    const confirm = element("button", "Create ticket");
    confirm.type = "button";
    confirm.addEventListener("click", onConfirm);
    card.append(confirm);
    return card;
  }

  // Splits the answer into words that come into focus as they are spoken. `unspoken` is the
  // length of anything read aloud after them. Returns a function taking progress, 0 to 1.
  function hideUntilSpoken(node, unspoken) {
    const walker = document.createTreeWalker(node.querySelector(".body"), NodeFilter.SHOW_TEXT);
    const texts = [];
    while (walker.nextNode()) texts.push(walker.currentNode);
    const words = [];
    let length = 0;
    for (const text of texts) {
      const isSource = text.parentNode.className === "cite"; // source numbers are not spoken
      const spans = text.data.match(/\s*\S+\s*/g)?.map((part) => {
        const span = element("span", part, "word");
        words.push({ span, start: length });
        if (!isSource) length += part.length;
        return span;
      });
      if (spans) text.replaceWith(...spans);
    }
    const total = length + unspoken;
    let next = 0;
    node.classList.add("speaking");
    node.setAttribute("aria-busy", "true");
    return (progress) => {
      const before = next;
      while (next < words.length && (progress >= 1 || words[next].start <= progress * total)) {
        words[next].span.classList.add("said");
        next += 1;
      }
      if (progress >= 1 || (unspoken && progress * total >= length)) {
        node.classList.remove("speaking");
        node.removeAttribute("aria-busy");
      }
      if (!node.classList.contains("speaking")) keepInView(node);
      else if (next !== before) keepInView(words[next - 1].span);
    };
  }

  function startTurn(text) {
    const turn = element("article", "", "turn");
    const question = element("p", text, "question");
    const steps = element("details", "", "steps");
    const title = element("summary");
    const list = element("ol");
    const rows = new Map();
    let started = 0; // set by the first step, so time spent talking is not counted
    steps.hidden = true;
    steps.setAttribute("aria-live", "off"); // too chatty to be read out
    steps.append(title, list);
    turn.append(question, steps);
    log.append(turn);
    toLatest();

    return {
      setQuestion(words, isLive) {
        question.textContent = words;
        question.classList.toggle("live", isLive);
        toLatest();
      },
      dropPreview() {
        if (question.classList.contains("live") || !question.textContent) question.remove();
      },
      remove() { turn.remove(); },

      step(event) {
        started ||= performance.now();
        let row = rows.get(event.id);
        if (!row) {
          row = element("li");
          rows.set(event.id, row);
          list.append(row);
        }
        row.className = event.status;
        row.replaceChildren(element("span", event.label, "step-name"));
        if (event.seconds >= 0.1) {
          row.append(element("span", `${event.seconds.toFixed(1)}s`, "step-time"));
        }
        if (event.detail) row.append(element("span", event.detail, "step-detail"));
        toLatest();
      },
      finishSteps() {
        const seconds = ((performance.now() - started) / 1000).toFixed(1);
        steps.hidden = !rows.size;
        title.textContent = `${rows.size} ${rows.size === 1 ? "step" : "steps"} in ${seconds}s`;
        list.querySelectorAll(".running").forEach((row) => { row.className = "stopped"; });
      },

      // Shows the reply. With `spoken`, returns a function that reveals it word by word.
      answer(reply, { spoken, onConfirm }) {
        if (!KEEPS_DRAFT.includes(reply.outcome)) {
          log.querySelectorAll(".ticket button").forEach((button) => button.remove());
        }
        const node = element("div", "", "answer");
        const blocked = BLOCKED[reply.outcome];
        if (blocked) node.append(element("p", blocked, "blocked"));
        const draft = reply.answer.match(DRAFT);
        const body = element("div", "", "body");
        addFormatted(body, draft ? reply.answer.slice(0, draft.index) : reply.answer);
        node.append(body);
        if (draft) node.append(ticketCard(draft, onConfirm));
        if (reply.sources.length) {
          const sources = element("ol", "", "sources");
          for (const s of reply.sources) {
            const item = element("li");
            item.value = s.number;
            item.append(element("span", s.section), element("span", s.document, "source-document"));
            sources.append(item);
          }
          node.append(sources);
        }
        steps.before(node); // the steps are a footnote to the answer
        keepInView(node);
        if (!spoken) return null;
        return hideUntilSpoken(node, draft ? draft[0].length : 0);
      },
    };
  }

  return {
    startTurn,
    clear() { log.replaceChildren(); },
    get isEmpty() { return !log.children.length; },
  };
})();
