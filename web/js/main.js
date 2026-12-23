// გვერდის ჩონჩხი: ავტორიზაცია, ჩანართები და პერიოდული სინქრონიზაცია
import { authPage, changePassword } from "./auth.js";
import { chatPage } from "./chat.js";
import { api, h, toast } from "./common.js";
import { documentsPage } from "./documents.js";
import { processPage } from "./process.js";
import { openQuiz } from "./quiz.js";
import { roboWidget } from "./robo.js";
import { usersPage } from "./users.js";

const root = document.getElementById("root");
let stop = () => {};

function platform(user) {
  const admin = user.role === "admin";
  const badge = h("b", { class: "badge", hidden: true });
  const waiting = h("b", { class: "badge", hidden: true, title: "დოკუმენტები დასამუშავებლად" });
  const offline = h("p", { class: "offline", hidden: true, role: "alert" }, "სერვერთან კავშირი არ არის. გაუშვით web.py ხელახლა.");
  const quizName = h("span", {});
  let pendingId = 0;
  const quizBar = h("div", { class: "quiz-bar", hidden: true, role: "status" }, quizName,
    h("button", { type: "button", class: "primary", onclick: () => openQuiz(pendingId, sync).catch((e) => toast(e.message, true)) }, "შევსება"));
  const content = h("main", { class: "content" });
  const tabs = {
    ...(admin ? { users: "მომხმარებლები" } : {}),
    documents: admin ? "დოკუმენტები" : "ჩემი დოკუმენტები",
    chat: "მიმოწერა",
    process: "პროცესი",
  };
  let page = null;
  let revision = null;
  let waitingCount = null;
  let timer;
  let running = false;
  let again = false;
  let alive = true;

  const nav = h("nav", {}, Object.entries(tabs).map(([key, label]) => h("button", {
    type: "button", "data-tab": key, onclick: () => show(key),
  }, label, key === "chat" ? badge : key === "process" ? waiting : null)));

  function show(key, item = null) {
    if (!(key in tabs)) key = Object.keys(tabs)[0];
    page?.close?.();
    page = key === "users" ? usersPage(user, (id) => show("chat", id))
      : key === "documents" ? documentsPage(user)
      : key === "chat" ? chatPage(user, sync, (id) => show("process", id), item)
      : processPage(user, item);
    for (const button of nav.children) {
      if (button.dataset.tab === key) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    }
    content.replaceChildren(page.node);
    history.replaceState(null, "", "#" + key);
    sync();
  }

  async function sync() {
    if (!alive) return;
    if (running) { again = true; return; }
    running = true;
    clearTimeout(timer);
    const target = page;
    const sent = target?.request?.() ?? {};
    try {
      const reply = await api("POST", "sync", sent);
      if (!alive) return;
      offline.hidden = true;
      badge.textContent = reply.unread;
      badge.hidden = !reply.unread;
      if (admin) {
        if (waitingCount !== null && reply.waiting > waitingCount) toast("ახალი დოკუმენტი ელოდება დამუშავებას");
        waitingCount = reply.waiting;
        waiting.textContent = reply.waiting;
        waiting.hidden = !reply.waiting;
      }
      const pending = reply.pending ?? [];
      quizBar.hidden = !pending.length;
      if (pending.length && pending[0].id !== pendingId) {
        pendingId = pending[0].id;
        quizName.textContent = `შესავსები გაქვთ სავალდებულო ქვიზი: ${pending[0].title}`;
      }
      document.title = (reply.unread ? `(${reply.unread}) ` : "") + "პროცესის მონიტორი";
      if (target === page) {
        page?.update?.(reply, sent);
        if (revision !== null && revision !== reply.revision) page?.refresh?.();
      }
      revision = reply.revision;
    } catch (error) {
      if (!alive) return;
      if (error.status === 0) offline.hidden = false;
    }
    running = false;
    timer = setTimeout(sync, again ? 0 : 1000);
    again = false;
  }

  async function logout() {
    try { await api("POST", "logout"); } catch (error) { toast(error.message, true); return; }
    boot();
  }

  stop = () => { alive = false; clearTimeout(timer); page?.close?.(); document.querySelectorAll("dialog").forEach((d) => d.close()); };
  document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });

  root.replaceChildren(h("div", { class: "shell" },
    h("header", { class: "top" }, nav,
      h("div", { class: "me" }, h("span", {}, user.name, h("small", {}, admin ? "ადმინისტრატორი" : user.username)),
        h("button", { type: "button", class: "link", onclick: changePassword }, "პაროლი"),
        h("button", { type: "button", class: "link", onclick: logout }, "გასვლა"))),
    offline, quizBar, content, roboWidget(user)));
  show(location.hash.slice(1));
}

async function boot() {
  stop();
  stop = () => {};
  document.title = "პროცესის მონიტორი";
  try {
    const { user } = await api("GET", "info");
    if (user) platform(user);
    else {
      history.replaceState(null, "", "/");
      root.replaceChildren(authPage(platform));
      root.querySelector("input").focus();
    }
  } catch (error) {
    root.replaceChildren(h("p", { class: "offline" }, error.message));
    setTimeout(boot, 2000);
  }
}

document.addEventListener("signed-out", boot);
boot();
