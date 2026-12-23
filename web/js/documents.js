// დოკუმენტები: მომხმარებელი ხედავს თავისას, ადმინისტრატორი ყველასას
import { api, confirmDialog, date, field, formDialog, h, size, toast } from "./common.js";

const KINDS = { cv: "CV", letter: "სამოტივაციო წერილი", other: "სხვა" };
const ACCEPT = ".pdf,.doc,.docx,.odt,.rtf,.txt,.png,.jpg,.jpeg";
const OPENS = /\.(pdf|txt|png|jpe?g)$/i;
const MAX_FILE = 5 * 1024 * 1024;

function readFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(",")[1] ?? "");
    reader.onerror = () => reject(new Error("ფაილი ვერ წაიკითხა"));
    reader.readAsDataURL(file);
  });
}

async function addDialog(user, reload) {
  const kind = h("select", { name: "kind" },
    Object.entries(KINDS).map(([value, label]) => h("option", { value }, label)));
  const title = h("input", { name: "title", maxlength: 120, required: true });
  const file = h("input", { type: "file", accept: ACCEPT });
  const text = h("textarea", { rows: 9, maxlength: 50000 });
  const byFile = field("ფაილი", file, "PDF, Word, ტექსტი ან სურათი, მაქსიმუმ 5 მბ");
  const byText = field("ტექსტი", text);
  byText.hidden = true;

  const tab = (label, writing) => h("button", {
    type: "button", "aria-pressed": String(!writing), onclick: () => {
      byText.hidden = !writing; byFile.hidden = writing;
      for (const item of tabs.children) item.setAttribute("aria-pressed", String(item === tabs.children[+writing]));
    },
  }, label);
  const tabs = h("div", { class: "switch" });
  tabs.append(tab("ფაილის ატვირთვა", false), tab("ტექსტის დაწერა", true));

  file.addEventListener("change", () => {
    if (!title.value && file.files[0]) title.value = file.files[0].name.replace(/\.[^.]+$/, "").slice(0, 120);
  });

  const fields = [field("ტიპი", kind), tabs, byFile, byText, field("სათაური", title)];
  let owner;
  if (user.role === "admin") {
    const users = await api("GET", "users");
    owner = h("select", {}, users.map((item) =>
      h("option", { value: item.id }, `${item.name} (${item.username})`)));
    fields.unshift(field("ვის დაემატოს", owner));
  }

  formDialog("დოკუმენტის დამატება", fields, "დამატება", async () => {
    const data = { kind: kind.value, title: title.value, user_id: owner?.value };
    if (byFile.hidden) data.text = text.value;
    else {
      const chosen = file.files[0];
      if (!chosen) throw new Error("აირჩიეთ ფაილი");
      if (chosen.size > MAX_FILE) throw new Error("ფაილი 5 მბ-ზე დიდია");
      data.filename = chosen.name;
      data.content = await readFile(chosen);
    }
    await api("POST", "documents", data);
    toast("დოკუმენტი დაემატა");
    reload();
  });
}

export function documentsPage(user) {
  const admin = user.role === "admin";
  const list = h("tbody");
  const empty = h("p", { class: "empty" });
  const table = h("table", {}, h("thead", {}, h("tr", {},
    ["დოკუმენტი", admin ? "მფლობელი" : null, "ტიპი", "დამატებულია", ""].filter((x) => x !== null)
      .map((name) => h("th", {}, name)))), list);
  const search = h("input", { type: "search", placeholder: "ძებნა", "aria-label": "ძებნა", oninput: draw });
  let items = [];

  function draw() {
    const query = search.value.trim().toLowerCase();
    const shown = items.filter((item) =>
      [item.title, item.filename, item.owner, KINDS[item.kind]].join(" ").toLowerCase().includes(query));
    empty.textContent = items.length ? "ვერაფერი მოიძებნა."
      : admin ? "დოკუმენტები ჯერ არ არის." : "დაამატეთ თქვენი CV ან სამოტივაციო წერილი.";
    empty.hidden = shown.length > 0;
    table.hidden = shown.length === 0;
    search.hidden = items.length === 0;
    list.replaceChildren(...shown.map(row));
  }

  function row(item) {
    const path = `/api/documents/${item.id}/file`;
    return h("tr", {},
      h("td", {}, h("strong", {}, item.title), h("small", {}, `${item.filename} · ${size(item.size)}`)),
      admin ? h("td", { "data-label": "მფლობელი" }, item.owner) : null,
      h("td", { "data-label": "ტიპი" }, KINDS[item.kind]),
      h("td", { "data-label": "დამატებულია" }, date(item.created)),
      h("td", { class: "row-actions" },
        OPENS.test(item.filename) ? h("a", { href: path, target: "_blank", rel: "noopener" }, "ნახვა") : null,
        h("a", { href: path + "?download" }, "ჩამოტვირთვა"),
        h("button", { type: "button", class: "link red", onclick: () => remove(item) }, "წაშლა")));
  }

  async function remove(item) {
    if (!await confirmDialog("დოკუმენტის წაშლა", `წაიშალოს „${item.title}“? აღდგენა შეუძლებელია.`, "წაშლა")) return;
    try {
      await api("DELETE", `documents/${item.id}`);
      toast("დოკუმენტი წაიშალა");
    } catch (error) { toast(error.message, true); }
    reload();
  }

  async function reload() {
    try { items = await api("GET", "documents"); draw(); } catch (error) { toast(error.message, true); }
  }

  reload();
  return {
    node: h("section", {}, h("div", { class: "head" },
      h("h1", {}, admin ? "დოკუმენტები" : "ჩემი დოკუმენტები"), search,
      h("button", { type: "button", class: "primary", onclick: () => addDialog(user, reload).catch((e) => toast(e.message, true)) }, "დამატება")),
    empty, table),
    refresh: reload,
  };
}
