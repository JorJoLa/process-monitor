// ონლაინ მიმოწერა ადმინისტრატორსა და მომხმარებელს შორის
import { api, date, h, time, toast } from "./common.js";
import { documentCard } from "./process.js";
import { quizCard, sendQuizDialog } from "./quiz.js";

export function chatPage(user, syncNow, openProcess, startThread = null) {
  const admin = user.role === "admin";
  let thread = admin ? startThread : user.id;
  let lastId = 0;
  let lastDay = "";
  let threadsKey = "";
  let cards = new Map();
  let files = new Map();

  const log = h("div", { class: "messages", role: "log", tabindex: "0", "aria-label": "შეტყობინებები" });
  const name = h("strong", {}, admin ? "აირჩიეთ მომხმარებელი" : "ადმინისტრატორი");
  const status = h("small");
  const seen = h("small", { class: "seen" });
  const text = h("textarea", { rows: 1, maxlength: 2000, placeholder: "დაწერეთ შეტყობინება", "aria-label": "შეტყობინება" });
  const send = h("button", { type: "submit", class: "primary" }, "გაგზავნა");
  const compose = h("form", { class: "compose" }, text, send);
  const threads = h("div", { class: "threads" });
  const sendQuiz = h("button", {
    type: "button", class: "send-quiz",
    onclick: () => sendQuizDialog(thread, name.textContent, syncNow).catch((error) => toast(error.message, true)),
  }, "ქვიზის გაგზავნა");
  const back = h("button", { type: "button", class: "link back", onclick: () => { open(null); } }, "სია");
  const room = h("div", { class: "room" }, h("header", {}, admin ? back : null, h("div", {}, name, status), admin ? sendQuiz : null), log, seen, compose);
  const box = h("div", { class: "chat" }, admin ? threads : null, room);
  const node = h("section", { class: "fill" }, h("div", { class: "head" }, h("h1", {}, "მიმოწერა")), box);

  function open(id) {
    if (id === thread && lastId) return;
    thread = id;
    lastId = 0; lastDay = ""; threadsKey = "";
    log.replaceChildren();
    cards = new Map();
    files = new Map();
    seen.textContent = ""; status.textContent = "";
    if (!id) name.textContent = "აირჩიეთ მომხმარებელი";
    layout();
    if (id) text.focus();
    syncNow();
  }

  function layout() {
    box.classList.toggle("open", Boolean(thread));
    compose.hidden = sendQuiz.hidden = !thread;
  }

  compose.addEventListener("submit", async (event) => {
    event.preventDefault();
    const body = text.value.trim();
    if (!body || send.disabled) return;
    send.disabled = true;
    try {
      await api("POST", "messages", { thread, body });
      text.value = "";
      syncNow();
    } catch (error) { toast(error.message, true); }
    send.disabled = false;
    text.focus();
  });
  text.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      compose.requestSubmit();
    }
  });

  function showMessages(messages) {
    const fresh = messages.filter((item) => item.id > lastId);
    if (!fresh.length) return;
    const atEnd = lastId === 0 || log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    for (const item of fresh) {
      const mine = Boolean(item.from_admin) === admin;
      const day = date(item.created).split(" ")[0];
      if (day !== lastDay) { log.append(h("p", { class: "day" }, day)); lastDay = day; }
      const other = item.from_admin && item.sender !== user.name;
      const card = item.quiz_id ? quizCard(item, admin, syncNow)
        : item.document_id ? documentCard(item, admin, openProcess) : null;
      if (item.quiz_id) cards.set(item.quiz_id, card);
      if (item.document_id) files.set(item.document_id, card);
      log.append(h("div", { class: mine ? "message mine" : "message", "data-id": item.id },
        other ? h("small", {}, item.sender) : null, card ? card.node : h("p", {}, item.body), h("time", {}, time(item.created))));
      lastId = item.id;
    }
    if (atEnd || fresh.some((item) => Boolean(item.from_admin) === admin)) log.scrollTop = log.scrollHeight;
  }

  function showThreads(items) {
    const key = JSON.stringify([thread, items]);
    if (key === threadsKey) return;
    threadsKey = key;
    threads.replaceChildren(...(items.length ? items.map((item) => h("button", {
      type: "button", class: "thread", "aria-pressed": String(item.id === thread), onclick: () => open(item.id),
    }, h("i", { class: item.online ? "dot on" : "dot" }),
    h("span", {}, h("strong", {}, item.name), h("small", {}, item.last || "მიმოწერა ჯერ არ არის")),
    item.unread ? h("b", { class: "badge" }, String(item.unread)) : null))
      : [h("p", { class: "empty" }, "მომხმარებლები ჯერ არ არიან.")]));
  }

  layout();
  return {
    node,
    open,
    request: () => ({ thread, open: true, after: lastId, visible: !document.hidden }),
    /** sent არის ის მოთხოვნა, რომლის პასუხიც მოვიდა. */
    update(reply, sent) {
      if (admin) {
        showThreads(reply.threads);
        const current = reply.threads.find((item) => item.id === thread);
        if (thread && !current) { open(null); return; }
        if (current) name.textContent = current.name;
        reply.online = current?.online;
      }
      if (sent.thread !== thread || !thread) return;
      status.textContent = reply.online ? "ონლაინ" : "ოფლაინ";
      status.className = reply.online ? "online" : "";
      showMessages(reply.messages);
      for (const quiz of reply.quizzes ?? []) cards.get(quiz.id)?.update(quiz);
      for (const [id, card] of files) card.update((reply.documents ?? []).find((item) => item.id === id));
      const mine = [...log.querySelectorAll(".mine")].at(-1);
      seen.textContent = mine && mine === log.lastElementChild && reply.seen >= Number(mine.dataset.id) ? "ნანახია" : "";
      if (!log.childElementCount) log.append(h("p", { class: "empty" }, "დაწერეთ პირველი შეტყობინება."));
      else if (lastId) log.querySelector(":scope > .empty")?.remove();
    },
  };
}
