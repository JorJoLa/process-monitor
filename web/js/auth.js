// შესვლა და რეგისტრაცია როლის არჩევით
import { api, field, form, formDialog, h, toast } from "./common.js";

const input = (name, props = {}) => h("input", { name, required: true, ...props });

export function accountFields() {
  return [
    field("სახელი და გვარი", input("name", { autocomplete: "name", maxlength: 80 })),
    field("მომხმარებლის სახელი", input("username", { autocomplete: "username", maxlength: 30, autocapitalize: "none" }),
      "ლათინური ასოები და ციფრები, მინიმუმ 3"),
    ...passwordFields("პაროლი"),
  ];
}

function passwordFields(label) {
  return [
    field(label, input("password", { type: "password", autocomplete: "new-password", maxlength: 128 }), "მინიმუმ 8 სიმბოლო"),
    field("გაიმეორეთ პაროლი", input("repeat", { type: "password", autocomplete: "new-password", maxlength: 128 })),
  ];
}

/** კითხულობს ფორმას და ამოწმებს, რომ ორივე პაროლი ერთნაირია. */
export function readAccount(node) {
  const data = Object.fromEntries(new FormData(node));
  if ("repeat" in data && data.password !== data.repeat) throw new Error("პაროლები არ ემთხვევა");
  delete data.repeat;
  return data;
}

function roleChoice() {
  const option = (value, label, checked) => h("label", {},
    h("input", { type: "radio", name: "role", value, checked }), h("span", {}, label));
  return h("fieldset", { class: "roles" }, h("legend", {}, "როგორ გსურთ რეგისტრაცია?"),
    h("div", {}, option("user", "მომხმარებელი", true), option("admin", "ადმინისტრატორი")));
}

export function authPage(enter) {
  const card = h("main", { class: "card" });
  const show = (title, children, action, path, link) => {
    card.replaceChildren(
      h("h1", {}, title),
      form(children, h("button", { type: "submit", class: "primary wide" }, action),
        async (node) => enter((await api("POST", path, readAccount(node))).user)),
      link);
    card.querySelector("input:not([type=radio])").focus();
  };
  const swap = (question, action, next) => h("p", { class: "swap" }, question + " ",
    h("button", { type: "button", class: "link", onclick: next }, action));

  const login = () => show("შესვლა", [
    field("მომხმარებლის სახელი", input("username", { autocomplete: "username", autocapitalize: "none" })),
    field("პაროლი", input("password", { type: "password", autocomplete: "current-password" })),
  ], "შესვლა", "login", swap("არ გაქვთ ანგარიში?", "რეგისტრაცია", register));
  const register = () => show("რეგისტრაცია", [roleChoice(), ...accountFields()], "რეგისტრაცია", "register",
    swap("უკვე გაქვთ ანგარიში?", "შესვლა", login));

  login();
  return h("div", { class: "auth" }, card);
}

export function changePassword() {
  formDialog("პაროლის შეცვლა", [
    field("მიმდინარე პაროლი", input("old", { type: "password", autocomplete: "current-password" })),
    ...passwordFields("ახალი პაროლი"),
  ], "შეცვლა", async (node) => {
    await api("POST", "password", readAccount(node));
    toast("პაროლი შეიცვალა");
  });
}

export function resetPassword(user) {
  formDialog(`ახალი პაროლი: ${user.name}`, passwordFields("ახალი პაროლი"), "შენახვა", async (node) => {
    await api("POST", `users/${user.id}/password`, readAccount(node));
    toast("პაროლი შეიცვალა");
  });
}
