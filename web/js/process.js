// დოკუმენტების დამუშავება: რიგი მფლობელების მიხედვით, ეტაპები და ანგარიში
import { api, date, h, toast } from "./common.js";

const POLL_MS = 100; // ისევე, როგორც ProcessView.POLL_MS
const STEP = { pending: "მოლოდინში", done: "დასრულდა", cancelled: "გაუქმდა", error: "შეცდომა" };
const STATUS = { new: "ელოდება დამუშავებას", running: "მუშავდება", done: "დამუშავდა", error: "შეცდომა" };

const bar = (label, extra = "") => h("div", {
  class: "bar " + extra, role: "progressbar", "aria-label": label, "aria-valuemin": 0, "aria-valuemax": 100,
}, h("i"));

function setBar(node, value) {
  node.setAttribute("aria-valuenow", value);
  node.firstElementChild.style.width = value + "%";
}

function reportView(document) {
  const report = document.report;
  const rows = [
    ["მფლობელი", document.owner],
    ["ფაილი", document.filename],
    ["გვერდები", report.pages],
    ["სიტყვები", report.words],
    ["ნაპოვნი უნარები", report.skills.length ? report.skills.map((name) => h("span", { class: "tag" }, name)) : "ვერ მოიძებნა"],
    ["ელფოსტა", report.emails.join(", ")],
    ["ტელეფონი", report.phones.join(", ")],
    ["ტექსტის დასაწყისი", report.preview && h("span", { class: "text" }, report.preview)],
    ["შენიშვნა", report.note],
    ["დაამუშავა", `${report.started_by}, ${date(document.processed)}`],
  ].filter(([, value]) => value);
  return h("div", { class: "report" }, h("h2", {}, "ანგარიში"),
    h("dl", {}, rows.flatMap(([name, value]) => [h("dt", {}, name), h("dd", {}, typeof value === "number" ? String(value) : value)])));
}

export function processPage(user, chosen = null) {
  const admin = user.role === "admin";
  const queue = h("div", { class: "queue" });
  const all = h("button", { type: "button", hidden: true, onclick: startAll }, "ყველას გაშვება");
  const title = h("h1");
  const owner = h("p", { class: "owner" });
  const percent = h("output", { class: "percent" }, "0%");
  const total = bar("ჯამური პროგრესი", "total");
  const list = h("ol", { class: "steps" });
  const log = h("div", { class: "log", role: "log", tabindex: "0", "aria-label": "ჟურნალი" });
  const cancel = h("button", { type: "button", onclick: () => call("POST", "/cancel") }, "გაუქმება");
  const start = h("button", { type: "button", class: "primary", onclick: () => call("POST", "") }, "გაშვება");
  const report = h("div");
  const monitor = h("div", { class: "monitor", hidden: true },
    h("div", { class: "process-head" }, h("div", {}, title, owner), percent),
    total, list, admin ? h("div", { class: "actions" }, start, cancel) : null, report, log);
  let items = [];
  let timer;
  let latest = 0;
  let closed = false;
  let logText = null;
  let reportKey = null;

  async function reload() {
    try { items = await api("GET", "process"); } catch (error) { if (error.status) toast(error.message, true); return; }
    if (closed) return;
    if (!items.some((item) => item.id === chosen)) {
      chosen = (items.find((item) => item.status === "running") ?? items.find((item) => item.status === "new") ?? items[0])?.id ?? null;
    }
    draw();
    call("GET", "");
  }

  function draw() {
    const waiting = items.filter((item) => item.status === "new").length;
    all.hidden = !admin || waiting < 2;
    monitor.hidden = chosen === null;
    queue.replaceChildren(...(items.length ? items.map((item) => h("button", {
      type: "button", "aria-pressed": String(item.id === chosen), onclick: () => select(item.id),
    }, h("strong", {}, admin ? item.owner : item.title), admin ? h("span", {}, item.title) : null,
    h("small", { class: "state " + item.status }, STATUS[item.status])))
      : [h("p", { class: "empty" }, admin ? "დოკუმენტები ჯერ არ არის." : "დოკუმენტს „ჩემს დოკუმენტებში“ დაამატებთ, შემდეგ მის დამუშავებას აქ ნახავთ.")]));
  }

  function select(id) {
    chosen = id;
    draw();
    call("GET", "");
  }

  function render({ document: file, state }) {
    title.textContent = file.title;
    owner.replaceChildren("ეკუთვნის: ", h("strong", {}, file.owner));
    percent.textContent = state.total + "%";
    setBar(total, state.total);
    if (list.children.length !== state.steps.length) {
      list.replaceChildren(...state.steps.map((step) => h("li", {},
        h("span", { class: "lamp" }), h("span", { class: "title" }, step.title), bar(step.title), h("span", { class: "status" }))));
    }
    state.steps.forEach((step, i) => {
      const row = list.children[i];
      row.className = step.state;
      setBar(row.querySelector(".bar"), step.progress);
      row.querySelector(".status").textContent = step.state === "running" ? step.progress + "%" : STEP[step.state];
    });
    const lines = state.log.length ? state.log
      : [file.status === "new" ? (admin ? "დასაწყებად დააჭირეთ „გაშვებას“." : "დოკუმენტს ადმინისტრატორი გაუშვებს დამუშავებაზე.") : STATUS[file.status]];
    if (lines.join("\n") !== logText) {
      logText = lines.join("\n");
      log.replaceChildren(...lines.map((line) => h("p", {}, line)));
      log.scrollTop = log.scrollHeight;
    }
    start.disabled = state.running;
    start.textContent = file.status === "done" || file.status === "error" ? "ხელახლა გაშვება" : "გაშვება";
    cancel.disabled = !state.running || state.cancelling;
    const ready = !state.running && file.status === "done" && file.report;
    const key = ready ? `${file.id}:${file.processed}` : "";
    if (key !== reportKey) {
      reportKey = key;
      report.replaceChildren(...(ready ? [reportView(file)] : []));
    }
    const known = items.find((item) => item.id === file.id);
    if (known && known.status !== file.status) { known.status = file.status; draw(); }
  }

  async function call(method, action) {
    clearTimeout(timer);
    if (chosen === null) return;
    const id = ++latest;
    let delay = 1000;
    try {
      const reply = await api(method, `process/${chosen}${action}`);
      if (id !== latest || closed) return; // მოძველებული პასუხი
      render(reply);
      if (reply.state.running) delay = POLL_MS;
    } catch (error) {
      if (id !== latest || closed) return;
      if (error.status === 404) { chosen = null; reload(); return; }
      if (error.status) toast(error.message, true);
    }
    timer = setTimeout(() => call("GET", ""), delay);
  }

  async function startAll() {
    all.disabled = true;
    try {
      const { started } = await api("POST", "process");
      toast(`გაეშვა ${started.length} დოკუმენტი`);
      if (started.length) chosen = started[0];
      await reload();
    } catch (error) { toast(error.message, true); }
    all.disabled = false;
  }

  reload();
  return {
    node: h("section", {}, h("div", { class: "head" }, h("h1", {}, "პროცესი"), all),
      h("div", { class: "process" }, queue, monitor)),
    refresh: reload,
    close() { closed = true; clearTimeout(timer); },
  };
}

/** ატვირთული დოკუმენტის ბარათი მიმოწერაში. */
export function documentCard(message, admin, openProcess) {
  const status = h("small");
  const button = h("button", { type: "button" });
  const node = h("div", { class: "quiz-card" }, h("strong", {}, message.body), status, button);
  let current = null;
  button.addEventListener("click", async () => {
    try {
      if (admin && current === "new") await api("POST", `process/${message.document_id}`);
      openProcess(message.document_id);
    } catch (error) { toast(error.message, true); }
  });
  return {
    node,
    update(item) {
      current = item?.status ?? null;
      status.textContent = item ? STATUS[current] : "დოკუმენტი წაშლილია";
      status.className = "state " + (current ?? "");
      button.hidden = !item;
      const run = admin && current === "new";
      button.textContent = run ? "პროცესში გაშვება" : "პროცესის ნახვა";
      button.className = run ? "primary" : "";
    },
  };
}
