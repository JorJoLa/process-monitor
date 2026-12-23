// ქვიზი: თემის არჩევა (ადმინისტრატორი), შევსება (მომხმარებელი), პასუხების ნახვა
import { api, dialog, form, formDialog, h, toast } from "./common.js";

const drafts = new Map(); // დახურული ფანჯრის მონიშნული პასუხები

export async function sendQuizDialog(thread, name, done) {
  const topics = await api("GET", "topics");
  formDialog(`ქვიზის გაგზავნა: ${name}`, h("fieldset", { class: "choices" },
    h("legend", {}, "აირჩიეთ თემა"),
    topics.map((topic) => h("label", {}, h("input", { type: "radio", name: "topic", value: topic.id }),
      h("span", {}, topic.title, h("small", {}, ` ${topic.total} კითხვა`))))),
  "გაგზავნა", async (node) => {
    await api("POST", "quizzes", { thread, topic: new FormData(node).get("topic") });
    toast("ქვიზი გაიგზავნა");
    done();
  });
}

export async function openQuiz(id, done) {
  const quiz = await api("GET", `quizzes/${id}`);
  if (quiz.score !== null) { review(quiz); return; }
  const draft = drafts.get(id) ?? {};
  drafts.set(id, draft);
  const count = h("strong", {});
  const showCount = () => { count.textContent = `${Object.keys(draft).length}/${quiz.total}`; };

  const questions = quiz.questions.map((question, i) => h("fieldset", { class: "choices question" },
    h("legend", {}, `${i + 1}. ${question.text}`),
    question.options.map((option, value) => h("label", {},
      h("input", {
        type: "radio", name: `q${i}`, required: true, checked: draft[i] === value,
        onchange: (event) => {
          draft[i] = value;
          event.target.closest("fieldset").classList.remove("missing");
          showCount();
        },
      }), h("span", {}, option)))));
  showCount();

  const box = dialog(quiz.title, form([
    h("p", { class: "note" }, "ყველა კითხვაზე პასუხი სავალდებულოა. ქვიზი მხოლოდ ერთხელ იგზავნება. შევსებულია: ", count),
    ...questions,
  ], [
    h("button", { type: "button", onclick: () => box.close() }, "მოგვიანებით"),
    h("button", { type: "submit", class: "primary" }, "დასრულება"),
  ], async () => {
    questions.forEach((node, i) => node.classList.toggle("missing", !(i in draft)));
    const missing = questions.filter((node, i) => !(i in draft));
    if (missing.length) {
      missing[0].scrollIntoView({ block: "center" });
      missing[0].querySelector("input").focus({ preventScroll: true });
      throw new Error(`უპასუხოდ დარჩა ${missing.length} კითხვა`);
    }
    const result = await api("POST", `quizzes/${id}`, { answers: quiz.questions.map((_, i) => draft[i]) });
    drafts.delete(id);
    box.close();
    done();
    dialog("ქვიზი დასრულდა", h("div", { class: "result" }, h("p", { class: "percent" }, `${result.score}/${result.total}`),
      h("p", {}, "შედეგი ადმინისტრატორსაც გაეგზავნა."), closeButton()));
  }));
  box.classList.add("wide");
}

const closeButton = () => h("div", { class: "actions" }, h("button", {
  type: "button", class: "primary", onclick: (event) => event.target.closest("dialog").close(),
}, "დახურვა"));

/** ადმინისტრატორი ხედავს მომხმარებლის პასუხებსა და სწორ ვარიანტებს. */
function review(quiz) {
  const box = dialog(`${quiz.title}: ${quiz.score}/${quiz.total}`, h("div", {},
    quiz.questions.map((question, i) => h("div", { class: "answer" },
      h("strong", {}, `${i + 1}. ${question.text}`),
      question.options.map((option, value) => {
        const chosen = quiz.answers[i] === value;
        const right = question.correct === value;
        return h("p", { class: right ? "right" : chosen ? "wrong" : "" }, option,
          chosen ? h("small", {}, right ? " არჩეულია, სწორია" : " არჩეულია") : right ? h("small", {}, " სწორი პასუხი") : null);
      }))), closeButton()));
  box.classList.add("wide");
}

/** ბარათი მიმოწერაში. */
export function quizCard(message, admin, refresh) {
  const status = h("small", {});
  const button = h("button", { type: "button" });
  button.addEventListener("click", () => openQuiz(message.quiz_id, refresh).catch((e) => toast(e.message, true)));
  const node = h("div", { class: "quiz-card" }, h("strong", {}, message.body), status, button);
  return {
    node,
    update(quiz) {
      const done = quiz.score !== null;
      status.textContent = done ? `შედეგი: ${quiz.score}/${quiz.total}`
        : `${quiz.total} კითხვა · სავალდებულო${admin ? " · ელოდება პასუხს" : ""}`;
      button.textContent = admin ? "პასუხების ნახვა" : "შევსება";
      button.className = done ? "" : "primary";
      button.hidden = admin ? !done : done;
    },
  };
}
