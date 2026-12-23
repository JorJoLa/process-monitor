// ROBO: მხიარული პანდა. პასუხები აქვეა ჩაწერილი, მონაცემები არსად იგზავნება.
import { h } from "./common.js";

const PANDA = `<svg viewBox="0 0 120 120" aria-hidden="true">
  <circle class="ink" cx="27" cy="29" r="17"/><circle class="ink" cx="93" cy="29" r="17"/>
  <circle fill="#f2b8c0" cx="27" cy="30" r="8"/><circle fill="#f2b8c0" cx="93" cy="30" r="8"/>
  <ellipse fill="#fff" stroke="#182033" stroke-width="3" cx="60" cy="64" rx="49" ry="44"/>
  <ellipse class="ink" cx="39" cy="61" rx="13" ry="16" transform="rotate(28 39 61)"/>
  <ellipse class="ink" cx="81" cy="61" rx="13" ry="16" transform="rotate(-28 81 61)"/>
  <g class="eyes"><circle fill="#fff" cx="42" cy="59" r="7.5"/><circle fill="#fff" cx="78" cy="59" r="7.5"/>
    <circle class="ink" cx="43" cy="60" r="4.6"/><circle class="ink" cx="77" cy="60" r="4.6"/>
    <circle fill="#fff" cx="44.8" cy="58" r="1.7"/><circle fill="#fff" cx="78.8" cy="58" r="1.7"/></g>
  <ellipse fill="#f7c9cf" cx="25" cy="80" rx="8" ry="5"/><ellipse fill="#f7c9cf" cx="95" cy="80" rx="8" ry="5"/>
  <path class="ink" d="M53 76q7-4 14 0q-1 8-7 8t-7-8z"/>
  <path fill="none" stroke="#182033" stroke-width="3" stroke-linecap="round" d="M60 84v4M49 88q5.500 7 11 0q5.500 7 11 0"/>
</svg>`;

const JOKES = [
  "რატომ არ თამაშობს კომპიუტერი დამალობანას? ყოველთვის პოულობენ: ვენტილატორი ხმაურობს.",
  "ადამიანების 10 ტიპი არსებობს: ვინც ორობითი სისტემა იცის და ვინც არა.",
  "პროგრამისტს ჰკითხეს, ჩაი გინდა თუ ყავაო. „დიახ“, უპასუხა მან.",
  "რატომ უყვარს პანდას Python? იქ ბიბლიოთეკას pandas ჰქვია!",
  "კოდი პირველივე ცდაზე გაეშვა. ახლა ყველანი ვნერვიულობთ.",
];
const FACTS = [
  "Python-ს სახელი გველის კი არა, კომედიური შოუს, „მონტი პაითონის“, პატივსაცემად დაარქვეს.",
  "1947 წელს კომპიუტერ Harvard Mark II-ის რელეში ნამდვილი ჩრჩილი იპოვეს და ჟურნალში ჩააწებეს.",
  "კომპიუტერის პირველი მაუსის კორპუსი ხისგან იყო დამზადებული.",
  "პანდა დღეში 10 საათზე მეტს ბამბუკის ჭამას უთმობს. მეც ასე ვიზამდი, ბრაუზერში რომ ბამბუკი იყოს.",
  "ერთი ბაიტით 256 სხვადასხვა მნიშვნელობა ჩაიწერება.",
];
const MOVES = ["ქვა", "ქაღალდი", "მაკრატელი"]; // ყოველი მომდევნო წინას იგებს
const MENU = ["ხუმრობა", "ფაქტი", "თამაში", "დახმარება"];

const lastPick = new Map();
function pick(list) {
  let index;
  do index = Math.floor(Math.random() * list.length); while (index === lastPick.get(list));
  lastPick.set(list, index);
  return list[index];
}

function help(admin) {
  return admin
    ? "„მომხმარებლებში“ ანგარიშებს მართავთ, „დოკუმენტებში“ ყველას ფაილს ნახავთ, „პროცესში“ კი დამუშავებას უშვებთ. ქვიზის გასაგზავნად გახსენით „მიმოწერა“, აირჩიეთ მომხმარებელი და დააჭირეთ „ქვიზის გაგზავნას“."
    : "CV-ს ან სამოტივაციო წერილს „ჩემს დოკუმენტებში“ დაამატებთ. „მიმოწერაში“ ადმინისტრატორს მისწერთ და ქვიზსაც იქ იპოვით. დამუშავების შედეგს „პროცესში“ ნახავთ.";
}

/** აბრუნებს [პასუხი, შემდეგი ღილაკები]. */
function answer(text, user) {
  const said = text.toLowerCase();
  const has = (...parts) => parts.some((part) => said.includes(part));
  const move = MOVES.findIndex((item) => said.includes(item));
  if (move >= 0) {
    const mine = Math.floor(Math.random() * 3);
    const result = mine === move ? "ფრეა!" : (move - mine + 3) % 3 === 1 ? "თქვენ მოიგეთ! ბამბუკი თქვენია." : "მე მოვიგე! პანდებს სწრაფი თათები გვაქვს.";
    return [`ჩემი სვლა: ${MOVES[mine]}. ${result}`, [...MOVES, "მენიუ"]];
  }
  if (has("თამაშ", "ვითამაშ")) return ["ქვა, ქაღალდი, მაკრატელი! აირჩიეთ:", MOVES];
  if (has("ხუმრ", "ანეკდოტ", "გამაცინ")) return [pick(JOKES), ["კიდევ ხუმრობა", "ფაქტი", "თამაში"]];
  if (has("ფაქტ", "საინტერესო")) return [pick(FACTS), ["კიდევ ფაქტი", "ხუმრობა", "თამაში"]];
  if (has("ქვიზ", "პასუხ")) {
    return user.role === "admin" ? [help(true), MENU]
      : ["ქვიზი „მიმოწერაშია“. პასუხებს ვერ გიკარნახებთ, პანდის პატიოსან სიტყვას გაძლევთ! წარმატებები.", MENU];
  }
  if (has("დახმარ", "როგორ დავამ", "როგორ გავაგ", "სად არის", "cv", "სივი", "დოკუმენტ")) return [help(user.role === "admin"), MENU];
  if (has("როგორ ხარ", "როგორ ბრძანდ")) return ["მშვენივრად! ბამბუკი მაქვს, კოდი მუშაობს. თქვენ?", MENU];
  if (has("ვინ ხარ", "რა გქვია", "რობო", "robo")) return ["მე ROBO ვარ, ამ საიტის პანდა. პატარა პროგრამა ვარ: ვხუმრობ, ვთამაშობ და გზას გაჩვენებთ.", MENU];
  if (has("მადლობ")) return ["არაფრის! თათი დაგიქნიეთ.", MENU];
  if (has("კარგად", "მშვენივრად", "არა მიშავს")) return ["მიხარია! მაშინ ბამბუკით აღვნიშნოთ.", MENU];
  if (has("ნახვამდის")) return ["ნახვამდის! ბამბუკთან დაგელოდებით.", MENU];
  if (has("გამარჯობა", "სალამ", "hello", "მენიუ", "დილა", "საღამო")) return [`გამარჯობა, ${user.name}! რით გაგამხიარულოთ?`, MENU];
  return ["ეს ჯერ არ ვიცი, მხოლოდ პატარა პანდა ვარ. აირჩიეთ, რა ვქნათ:", MENU];
}

function face() {
  const node = h("span", { class: "panda" });
  node.innerHTML = PANDA; // მუდმივი სურათი, მომხმარებლის ტექსტი აქ არ ხვდება
  return node;
}

export function roboWidget(user) {
  const log = h("div", { class: "robo-log", role: "log", "aria-label": "საუბარი ROBO-სთან" });
  const chips = h("div", { class: "chips" });
  const input = h("input", { maxlength: 200, placeholder: "მისწერეთ ROBO-ს", "aria-label": "შეტყობინება ROBO-სთვის" });
  const panel = h("div", { class: "robo-panel", role: "dialog", "aria-label": "ROBO", hidden: true },
    h("header", {}, face(), h("div", {}, h("strong", {}, "ROBO"), h("small", {}, "მხიარული პანდა")),
      h("button", { type: "button", class: "link", onclick: () => toggle(false) }, "დახურვა")),
    log, chips,
    h("form", { onsubmit: (event) => { event.preventDefault(); say(input.value); input.value = ""; } },
      input, h("button", { type: "submit", class: "primary" }, "გაგზავნა")));
  const opener = h("button", { type: "button", class: "robo-button", "aria-label": "ROBO, ჩატბოტი", "aria-expanded": "false", onclick: () => toggle(panel.hidden) }, face());
  let timer;

  function line(text, mine) {
    log.append(h("p", { class: mine ? "mine" : "" }, text));
    log.scrollTop = log.scrollHeight;
  }
  function reply([text, next]) {
    line(text, false);
    chips.replaceChildren(...next.map((item) => h("button", { type: "button", onclick: () => say(item) }, item)));
    log.scrollTop = log.scrollHeight;
  }
  function say(text) {
    if (!text.trim()) return;
    line(text.trim(), true);
    chips.replaceChildren();
    panel.classList.add("thinking");
    clearTimeout(timer);
    timer = setTimeout(() => { panel.classList.remove("thinking"); reply(answer(text, user)); }, 450);
  }
  function toggle(open) {
    panel.hidden = !open;
    opener.setAttribute("aria-expanded", String(open));
    if (open && !log.childElementCount) reply(answer("გამარჯობა", user));
    (open ? input : opener).focus();
  }
  panel.addEventListener("keydown", (event) => { if (event.key === "Escape") toggle(false); });
  return h("aside", { class: "robo" }, panel, opener);
}
