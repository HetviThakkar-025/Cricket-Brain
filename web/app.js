// Sends the question to POST /ask and shows the reply.
// All text is added with textContent, never as HTML, so nothing in a question
// or a reply can run as code on the page.

const form = document.getElementById("ask-form");
const input = document.getElementById("question");
const answerBox = document.getElementById("answer");

const OPTIONS_SHOWN_FIRST = 8;
const SLOW_AFTER_MS = 8000;
const TOO_FAST = "Too many questions in a short time. Please try again in a minute.";
const SERVICE_PROBLEM = "The service is busy or not available right now. Please try again in a minute.";

function makeElement(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// "total_runs" becomes "Total runs".
function readableColumn(name) {
  const words = name.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function readableValue(value) {
  if (value === null) return "–";
  if (value === true) return "Yes";
  if (value === false) return "No";
  return String(value);
}

// The most decimals any number in a column has, so that 5.9 is shown as 5.90 next to 5.25.
function countDecimals(values) {
  const counts = values.map((value) => {
    const decimals = typeof value === "number" ? String(value).split(".")[1] : "";
    return decimals ? decimals.length : 0;
  });
  return Math.max(0, ...counts);
}

function setBusy(isBusy) {
  for (const button of document.querySelectorAll("button")) button.disabled = isBusy;
  input.readOnly = isBusy;
  answerBox.setAttribute("aria-busy", String(isBusy));
}

// Empties the answer box and repeats the question at its top.
function startAnswer(question) {
  answerBox.replaceChildren(makeElement("p", "asked", question));
  answerBox.hidden = false;
}

function showLoading(question) {
  startAnswer(question);
  const message = makeElement("p", "message", "Writing the query and checking the scorebook…");
  answerBox.append(message, makeElement("div", "rolling"));
  answerBox.scrollIntoView({ block: "nearest" });  // on a phone it can be below the screen
  return setTimeout(() => {
    message.textContent = "Still working. The language model is slow right now…";
  }, SLOW_AFTER_MS);
}

function showMessage(question, text) {
  startAnswer(question);
  answerBox.append(makeElement("p", "message", text));
}

// Our own limit sends a message. The Vercel Firewall also answers 429, without one.
async function readLimitMessage(response) {
  try {
    const reply = await response.json();
    return reply.message || TOO_FAST;
  } catch {
    return TOO_FAST;
  }
}

async function ask(question, choices) {
  setBusy(true);
  const slowTimer = showLoading(question);
  try {
    const response = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, choices }),
    });
    if (response.ok) {
      showReply(question, choices, await response.json());
    } else if (response.status === 429) {
      showMessage(question, await readLimitMessage(response));
    } else if (response.status === 422) {
      showMessage(question, "Please type a question of up to 300 characters.");
    } else {
      showMessage(question, SERVICE_PROBLEM);
    }
  } catch (error) {
    console.error(error);
    showMessage(question, "Could not get an answer. Check your connection and try again.");
  } finally {
    clearTimeout(slowTimer);
    setBusy(false);
  }
}

function showReply(question, choices, reply) {
  startAnswer(question);
  if (reply.status === "needs_choice") {
    showChoices(question, choices, reply.unclear_names);
    return;
  }
  if (reply.story) {
    showStory(reply);
  } else if (reply.status === "answered") {
    answerBox.append(makeResult(reply.columns, reply.rows));
  } else {
    answerBox.append(makeElement("p", "message", reply.message || "No matching data."));
  }
  if (reply.was_cut) {
    answerBox.append(makeElement("p", "model", `Only the first ${reply.rows.length} rows are shown.`));
  }
  showNotes(reply.notes);
  if (reply.sql) showQuery(reply);
}

// The short answer, with the text it is based on closed underneath.
function showStory(reply) {
  answerBox.append(makeElement("p", "story", reply.story));
  const details = makeElement("details");
  details.append(makeElement("summary", "", "Show the source text"));
  for (const source of reply.sources) {
    details.append(makeElement("p", "source-title", source.title));
    details.append(makeElement("p", "source-text", source.text));
  }
  answerBox.append(details);
}

// One single value is shown large; anything else becomes a table.
function makeResult(columns, rows) {
  if (rows.length === 1 && columns.length === 1) {
    const result = makeElement("div");
    result.append(makeElement("p", "big-number", readableValue(rows[0][0])));
    result.append(makeElement("p", "big-label", readableColumn(columns[0])));
    return result;
  }
  return makeTable(columns, rows);
}

function makeTable(columns, rows) {
  const isNumber = columns.map((_, i) => rows.some((row) => typeof row[i] === "number"));
  const decimals = columns.map((_, i) => countDecimals(rows.map((row) => row[i])));
  const table = makeElement("table");

  const headRow = table.createTHead().insertRow();
  columns.forEach((column, i) => {
    const cell = makeElement("th", isNumber[i] ? "number" : "", readableColumn(column));
    cell.scope = "col";
    headRow.append(cell);
  });

  const body = table.createTBody();
  for (const row of rows) {
    const tableRow = body.insertRow();
    row.forEach((value, i) => {
      const text = typeof value === "number" ? value.toFixed(decimals[i]) : readableValue(value);
      tableRow.append(makeElement("td", isNumber[i] ? "number" : "", text));
    });
  }

  const scroll = makeElement("div", "table-scroll");
  scroll.append(table);
  return scroll;
}

function showNotes(notes) {
  if (notes.length === 0) return;
  const list = makeElement("ul", "notes");
  for (const note of notes) list.append(makeElement("li", "", note));
  answerBox.append(list);
}

function showQuery(reply) {
  const details = makeElement("details");
  details.append(makeElement("summary", "", "Show SQL"));
  details.append(makeElement("pre", "", reply.sql));
  details.append(makeElement("p", "model", `Query written by ${reply.model}. Tries: ${reply.attempts}.`));
  answerBox.append(details);
}

// One group of buttons per unclear name. When every name has a choice, the
// question is sent again together with the choices.
function showChoices(question, earlierChoices, unclearNames) {
  const choices = { ...earlierChoices };
  const stillOpen = new Set(unclearNames.map((name) => name.typed));

  for (const name of unclearNames) {
    answerBox.append(makeElement("p", "choice-title", `Which ${name.typed} do you mean?`));
    const group = makeElement("div", "choices");
    const buttons = name.options.map((option) => makeOptionButton(option));

    buttons.forEach((button, i) => {
      button.hidden = i >= OPTIONS_SHOWN_FIRST;
      button.addEventListener("click", () => {
        for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
        choices[name.typed] = name.options[i].key;
        stillOpen.delete(name.typed);
        if (stillOpen.size === 0) ask(question, choices);
      });
    });
    group.append(...buttons);
    answerBox.append(group);

    if (buttons.length > OPTIONS_SHOWN_FIRST) {
      const showAll = makeElement("button", "show-all", `Show all ${buttons.length}`);
      showAll.type = "button";
      showAll.addEventListener("click", () => {
        for (const button of buttons) button.hidden = false;
        showAll.remove();
      });
      answerBox.append(showAll);
    }
  }
}

function makeOptionButton(option) {
  const button = makeElement("button", "", option.name);
  button.type = "button";
  const details = [...option.also_known_as];
  if (option.matches !== null) details.push(option.matches === 1 ? "1 match" : `${option.matches} matches`);
  button.append(makeElement("small", "", details.join(", ")));
  return button;
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (question) ask(question, {});
});

for (const button of document.querySelectorAll("#examples button")) {
  button.addEventListener("click", () => {
    input.value = button.textContent;
    ask(button.textContent, {});
  });
}
