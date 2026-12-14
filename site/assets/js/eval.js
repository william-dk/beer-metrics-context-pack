// Screen 4: the AI eval from data/synthetic_eval_results.json
// (eval/results/scores.csv, summary.md, answers.csv, grading_sheet.csv, raw/).

import { $, el, fill, fmt, spell, statusIcon } from "./util.js";

const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** [1, 2, 3] -> "1–3"; [1, 3] -> "1 and 3" */
function numberRange(nums) {
  if (nums.length > 2 && nums.every((n, i) => i === 0 || n === nums[i - 1] + 1)) return `${nums[0]}–${nums.at(-1)}`;
  return fmt.list(nums);
}

export function renderEval(E, ctx) {
  const conditions = E.conditions;
  const questions = new Map(E.questions.map((q) => [q.id, q]));
  const featuredIds = new Set(E.featured.map((f) => f.question_id));
  const hand = E.criteria.filter((c) => c.scored_by === "hand");
  const automatic = E.criteria.filter((c) => c.scored_by !== "hand");
  const graderName = E.grader.split(/\s+as\s+/)[0];
  const condLabel = (c) => `${c.id}. ${c.label}`;

  // ------------------------------------------------------------- intro

  $("#eval-intro").append(
    `One model (`, el("code", {}, E.model), `) answered ${spell(E.question_count)} ambiguous questions about the synthetic data `,
    `with ${spell(conditions.length)} different contexts, from bare table and column names up to the glossary and the ontology, `,
    `${spell(E.runs)} runs each, and wrote SQL that was run against the database. `,
    // summary.md opens with "On 12 ambiguous questions, ..."; the sentence before says so already.
    cap(E.headline.replace(/^On \d+ [^,]*questions,\s*/i, "")));

  const note = $("#grading-note");
  note.classList.toggle("reviewed", !E.review_pending);
  note.append(
    statusIcon(E.review_pending ? "pending" : "pass"),
    el("p", {},
      el("strong", {}, E.review_pending ? "First-pass grades. " : "Reviewed grades. "),
      `Illustrative, not a benchmark: ${spell(E.question_count)} questions written by the author, one model, synthetic data. `,
      E.review_pending
        ? `Criteria ${numberRange(hand.map((c) => c.number))} are a blind first pass by ${graderName}, from a sheet that hides the context, until the author has reviewed them. `
        : `Criteria ${numberRange(hand.map((c) => c.number))} were graded by hand by ${graderName}. `,
      automatic.length
        ? `Criterion ${numberRange(automatic.map((c) => c.number))} is scored automatically by ${automatic[0].scored_by.replace(/\s*check$/, "")}, which compares the SQL result with the governed values.`
        : ""));

  // ------------------------------------------------------- score table

  const meters = $("#eval-meters");
  meters.append(
    el("h3", {}, "Score by context"),
    el("p", { class: "muted small", style: { margin: "4px 0 8px" } },
      `Points out of ${E.max_total}: ${E.question_count} questions × ${E.max_per_question} criteria. `,
      `Each criterion keeps the majority of the ${spell(E.runs)} runs.`));
  for (const c of conditions) {
    meters.append(el("div", { class: "meter-row" },
      el("div", { class: "meter-name" }, condLabel(c), el("small", {}, `prompt of about ${fmt.int(c.prompt_tokens.about)} tokens`)),
      el("div", { class: "meter-track", "aria-hidden": "true" }, el("div", { class: "meter-fill", style: { width: `${(100 * c.total) / E.max_total}%` } })),
      el("div", { class: "meter-figure" }, el("b", {}, String(c.total)), ` / ${E.max_total}`)));
  }
  const scoreTable = el("table", { class: "data score-table" },
    el("caption", { class: "sr-only" }, "Questions passing each criterion, by context"),
    el("thead", {}, el("tr", {}, el("th", { scope: "col" }, `Criterion (questions passing, of ${E.question_count})`),
      conditions.map((c) => el("th", { class: "num", scope: "col" }, condLabel(c))))),
    el("tbody", {},
      E.criteria.map((cr) => el("tr", {},
        el("td", { class: "crit" }, el("b", {}, `${cr.number}. ${cr.name}`), el("span", { class: "muted small" }, ` ${cr.rule}`),
          cr.scored_by === "hand" ? null : el("span", { class: "muted small" }, ` (${cr.scored_by})`)),
        conditions.map((c) => el("td", { class: "num" }, String(c.criteria[cr.id]))))),
      el("tr", { class: "total" }, el("td", {}, el("b", {}, `Total, of ${E.max_total}`)),
        conditions.map((c) => el("td", { class: "num" }, el("b", {}, String(c.total)))))));
  meters.append(el("div", { class: "table-scroll score-scroll" }, scoreTable));

  // --------------------------------------------------- answers compared

  const compare = $("#eval-compare");
  const pair = E.featured_default_pair;
  const state = {
    question: E.featured[0].question_id,
    sides: [{ cond: pair[0], run: 1 }, { cond: pair[1], run: 1 }],
  };
  const tabs = el("div", { class: "tabs", role: "tablist", "aria-label": "Questions with answers shown" });
  const panel = el("div", { role: "tabpanel", id: "eval-answer-panel" });
  compare.append(
    el("h3", {}, "Answers side by side"),
    el("p", { class: "muted small", style: { margin: "4px 0 10px" } },
      `${cap(spell(E.featured.length))} of the ${spell(E.question_count)} questions, with each run's reply, SQL, result and grades. `,
      "Pick a context on each side; the left starts with table and column names only, the right with the glossary added."),
    tabs, panel);
  for (const f of E.featured) {
    const q = questions.get(f.question_id);
    const tab = el("button", { class: "tab", type: "button", role: "tab", id: `eval-tab-${q.id}`, "aria-controls": "eval-answer-panel" },
      el("span", { class: "cq-id" }, q.id), " ", q.question);
    tab.addEventListener("click", () => { state.question = q.id; draw(); });
    tabs.append(tab);
  }
  tabs.addEventListener("keydown", (event) => {
    const list = [...tabs.children];
    const i = list.indexOf(document.activeElement);
    if (i < 0) return;
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    const next = list[(i + step + list.length) % list.length];
    next.focus();
    next.click();
    event.preventDefault();
  });

  function draw() {
    for (const tab of tabs.children) {
      const on = tab.id === `eval-tab-${state.question}`;
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
    }
    panel.setAttribute("aria-labelledby", `eval-tab-${state.question}`);
    const q = questions.get(state.question);
    const f = E.featured.find((x) => x.question_id === state.question);
    fill(panel, 
      el("p", { class: "q-text" }, `“${q.question}”`),
      el("div", { class: "q-meta" },
        el("div", {}, el("h4", {}, "Why it is ambiguous"), el("p", {}, q.ambiguity)),
        el("div", {}, el("h4", {}, "Governed answer"), el("p", {}, q.governed_answer))),
      el("div", { class: "answers" }, side(0, q, f), side(1, q, f)));
  }

  function side(index, q, f) {
    const s = state.sides[index];
    const cond = conditions.find((c) => c.id === s.cond);
    const runs = f.answers[String(s.cond)] || [];
    const a = runs.find((r) => r.run === s.run) || runs[0];
    const select = el("select", { "aria-label": `Context for the ${index ? "right" : "left"} answer` },
      conditions.map((c) => el("option", { value: String(c.id), selected: c.id === s.cond }, condLabel(c))));
    select.addEventListener("change", () => { s.cond = Number(select.value); draw(); panel.querySelectorAll("select")[index].focus(); });
    const runButtons = el("span", { class: "runs", role: "group", "aria-label": "Run" }, "Run",
      runs.map((r) => {
        const b = el("button", { type: "button", "aria-pressed": String(r.run === a?.run), "aria-label": `Run ${r.run}` }, String(r.run));
        b.addEventListener("click", () => { s.run = r.run; draw(); panel.querySelectorAll(".runs")[index].querySelector(`[aria-label="Run ${r.run}"]`).focus(); });
        return b;
      }));
    if (!a) return el("div", { class: "answer" }, el("div", { class: "answer-top" }, select), el("p", { class: "muted" }, "No answer recorded."));
    const score = q.scores[String(s.cond)];
    return el("div", { class: "answer" },
      el("div", { class: "answer-top" }, select, runButtons),
      el("div", { class: "answer-size" },
        `Prompt of about ${fmt.int(cond.prompt_tokens.about)} tokens · ${fmt.int(a.output_tokens)} output tokens · answer `, el("code", {}, a.answer_id)),
      el("div", { class: "grades", "aria-label": "Grades for this run" }, E.criteria.map((cr) => {
        const ok = a.grades[cr.id] === 1;
        return el("span", { class: "grade", title: cr.rule }, statusIcon(ok ? "pass" : "fail"), `${cr.name}: ${ok ? "pass" : "fail"}`);
      })),
      el("div", {}, el("h4", {}, "Reply"), el("p", { class: "reply" }, a.reply)),
      el("div", {}, el("h4", {}, "What its SQL returned"),
        a.result_preview
          ? el("pre", { class: "result" }, a.result_preview)
          : el("p", { class: "muted small" }, a.sql_error || "The query returned no rows.")),
      el("details", { class: "inline" }, el("summary", {}, "The SQL it wrote"), el("pre", { class: "code" }, a.sql || "(no SQL)")),
      a.grader_notes ? el("p", { class: "small muted", style: { margin: 0 } }, el("strong", {}, "Grader's note: "), a.grader_notes) : null,
      el("div", { class: "majority" }, `Majority of the ${spell(runs.length)} runs: `, el("b", {}, `${score.total} of ${E.max_per_question}`), " criteria"));
  }
  draw();

  // -------------------------------------------------------- heat table

  const heat = $("#eval-heat");
  heat.append(
    el("h3", {}, "Every question, every context"),
    el("p", { class: "muted small", style: { margin: "4px 0 10px" } },
      `Criteria passed, out of ${E.max_per_question}, after the majority of the ${spell(E.runs)} runs. `,
      "Questions underlined have their answers above."));
  const levels = Array.from({ length: E.max_per_question + 1 }, (_, i) => i);
  const table = el("table", { class: "heat" },
    el("caption", { class: "sr-only" }, "Criteria passed per question and context"),
    el("thead", {}, el("tr", {}, el("th", { scope: "col" }, "Question"), el("th", { scope: "col" }, "Tests"),
      conditions.map((c) => el("th", { class: "cond", scope: "col" }, condLabel(c))))));
  const body = el("tbody");
  for (const q of E.questions) {
    const text = featuredIds.has(q.id)
      ? el("button", { class: "linklike", type: "button", onclick: () => {
        state.question = q.id; draw();
        compare.scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "start" });
      } }, q.question)
      : q.question;
    body.append(el("tr", {},
      el("td", { class: "q" }, el("span", { class: "qid" }, q.id), text),
      el("td", { class: "cat" }, q.category_label),
      conditions.map((c) => {
        const s = q.scores[String(c.id)];
        const detail = E.criteria.map((cr) => `${cr.name} ${s[cr.id] ? "pass" : "fail"}`).join(", ");
        return el("td", { class: `cell l${s.total}`, title: `${q.id}, context ${c.id}: ${detail}`, "aria-label": `${s.total} of ${E.max_per_question}: ${detail}` }, String(s.total));
      })));
  }
  body.append(el("tr", { class: "total" }, el("td", { colspan: 2 }, `Total, of ${E.max_total}`),
    conditions.map((c) => el("td", { class: "cell" }, String(c.total)))));
  table.append(body);
  heat.append(el("div", { style: { overflowX: "auto" } }, table),
    el("div", { class: "scale-legend", "aria-hidden": "true" }, "Criteria passed:",
      levels.map((v) => el("span", { class: `cellkey l${v}` }, String(v)))));

  // --------------------------------------------------------------- notes

  const notes = $("#eval-notes");
  for (const n of E.notes) notes.append(el("li", {}, n));
}
