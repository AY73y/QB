#!/usr/bin/env python3
import argparse
import json
import re
from pathlib import Path
from typing import List, Optional

from bs4 import BeautifulSoup

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def read_file(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def extract_lesson_title(soup: BeautifulSoup, fallback: str) -> str:
    title_tag = soup.find("title")
    if title_tag and title_tag.get_text(strip=True):
        return title_tag.get_text(strip=True)
    header = soup.select_one("h1, h2, header h1, header h2")
    if header and header.get_text(strip=True):
        return header.get_text(strip=True)
    return fallback


def find_questions_container(soup: BeautifulSoup) -> Optional[BeautifulSoup]:
    container = soup.find(id="questions")
    if container:
        return container
    assessment = soup.select_one(".assessment_results")
    if assessment:
        return assessment
    return None


def html_inner(element: BeautifulSoup) -> str:
    return "".join(str(child) for child in element.contents).strip()


def normalize_choice_text(element: BeautifulSoup) -> str:
    clone = BeautifulSoup(str(element), "lxml")
    for tag in clone.find_all(["input", "label", "span"], class_=re.compile("answer_group|input")):
        tag.decompose()
    text = clone.get_text(" ", strip=True)
    return text


def detect_direction(text: str) -> str:
    return "rtl" if ARABIC_RE.search(text) else "ltr"


def extract_choices(question_block: BeautifulSoup) -> List[dict]:
    choices = []
    candidates = question_block.select(
        ".answers .answer, .answers .answer_text, .answers .answer_label, .answers li, .answer"
    )
    seen = set()
    for candidate in candidates:
        html = html_inner(candidate)
        text = normalize_choice_text(candidate)
        if not text or text in seen:
            continue
        seen.add(text)
        classes = " ".join(candidate.get("class", []))
        is_correct = "correct" in classes or "right" in classes
        choices.append({
            "choice_html": html,
            "choice_text": text,
            "is_correct": is_correct,
        })
    return choices


def extract_correct_answer(question_block: BeautifulSoup, choices: List[dict]) -> str:
    correct_nodes = question_block.select(".correct_answer, .correct_answer_text, .answer.correct, .answer.correct_answer")
    texts = []
    for node in correct_nodes:
        text = node.get_text(" ", strip=True)
        if text:
            texts.append(text)
    if texts:
        return " | ".join(dict.fromkeys(texts))

    for choice in choices:
        if choice["is_correct"]:
            return choice["choice_text"]
    return ""


def mark_correct_choices(choices: List[dict], correct_answer_text: str) -> None:
    if not correct_answer_text:
        return
    normalized = correct_answer_text.lower()
    for choice in choices:
        if choice["choice_text"].lower() in normalized:
            choice["is_correct"] = True


def extract_question_text(question_block: BeautifulSoup) -> str:
    question_text = question_block.select_one(".question_text")
    if question_text:
        return html_inner(question_text)
    prompt = question_block.select_one(".prompt, .question_prompt")
    if prompt:
        return html_inner(prompt)
    return ""


def extract_question_number(question_block: BeautifulSoup) -> str:
    number_node = question_block.select_one(".question_name, .question_number")
    if number_node:
        return number_node.get_text(" ", strip=True)
    return ""


def infer_question_type(choices: List[dict]) -> str:
    if len(choices) == 2:
        joined = " ".join(choice["choice_text"] for choice in choices)
        if re.search(r"true|false|صح|خطأ", joined, re.IGNORECASE):
            return "true_false"
    if len(choices) >= 3:
        return "multiple_choice"
    return "other"


def extract_explanation(question_block: BeautifulSoup) -> str:
    explanation = question_block.select_one(".question_feedback, .question_correct, .answer_comment")
    if explanation:
        return explanation.get_text(" ", strip=True)
    return ""


def extract_questions(html: str, lesson: str) -> List[dict]:
    soup = BeautifulSoup(html, "lxml")
    container = find_questions_container(soup)
    if not container:
        return []
    question_blocks = container.select(".display_question")
    questions = []
    for block in question_blocks:
        question_html = extract_question_text(block)
        if not question_html:
            continue
        question_text = BeautifulSoup(question_html, "lxml").get_text(" ", strip=True)
        choices = extract_choices(block)
        correct_answer_text = extract_correct_answer(block, choices)
        mark_correct_choices(choices, correct_answer_text)
        explanation = extract_explanation(block)
        direction = detect_direction(question_text)
        question_number = extract_question_number(block)
        question_type = infer_question_type(choices)
        questions.append({
            "lesson": lesson,
            "question_html": question_html,
            "question_text": question_text,
            "question_number": question_number,
            "question_type": question_type,
            "choices": choices,
            "correct_answer_text": correct_answer_text,
            "explanation": explanation,
            "dir": direction,
        })
    return questions


HTML_TEMPLATE = """<!doctype html>
<html lang=\"en\">
<head>
<meta charset=\"utf-8\" />
<title>Question Bank</title>
<style>
  :root {
    --bg: #f6f7fb;
    --card: #ffffff;
    --text: #202124;
    --muted: #5f6368;
    --accent: #1a73e8;
    --correct: #e6f4ea;
  }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Arial, "Noto Sans Arabic", "Noto Sans", sans-serif;
    background: var(--bg);
    color: var(--text);
  }
  header {
    position: sticky;
    top: 0;
    background: #fff;
    box-shadow: 0 1px 2px rgba(0,0,0,0.08);
    padding: 12px 20px;
    z-index: 10;
  }
  .controls {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    align-items: center;
  }
  .controls input[type="search"],
  .controls select,
  .controls input[type="number"] {
    padding: 8px 10px;
    border: 1px solid #dfe1e5;
    border-radius: 6px;
    font-size: 14px;
  }
  .controls label {
    font-size: 14px;
    color: var(--muted);
    display: flex;
    gap: 6px;
    align-items: center;
  }
  .controls button {
    padding: 8px 12px;
    border: none;
    border-radius: 6px;
    cursor: pointer;
    background: var(--accent);
    color: white;
    font-size: 14px;
  }
  .controls button.secondary {
    background: #e8f0fe;
    color: var(--accent);
  }
  main {
    padding: 20px;
    max-width: 1100px;
    margin: 0 auto;
  }
  .summary {
    color: var(--muted);
    margin-bottom: 16px;
  }
  .question-card {
    background: var(--card);
    border-radius: 10px;
    padding: 16px 18px;
    margin-bottom: 16px;
    box-shadow: 0 1px 2px rgba(0,0,0,0.05);
  }
  .question-header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 10px;
    gap: 12px;
  }
  .question-meta {
    font-size: 13px;
    color: var(--muted);
  }
  .question-text {
    font-size: 16px;
    margin-bottom: 12px;
  }
  .choices {
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .choices li {
    padding: 8px 10px;
    border-radius: 6px;
    margin-bottom: 6px;
    border: 1px solid #eceff1;
  }
  .choices li.correct {
    background: var(--correct);
    border-color: #b7dfc6;
  }
  .correct-answer,
  .explanation {
    margin-top: 8px;
    font-size: 14px;
    color: var(--muted);
  }
  .hidden {
    display: none !important;
  }
  @media print {
    header {
      display: none;
    }
    body {
      background: white;
    }
    .question-card {
      box-shadow: none;
      border: 1px solid #ddd;
      page-break-inside: avoid;
    }
    body.print-questions-only .correct-answer,
    body.print-questions-only .explanation,
    body.print-questions-only .choices li.correct {
      display: none !important;
    }
  }
</style>
</head>
<body>
<header>
  <div class=\"controls\">
    <strong>Question Bank</strong>
    <select id=\"lessonFilter\"></select>
    <select id=\"typeFilter\">
      <option value=\"all\">All Types</option>
      <option value=\"multiple_choice\">Multiple Choice</option>
      <option value=\"true_false\">True/False</option>
      <option value=\"other\">Other</option>
    </select>
    <input id=\"searchInput\" type=\"search\" placeholder=\"Search questions...\" />
    <label><input id=\"toggleAnswers\" type=\"checkbox\" checked /> Show answers</label>
    <input id=\"randomCount\" type=\"number\" min=\"1\" value=\"10\" />
    <button id=\"randomBtn\" class=\"secondary\">Random Quiz</button>
    <button id=\"printQuestions\" class=\"secondary\">Print (Questions Only)</button>
    <button id=\"printAnswers\">Print (With Answers)</button>
  </div>
</header>
<main>
  <div class=\"summary\" id=\"summary\"></div>
  <div id=\"questionList\"></div>
</main>
<script>
const data = __DATA__;
const state = {
  filterLesson: 'all',
  filterType: 'all',
  search: '',
  showAnswers: true,
  randomMode: false,
  randomCount: 10,
};

const lessonFilter = document.getElementById('lessonFilter');
const typeFilter = document.getElementById('typeFilter');
const searchInput = document.getElementById('searchInput');
const toggleAnswers = document.getElementById('toggleAnswers');
const summary = document.getElementById('summary');
const questionList = document.getElementById('questionList');
const randomCount = document.getElementById('randomCount');

function normalize(text) {
  return (text || '').toLowerCase();
}

function buildLessonOptions() {
  const lessons = ['all', ...new Set(data.map(item => item.lesson))];
  lessonFilter.innerHTML = '';
  lessons.forEach(lesson => {
    const option = document.createElement('option');
    option.value = lesson;
    option.textContent = lesson === 'all' ? 'All Lessons' : lesson;
    lessonFilter.appendChild(option);
  });
}

function filteredQuestions() {
  let result = data.slice();
  if (state.filterLesson !== 'all') {
    result = result.filter(item => item.lesson === state.filterLesson);
  }
  if (state.filterType !== 'all') {
    result = result.filter(item => item.question_type === state.filterType);
  }
  if (state.search) {
    const query = normalize(state.search);
    result = result.filter(item => normalize(item.question_text).includes(query));
  }
  if (state.randomMode) {
    result = shuffle(result).slice(0, state.randomCount || 10);
  }
  return result;
}

function shuffle(array) {
  const copy = array.slice();
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function render() {
  const questions = filteredQuestions();
  summary.textContent = `Showing ${questions.length} of ${data.length} questions`;
  questionList.innerHTML = '';
  questions.forEach((question, index) => {
    const card = document.createElement('article');
    card.className = 'question-card';
    card.dir = question.dir;
    card.style.textAlign = question.dir === 'rtl' ? 'right' : 'left';

    const header = document.createElement('div');
    header.className = 'question-header';
    header.innerHTML = `
      <div class="question-meta">${question.lesson}</div>
      <div class="question-meta">${question.question_number || `#${index + 1}`}</div>
    `;

    const text = document.createElement('div');
    text.className = 'question-text';
    text.innerHTML = question.question_html;

    const choicesList = document.createElement('ol');
    choicesList.className = 'choices';
    question.choices.forEach((choice, idx) => {
      const li = document.createElement('li');
      if (state.showAnswers && choice.is_correct) {
        li.classList.add('correct');
      }
      li.innerHTML = `<strong>${String.fromCharCode(65 + idx)}.</strong> ${choice.choice_html || choice.choice_text}`;
      choicesList.appendChild(li);
    });

    const correctAnswer = document.createElement('div');
    correctAnswer.className = 'correct-answer';
    correctAnswer.textContent = question.correct_answer_text ? `Correct answer: ${question.correct_answer_text}` : '';
    if (!state.showAnswers || !question.correct_answer_text) {
      correctAnswer.classList.add('hidden');
    }

    const explanation = document.createElement('div');
    explanation.className = 'explanation';
    explanation.textContent = question.explanation ? `Explanation: ${question.explanation}` : '';
    if (!state.showAnswers || !question.explanation) {
      explanation.classList.add('hidden');
    }

    card.appendChild(header);
    card.appendChild(text);
    if (question.choices.length) {
      card.appendChild(choicesList);
    }
    card.appendChild(correctAnswer);
    card.appendChild(explanation);

    questionList.appendChild(card);
  });
}

lessonFilter.addEventListener('change', event => {
  state.filterLesson = event.target.value;
  state.randomMode = false;
  render();
});

typeFilter.addEventListener('change', event => {
  state.filterType = event.target.value;
  state.randomMode = false;
  render();
});

searchInput.addEventListener('input', event => {
  state.search = event.target.value;
  state.randomMode = false;
  render();
});

toggleAnswers.addEventListener('change', event => {
  state.showAnswers = event.target.checked;
  render();
});

randomCount.addEventListener('change', event => {
  state.randomCount = Number(event.target.value || 10);
});

document.getElementById('randomBtn').addEventListener('click', () => {
  state.randomMode = true;
  state.randomCount = Number(randomCount.value || 10);
  render();
});

document.getElementById('printQuestions').addEventListener('click', () => {
  document.body.classList.add('print-questions-only');
  document.body.classList.remove('print-with-answers');
  window.print();
});

document.getElementById('printAnswers').addEventListener('click', () => {
  document.body.classList.remove('print-questions-only');
  document.body.classList.add('print-with-answers');
  window.print();
});

window.addEventListener('afterprint', () => {
  document.body.classList.remove('print-questions-only');
  document.body.classList.remove('print-with-answers');
});

buildLessonOptions();
render();
</script>
</body>
</html>
"""


def build_html(questions: List[dict]) -> str:
    payload = json.dumps(questions, ensure_ascii=False)
    return HTML_TEMPLATE.replace("__DATA__", payload)


def gather_files(paths: List[str]) -> List[Path]:
    files = []
    for path_str in paths:
        path = Path(path_str)
        if path.is_dir():
            files.extend(sorted(path.glob("*.html")))
        elif path.is_file():
            files.append(path)
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge Canvas quiz HTML exports into one question bank.")
    parser.add_argument("inputs", nargs="+", help="Input HTML files or folders")
    parser.add_argument("-o", "--output", default="question_bank.html", help="Output HTML file")
    args = parser.parse_args()

    files = gather_files(args.inputs)
    if not files:
        raise SystemExit("No HTML files found.")

    all_questions = []
    summary = []
    for file_path in files:
        html = read_file(file_path)
        soup = BeautifulSoup(html, "lxml")
        lesson = extract_lesson_title(soup, file_path.stem)
        questions = extract_questions(html, lesson)
        all_questions.extend(questions)
        summary.append((file_path.name, len(questions)))

    output_html = build_html(all_questions)
    output_path = Path(args.output)
    output_path.write_text(output_html, encoding="utf-8")

    print(f"Processed {len(files)} file(s).")
    for name, count in summary:
        print(f"- {name}: {count} question(s)")
    print(f"Total questions: {len(all_questions)}")
    print(f"Output written to: {output_path}")


if __name__ == "__main__":
    main()