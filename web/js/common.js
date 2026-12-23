// საერთო დამხმარე ფუნქციები

/** ქმნის ელემენტს. ტექსტი ყოველთვის ტექსტად ჯდება და არა HTML-ად. */
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined));
  return node;
}

export async function api(method, path, data) {
  let reply;
  try {
    reply = await fetch("/api/" + path, {
      method, body: data === undefined ? undefined : JSON.stringify(data),
    });
  } catch {
    throw Object.assign(new Error("სერვერთან კავშირი არ არის. გაუშვით web.py ხელახლა."), { status: 0 });
  }
  const body = await reply.json();
  if (!reply.ok) {
    if (reply.status === 401 && !["login", "info"].includes(path)) {
      document.dispatchEvent(new Event("signed-out"));
    }
    throw Object.assign(new Error(body.error), { status: reply.status });
  }
  return body;
}

let toastTimer;
export function toast(message, bad = false) {
  const box = document.getElementById("toast");
  box.textContent = message;
  box.className = bad ? "show bad" : "show";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.className = ""; }, 4000);
}

export function field(label, control, hint) {
  return h("label", { class: "field" }, h("span", {}, label), control,
    hint ? h("small", {}, hint) : null);
}

/** ფორმა, რომელიც გაგზავნისას ღილაკს თიშავს და შეცდომას იქვე აჩვენებს. */
export function form(children, buttons, submit) {
  const error = h("p", { class: "error", role: "alert" });
  const node = h("form", { novalidate: true }, children, error, h("div", { class: "actions" }, buttons));
  node.addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = node.querySelector("[type=submit]");
    button.disabled = true;
    error.textContent = "";
    try {
      await submit(node);
    } catch (problem) {
      error.textContent = problem.message;
    }
    button.disabled = false;
  });
  return node;
}

export function dialog(title, content) {
  const box = h("dialog", { "aria-label": title }, h("h2", {}, title), content);
  box.addEventListener("close", () => box.remove());
  document.body.append(box);
  box.showModal();
  box.scrollTop = 0; // ფოკუსი ბოლო ღილაკზე გვერდს ქვემოთ ჩაწევდა
  return box;
}

export function formDialog(title, children, action, submit) {
  const box = dialog(title, form(children, [
    h("button", { type: "button", onclick: () => box.close() }, "დახურვა"),
    h("button", { type: "submit", class: "primary" }, action),
  ], async (node) => { await submit(node); box.close(); }));
  return box;
}

export function confirmDialog(title, message, action) {
  return new Promise((resolve) => {
    const box = dialog(title, h("div", {}, h("p", {}, message), h("div", { class: "actions" },
      h("button", { type: "button", onclick: () => box.close() }, "არა"),
      h("button", { type: "button", class: "danger", onclick: () => box.close("yes") }, action))));
    box.addEventListener("close", () => resolve(box.returnValue === "yes"));
  });
}

const two = (number) => String(number).padStart(2, "0");
export function date(seconds) {
  const d = new Date(seconds * 1000);
  return `${two(d.getDate())}.${two(d.getMonth() + 1)}.${d.getFullYear()} ${time(seconds)}`;
}
export function time(seconds) {
  const d = new Date(seconds * 1000);
  return `${two(d.getHours())}:${two(d.getMinutes())}`;
}
export function size(bytes) {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} კბ`
    : `${(bytes / 1024 / 1024).toFixed(1)} მბ`;
}
