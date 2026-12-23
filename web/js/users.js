// მომხმარებლების მართვა (მხოლოდ ადმინისტრატორი)
import { accountFields, readAccount, resetPassword } from "./auth.js";
import { api, confirmDialog, date, field, formDialog, h, toast } from "./common.js";

const ROLES = { user: "მომხმარებელი", admin: "ადმინისტრატორი" };

export function usersPage(me, openChat) {
  const list = h("tbody");

  function row(user) {
    return h("tr", {},
      h("td", {}, h("strong", {}, h("i", { class: user.online ? "dot on" : "dot", title: user.online ? "ონლაინ" : "ოფლაინ" }), user.name),
        h("small", {}, user.username)),
      h("td", { "data-label": "როლი" }, ROLES[user.role]),
      h("td", { "data-label": "დოკუმენტები" }, String(user.documents)),
      h("td", { "data-label": "დარეგისტრირდა" }, date(user.created)),
      h("td", { class: "row-actions" }, user.id === me.id ? "თქვენ" : [
        user.role === "user" ? h("button", { type: "button", class: "link", onclick: () => openChat(user.id) }, "მიწერა") : null,
        h("button", { type: "button", class: "link", onclick: () => resetPassword(user) }, "პაროლი"),
        h("button", { type: "button", class: "link red", onclick: () => remove(user) }, "წაშლა"),
      ]));
  }

  async function remove(user) {
    const sure = await confirmDialog("მომხმარებლის წაშლა",
      `წაიშალოს ${user.name}? მასთან ერთად წაიშლება მისი დოკუმენტები (${user.documents}) და მიმოწერა. აღდგენა შეუძლებელია.`, "წაშლა");
    if (!sure) return;
    try {
      await api("DELETE", `users/${user.id}`);
      toast("მომხმარებელი წაიშალა");
    } catch (error) { toast(error.message, true); }
    reload();
  }

  function add() {
    const role = h("select", { name: "role" },
      Object.entries(ROLES).map(([value, label]) => h("option", { value }, label)));
    formDialog("მომხმარებლის დამატება", [...accountFields(), field("როლი", role)], "დამატება", async (node) => {
      await api("POST", "users", readAccount(node));
      toast("მომხმარებელი დაემატა");
      reload();
    });
  }

  async function reload() {
    try { list.replaceChildren(...(await api("GET", "users")).map(row)); } catch (error) { toast(error.message, true); }
  }

  reload();
  return {
    node: h("section", {}, h("div", { class: "head" }, h("h1", {}, "მომხმარებლები"),
      h("button", { type: "button", class: "primary", onclick: add }, "დამატება")),
    h("table", {}, h("thead", {}, h("tr", {}, ["სახელი", "როლი", "დოკუმენტები", "დარეგისტრირდა", ""]
      .map((name) => h("th", {}, name)))), list)),
    refresh: reload,
  };
}
